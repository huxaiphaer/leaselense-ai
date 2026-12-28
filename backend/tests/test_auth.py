import uuid
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from app import auth
from app.auth import hash_password, verify_password

PASSWORD = "correct-horse"


@pytest.fixture
def user(client):
    """A user in a fresh tenant; the client starts signed out."""
    from app.db import SessionLocal
    from app.models import Tenant, User

    client.cookies.clear()
    email = f"{uuid.uuid4().hex}@example.test"
    with SessionLocal() as db:
        tenant = Tenant(name="Acme", api_key_hash=uuid.uuid4().hex)
        db.add(tenant)
        db.flush()
        db.add(User(tenant_id=tenant.id, email=email, name="Ada", password_hash=hash_password(PASSWORD)))
        db.commit()
    return email


def sign_in(client, email, password=PASSWORD, **kw):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password}, **kw)


def test_password_hash_is_salted_and_verifies():
    a, b = hash_password("x"), hash_password("x")
    assert a != b
    assert verify_password("x", a) and not verify_password("y", a)
    assert not verify_password("x", "garbage")


def test_login_opens_the_app_and_logout_revokes_the_session(client, user):
    assert client.get("/api/v1/contracts").status_code == 401
    r = sign_in(client, user.upper())  # e-mail is case-insensitive
    assert r.status_code == 200
    assert r.json() == {"email": user, "name": "Ada", "organisation": "Acme"}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    token = client.cookies[auth.COOKIE]

    assert client.get("/api/v1/auth/me").json()["email"] == user
    assert client.get("/api/v1/contracts").json() == []

    assert client.post("/api/v1/auth/logout").status_code == 204
    # a copy of the old cookie is useless after sign-out
    assert client.get("/api/v1/contracts", headers={"Cookie": f"{auth.COOKIE}={token}"}).status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(client, user):
    wrong, unknown = sign_in(client, user, "nope"), sign_in(client, "nobody@example.test")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_repeated_failures_are_throttled(client, user):
    for _ in range(auth.throttle.limit):
        assert sign_in(client, user, "nope").status_code == 401
    assert sign_in(client, user).status_code == 429


def test_expired_session_is_rejected(client, user):
    from app.db import SessionLocal
    from app.models import AuthSession

    sign_in(client, user)
    with SessionLocal() as db:
        db.execute(sa.update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_cross_site_writes_are_blocked(client, user):
    sign_in(client, user)
    r = client.post("/api/v1/demo/reset", headers={"Sec-Fetch-Site": "same-site"})
    assert r.status_code == 403


def test_session_sees_only_its_own_tenant(client, user, analyze_case):
    _, contracts = analyze_case("berlin_coffee")  # belongs to another tenant
    sign_in(client, user)
    assert client.get("/api/v1/contracts").json() == []
    assert client.get(f"/api/v1/contracts/{contracts[0]['id']}").status_code == 404


def test_rotating_the_demo_secrets_keeps_the_tenant(client, monkeypatch):
    from app import main
    from app.config import get_settings

    client.cookies.clear()
    s = get_settings()
    old_key = s.demo_tenant_api_key
    count = sa.text("select count(*) from tenants where name = :n")
    from app.db import SessionLocal

    with SessionLocal() as db:
        before = db.scalar(count, {"n": s.demo_tenant_name})
    monkeypatch.setattr(s, "demo_tenant_api_key", "rotated-key")
    monkeypatch.setattr(s, "demo_user_password", "rotated-password")
    main.seed_demo_account()
    with SessionLocal() as db:
        assert db.scalar(count, {"n": s.demo_tenant_name}) == before
    assert client.get("/api/v1/contracts", headers={"X-API-Key": old_key}).status_code == 401
    assert client.get("/api/v1/contracts", headers={"X-API-Key": "rotated-key"}).status_code == 200
    assert sign_in(client, s.demo_user_email, "rotated-password").status_code == 200
    monkeypatch.undo()
    main.seed_demo_account()
