"""Password hashing, opaque session tokens, and secret encryption helpers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import string

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _prehash(password: str) -> bytes:
    # bcrypt only considers the first 72 bytes; pre-hashing keeps long passphrases fully significant.
    digest = hashlib.sha256(password.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode("ascii")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(_prehash(password), password_hash.encode("ascii"))
    except ValueError:
        return False


# A constant hash used to equalise timing when a login identifier does not exist.
_DUMMY_HASH: str | None = None


def dummy_verify() -> None:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("timing-equaliser")
    verify_password("not-the-password", _DUMMY_HASH)


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Session/reset tokens are stored only as keyed hashes."""
    return hmac.new(settings.secret_key.encode(), token.encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def generate_password(length: int = 10) -> str:
    """Readable initial password (no ambiguous characters) for new learner accounts."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits if c not in "O0oIl1")
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.isdigit() for c in pwd) and any(c.isalpha() for c in pwd):
            return pwd


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < 8:
        problems.append("Password must be at least 8 characters long.")
    if len(password) > 128:
        problems.append("Password must be at most 128 characters long.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        problems.append("Password must contain both letters and numbers.")
    return problems


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("fernet:" + settings.secret_key).encode()).digest())
    return Fernet(key)


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str | None:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        return None
