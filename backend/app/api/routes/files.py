"""Secure uploads: question images and curriculum reference materials."""
from __future__ import annotations

import io
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.api.deps import DB, ActiveUser, forbidden, not_found, require_permission
from app.core.config import settings
from app.core.permissions import SYSTEM_ADMIN
from app.models import Attachment, ReferenceMaterial, User
from app.schemas.common import ORM, Message
from app.services.audit import audit

router = APIRouter(tags=["Files and reference materials"])

IMAGE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": ("image/png", ".png"),
    b"\xff\xd8\xff": ("image/jpeg", ".jpg"),
    b"GIF87a": ("image/gif", ".gif"),
    b"GIF89a": ("image/gif", ".gif"),
}


def sniff_image(data: bytes) -> tuple[str, str] | None:
    for sig, meta in IMAGE_SIGNATURES.items():
        if data.startswith(sig):
            return meta
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def upload_root() -> Path:
    root = Path(settings.upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


class AttachmentOut(ORM):
    id: int
    original_name: str
    content_type: str
    size_bytes: int
    url: str


@router.post("/files/images", response_model=AttachmentOut, status_code=201)
async def upload_image(request: Request, db: DB, file: UploadFile = File(...),
                       user: User = Depends(require_permission("questions.manage"))):
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Images must be at most {settings.max_upload_mb} MB.")
    meta = sniff_image(data)
    if meta is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PNG, JPEG, GIF or WEBP images are allowed.")
    content_type, ext = meta
    stored = uuid.uuid4().hex + ext
    (upload_root() / stored).write_bytes(data)
    original = Path(file.filename or "image").name[:200]
    att = Attachment(owner_id=user.id, original_name=original, stored_name=stored, content_type=content_type,
                     size_bytes=len(data), purpose="question_image")
    db.add(att)
    db.flush()
    audit(db, user, "file.uploaded", "attachment", att.id, {"name": original, "size": len(data)}, request)
    db.commit()
    return AttachmentOut(id=att.id, original_name=att.original_name, content_type=content_type, size_bytes=len(data),
                         url=f"/api/files/{att.id}")


@router.get("/files/{attachment_id}")
def get_file(attachment_id: int, db: DB, user: ActiveUser):
    att = db.get(Attachment, attachment_id)
    if att is None:
        raise not_found("File")
    # Files are visible within the uploader's school only (404 rather than 403 so ids cannot be probed).
    owner = db.get(User, att.owner_id) if att.owner_id else None
    if user.role_code != SYSTEM_ADMIN and owner is not None and owner.school_id is not None \
            and owner.school_id != user.school_id:
        raise not_found("File")
    path = (upload_root() / att.stored_name).resolve()
    if upload_root() not in path.parents or not path.is_file():
        raise not_found("File")
    return FileResponse(path, media_type=att.content_type,
                        headers={"Content-Disposition": "inline", "Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------- reference materials
class ReferenceOut(ORM):
    id: int
    title: str
    filename: str | None
    created_at: datetime
    characters: int
    preview: str
    owner_id: int


class ReferenceText(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    text_content: str = Field(min_length=20, max_length=200_000)


def _ref_out(r: ReferenceMaterial) -> ReferenceOut:
    return ReferenceOut(id=r.id, title=r.title, filename=r.filename, created_at=r.created_at,
                        characters=len(r.text_content), preview=r.text_content[:300], owner_id=r.owner_id)


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith((".txt", ".md")):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("latin-1")
    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The file is not a valid PDF.")
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n".join((page.extract_text() or "") for page in reader.pages[:100])
        except Exception as exc:  # pypdf raises several error types for damaged files
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Could not read text from the PDF.") from exc
    if name.endswith(".docx"):
        if not data.startswith(b"PK"):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The file is not a valid DOCX document.")
        from docx import Document

        try:
            doc = Document(io.BytesIO(data))
            return "\n".join(p.text for p in doc.paragraphs)
        except Exception as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Could not read the Word document.") from exc
    raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a .txt, .md, .pdf or .docx file.")


@router.get("/reference-materials", response_model=list[ReferenceOut])
def list_references(db: DB, user: User = Depends(require_permission("ai.use", "questions.manage", any_of=True))):
    rows = db.scalars(select(ReferenceMaterial).where(
        or_(ReferenceMaterial.owner_id == user.id, ReferenceMaterial.school_id == user.school_id)
    ).order_by(ReferenceMaterial.created_at.desc()).limit(200))
    return [_ref_out(r) for r in rows]


@router.post("/reference-materials", response_model=ReferenceOut, status_code=201)
def create_reference_text(payload: ReferenceText, request: Request, db: DB,
                          user: User = Depends(require_permission("ai.use", "questions.manage", any_of=True))):
    r = ReferenceMaterial(owner_id=user.id, school_id=user.school_id, title=payload.title.strip(),
                          text_content=payload.text_content.strip())
    db.add(r)
    db.flush()
    audit(db, user, "reference.created", "reference_material", r.id, {"title": r.title}, request)
    db.commit()
    return _ref_out(r)


@router.post("/reference-materials/upload", response_model=ReferenceOut, status_code=201)
async def upload_reference(request: Request, db: DB, file: UploadFile = File(...), title: str = Form(""),
                           user: User = Depends(require_permission("ai.use", "questions.manage", any_of=True))):
    limit = 10 * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Reference files must be at most 10 MB.")
    text = extract_text(file.filename or "", data).strip()
    if len(text) < 20:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No readable text was found in the file.")
    name = Path(file.filename or "reference").name[:255]
    r = ReferenceMaterial(owner_id=user.id, school_id=user.school_id, title=(title.strip() or name)[:200],
                          filename=name, text_content=text[:200_000])
    db.add(r)
    db.flush()
    audit(db, user, "reference.uploaded", "reference_material", r.id, {"file": name, "chars": len(text)}, request)
    db.commit()
    return _ref_out(r)


@router.get("/reference-materials/{ref_id}")
def get_reference(ref_id: int, db: DB, user: ActiveUser) -> dict:
    r = db.get(ReferenceMaterial, ref_id)
    if r is None:
        raise not_found("Reference material")
    if r.owner_id != user.id and r.school_id != user.school_id:
        raise forbidden()
    return {**_ref_out(r).model_dump(mode="json"), "text_content": r.text_content}


@router.delete("/reference-materials/{ref_id}", response_model=Message)
def delete_reference(ref_id: int, request: Request, db: DB, user: ActiveUser):
    r = db.get(ReferenceMaterial, ref_id)
    if r is None:
        raise not_found("Reference material")
    if r.owner_id != user.id:
        raise forbidden("Only the owner can delete this reference material.")
    db.delete(r)
    audit(db, user, "reference.deleted", "reference_material", ref_id, None, request)
    db.commit()
    return Message(message="Reference material deleted.")
