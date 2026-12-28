"""Sign in, sign out, and who am I."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app import auth
from app.config import get_settings
from app.db import get_db
from app.models import Tenant
from app.views.accounts import user_view
from app.views.schemas import LoginIn, UserOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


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
    return user_view(user, db.get(Tenant, user.tenant_id))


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
    return user_view(user, db.get(Tenant, user.tenant_id))
