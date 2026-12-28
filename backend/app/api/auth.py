"""Sign in, sign out, and who am I."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import auth
from app.config import get_settings
from app.db import get_db
from app.models import Tenant, User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    email: str
    name: str
    organisation: str


def _out(db: Session, user: User) -> UserOut:
    tenant = db.get(Tenant, user.tenant_id)
    return UserOut(email=user.email, name=user.name, organisation=tenant.name if tenant else "")


@router.post("/login", response_model=UserOut, summary="Sign in; sets an HttpOnly session cookie")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    auth.reject_cross_site(request)
    key = (auth.client_ip(request), auth.normalize_email(body.email))
    auth.throttle.check(key)
    user = auth.authenticate(db, body.email, body.password)
    if user is None:
        auth.throttle.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail or password is incorrect")
    auth.throttle.clear(key)
    s = get_settings()
    response.set_cookie(
        auth.COOKIE,
        auth.create_session(db, user),
        max_age=s.session_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )
    return _out(db, user)


@router.post("/logout", status_code=204, summary="Sign out; the session is revoked on the server")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    auth.reject_cross_site(request)
    if token := request.cookies.get(auth.COOKIE):
        auth.delete_session(db, token)
    response.delete_cookie(auth.COOKIE, httponly=True, secure=get_settings().cookie_secure, samesite="lax")


@router.get("/me", response_model=UserOut, summary="The signed-in user")
def me(request: Request, db: Session = Depends(get_db)):
    user = auth.session_user(db, request)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return _out(db, user)
