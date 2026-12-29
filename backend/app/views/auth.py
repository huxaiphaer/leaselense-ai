"""Sign in, sign out, and who am I."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app import auth
from app.config import get_settings
from app.controllers import accounts
from app.db import get_db
from app.schemas import LoginIn, UserOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=UserOut, summary="Sign in; sets an HttpOnly session cookie")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    auth.reject_cross_site(request)
    user, token = accounts.login(db, body.email, body.password, auth.client_ip(request))
    s = get_settings()
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=s.session_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )
    return user


@router.post("/logout", status_code=204, summary="Sign out; the session is revoked on the server")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    auth.reject_cross_site(request)
    accounts.logout(db, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, httponly=True, secure=get_settings().cookie_secure, samesite="lax")


@router.get("/me", response_model=UserOut, summary="The signed-in user")
def me(request: Request, db: Session = Depends(get_db)):
    return accounts.current_user(db, auth.session_user(db, request))
