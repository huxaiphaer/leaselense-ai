"""Signing in and out, and the signed-in user."""

from sqlalchemy.orm import Session

from app import auth
from app.controllers.errors import InvalidCredentials, NotSignedIn
from app.models import Tenant, User
from app.schemas import UserOut


def user_out(db: Session, user: User) -> UserOut:
    tenant = db.get(Tenant, user.tenant_id)
    return UserOut(email=user.email, name=user.name, organisation=tenant.name if tenant else "")


def login(db: Session, email: str, password: str, client_ip: str) -> tuple[UserOut, str]:
    """Check the password (throttled per IP and e-mail) and open a session. Returns the user and
    the session token for the cookie."""
    key = (client_ip, auth.normalize_email(email))
    auth.throttle.check(key)
    user = auth.authenticate(db, email, password)
    if user is None:
        auth.throttle.fail(key)
        raise InvalidCredentials()
    auth.throttle.clear(key)
    return user_out(db, user), auth.create_session(db, user)


def logout(db: Session, token: str | None) -> None:
    if token:
        auth.delete_session(db, token)


def current_user(db: Session, user: User | None) -> UserOut:
    if user is None:
        raise NotSignedIn()
    return user_out(db, user)
