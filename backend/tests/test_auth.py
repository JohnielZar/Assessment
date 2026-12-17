"""Authentication, sessions, CSRF, lockout and password flows."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditLog, User
from tests.conftest import PASSWORD, Api


def test_login_sets_httponly_session_and_csrf_cookie(world):
    api = Api()
    r = api.client.post("/api/auth/login", json={"identifier": "teacher1", "password": PASSWORD})
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("assessify_session="))
    csrf_cookie = next(c for c in cookies if c.startswith("assessify_csrf="))
    assert "httponly" in session_cookie.lower()
    assert "httponly" not in csrf_cookie.lower()
    assert "samesite=lax" in session_cookie.lower()
    assert r.json()["user"]["role"] == "teacher"
    assert "password_hash" not in r.text


def test_student_can_sign_in_with_lrn(world):
    api = Api(world.students[0].lrn)
    assert api.user["role"] == "student"


def test_wrong_password_is_generic_and_audited(world, db):
    api = Api()
    r1 = api.client.post("/api/auth/login", json={"identifier": "teacher1", "password": "wrong-pass1"})
    r2 = api.client.post("/api/auth/login", json={"identifier": "nobody", "password": "wrong-pass1"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.login_failed")) is not None


def test_account_locks_after_repeated_failures(world):
    api = Api()
    for _ in range(5):
        api.client.post("/api/auth/login", json={"identifier": "teacher2", "password": "bad-password9"})
    r = api.client.post("/api/auth/login", json={"identifier": "teacher2", "password": PASSWORD})
    assert r.status_code == 423


def test_deactivated_account_cannot_sign_in(world, db):
    admin = world.api(world.admin)
    assert admin.post(f"/users/{world.teacher2.id}/deactivate").status_code == 200
    r = Api().client.post("/api/auth/login", json={"identifier": "teacher2", "password": PASSWORD})
    assert r.status_code == 403


def test_unsafe_request_without_csrf_header_is_rejected(world):
    api = world.api(world.teacher)
    r = api.client.post("/api/notifications/read-all")
    assert r.status_code == 403
    assert api.post("/notifications/read-all").status_code == 200


def test_bearer_tokens_work_without_csrf(world):
    client = Api().client
    r = client.post("/api/auth/login", json={"identifier": "teacher1", "password": PASSWORD, "issue_bearer": True})
    token = r.json()["access_token"]
    assert token and "set-cookie" not in r.headers
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/notifications/read-all", headers=headers).status_code == 200


def test_logout_revokes_session(world):
    api = world.api(world.teacher)
    assert api.get("/auth/me").status_code == 200
    assert api.post("/auth/logout").status_code == 200
    assert api.get("/auth/me").status_code == 401


def test_unauthenticated_requests_are_rejected(world):
    assert Api().get("/dashboard/teacher").status_code == 401


def test_change_password_signs_out_other_sessions(world):
    a, b = world.api(world.teacher), world.api(world.teacher)
    r = a.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "BrandNew2026"})
    assert r.status_code == 200
    assert a.get("/auth/me").status_code == 200
    assert b.get("/auth/me").status_code == 401
    assert Api("teacher1", "BrandNew2026").user is not None


def test_weak_new_password_is_rejected(world):
    api = world.api(world.teacher)
    r = api.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "onlyletters"})
    assert r.status_code == 422


def test_must_change_password_blocks_other_endpoints(world, db):
    user = db.get(User, world.teacher.id)
    user.must_change_password = True
    db.commit()
    api = world.api(world.teacher)
    assert api.get("/auth/me").status_code == 200
    assert api.get("/dashboard/teacher").status_code == 403
    api.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "Changed2026x"})
    assert api.get("/dashboard/teacher").status_code == 200


def test_forgot_and_reset_password(world, db, monkeypatch):
    user = db.get(User, world.teacher.id)
    user.email = "teacher1@example.org"
    db.commit()
    import app.api.routes.auth as auth_routes

    monkeypatch.setattr(auth_routes, "new_token", lambda n=32: "known-reset-token-123456")
    api = Api()
    r = api.post("/auth/forgot-password", json={"identifier": "teacher1@example.org"})
    unknown = api.post("/auth/forgot-password", json={"identifier": "nobody@example.org"})
    assert r.status_code == unknown.status_code == 200
    assert r.json() == unknown.json()  # no account enumeration
    r = api.post("/auth/reset-password", json={"token": "known-reset-token-123456", "new_password": "ResetPass2026"})
    assert r.status_code == 200, r.text
    assert Api("teacher1", "ResetPass2026").user is not None
    again = api.post("/auth/reset-password", json={"token": "known-reset-token-123456", "new_password": "Another2026x"})
    assert again.status_code == 400  # single use


def test_login_rate_limit(world, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 3)
    api = Api()
    codes = [api.client.post("/api/auth/login", json={"identifier": "x", "password": "y"}).status_code
             for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[-1] == 429
    # the per-account limit does not block other learners signing in from the same address
    assert api.client.post("/api/auth/login", json={"identifier": "other", "password": "y"}).status_code == 401


def test_login_rate_limit_per_address_ignores_forged_forwarded_header(world, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_login_ip_per_minute", 2)
    api = Api()
    codes = [api.client.post("/api/auth/login", json={"identifier": f"user{i}", "password": "y"}).status_code
             for i in range(3)]
    assert codes == [401, 401, 429]
    # a forged X-Forwarded-For header does not open a fresh bucket
    r = api.client.post("/api/auth/login", json={"identifier": "user9", "password": "y"},
                        headers={"X-Forwarded-For": "203.0.113.9"})
    assert r.status_code == 429
    assert 1 <= int(r.headers["retry-after"]) <= 60


def test_security_headers_present(world):
    r = Api().get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in r.headers


def test_privacy_notice_is_public_and_editable(world):
    anon = Api()
    r = anon.get("/settings/notice")
    assert r.status_code == 200 and "10173" in r.json()["data_privacy_notice"]
    admin = world.api(world.admin)
    general = admin.get("/settings").json()["settings"]["general"]
    general["data_privacy_notice"] = "Custom notice for parents and learners."
    assert admin.put("/settings/general", json=general).status_code == 200
    assert anon.get("/settings/notice").json()["data_privacy_notice"] == "Custom notice for parents and learners."
