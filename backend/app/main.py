"""ASSESSIFY API application factory."""
from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.logging import configure_logging, logger
from app.db.session import SessionLocal


def _bootstrap() -> None:
    from app.services.bootstrap import bootstrap_reference_data

    with SessionLocal() as db:
        try:
            bootstrap_reference_data(db)
            db.commit()
        except (ProgrammingError, OperationalError) as exc:
            db.rollback()
            logger.error("database not ready; run 'alembic upgrade head'", extra={"error": str(exc)[:200]})


async def _expiry_loop(stop: asyncio.Event) -> None:
    from app.services.exams import expire_overdue

    def run_once() -> int:
        with SessionLocal() as db:
            return expire_overdue(db)

    while not stop.is_set():
        try:
            count = await asyncio.to_thread(run_once)
            if count:
                logger.info("auto-submitted expired attempts", extra={"count": count})
        except Exception as exc:  # keep the loop alive; errors are logged
            logger.error("expiry loop error", extra={"error": str(exc)[:300]})
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=60)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    for problem in settings.validate_for_production():
        logger.error("configuration problem", extra={"problem": problem})
    if settings.is_production and settings.validate_for_production():
        raise RuntimeError("Refusing to start with insecure production configuration.")
    await asyncio.to_thread(_bootstrap)
    stop = asyncio.Event()
    task = None
    if settings.environment != "test":
        task = asyncio.create_task(_expiry_loop(stop))
    logger.info("ASSESSIFY API started", extra={"environment": settings.environment})
    yield
    stop.set()
    if task:
        await task


def create_app() -> FastAPI:
    app = FastAPI(
        title="ASSESSIFY API",
        description="AI-powered assessment management, examination administration, automated grading, item analysis "
                    "and learning analytics for Philippine DepEd teachers.",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID"],
        expose_headers=["Content-Disposition", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/api") and request.url.path not in ("/api/health",):
            logger.info("request", extra={"method": request.method, "path": request.url.path,
                                          "status": response.status_code, "ms": elapsed, "request_id": request_id,
                                          "user_id": getattr(request.state, "user_id", None)})
        return response

    @app.exception_handler(IntegrityError)
    async def integrity_handler(request: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("integrity error", extra={"path": request.url.path, "error": str(exc.orig)[:300]})
        return JSONResponse(status_code=409, content={
            "detail": "The change conflicts with existing records (duplicate or still-referenced data)."})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for e in exc.errors():
            loc = ".".join(str(p) for p in e.get("loc", []) if p not in ("body", "query", "path"))
            errors.append({"field": loc, "message": e.get("msg", "Invalid value")})
        summary = "; ".join(f"{e['field']}: {e['message']}" if e["field"] else e["message"] for e in errors[:5])
        return JSONResponse(status_code=422, content={"detail": summary or "Invalid request.", "errors": errors})

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        logger.exception("unhandled error", extra={"path": request.url.path, "request_id": rid})
        return JSONResponse(status_code=500, content={
            "detail": "An unexpected error occurred. Please try again.", "request_id": rid})

    @app.get("/api/health", tags=["Health"])
    def health() -> dict:
        return {"status": "ok", "service": "assessify-api", "version": app.version}

    @app.get("/api/health/ready", tags=["Health"])
    def ready() -> JSONResponse:
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
            return JSONResponse({"status": "ready", "database": "ok"})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"status": "unavailable", "database": str(exc)[:120]}, status_code=503)

    from app.api.routes import (
        admin,
        ai,
        analytics,
        assessments,
        auth,
        classes,
        curriculum,
        dashboard,
        exams,
        files,
        grading,
        learners,
        questions,
        reports,
        tos,
        users,
    )
    from app.api.routes import settings as settings_routes

    for module in (auth, users, admin, settings_routes, curriculum, classes, learners, questions, tos, ai,
                   assessments, exams, grading, analytics, reports, dashboard, files):
        app.include_router(module.router, prefix="/api")

    # Optional: serve the built single-page application from the same origin (production image).
    dist = Path(settings.frontend_dist_dir) if settings.frontend_dist_dir else None
    if dist and dist.is_dir():
        index = dist / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):  # type: ignore[no-untyped-def]
            if full_path.startswith("api/"):
                raise StarletteHTTPException(status_code=404)
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index)

    return app


app = create_app()
