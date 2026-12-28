"""User sign-in: scrypt password hashes and server-side sessions in an HttpOnly cookie.

The cookie holds a random token; the database stores only its SHA-256, so a leaked table cannot be
replayed. Signing out deletes the row, which ends the session immediately (unlike a stateless JWT).
"""

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuthSession, User

COOKIE = "leaselens_session"
# OWASP-recommended scrypt parameters (about 32 MB and well under a second per hash)
_N, _R, _P, _MAXMEM = 2**15, 8, 3, 64 * 1024 * 1024


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    return "$".join(
        [
            "scrypt",
            str(_N),
            str(_R),
            str(_P),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(actual, base64.b64decode(digest))
    except ValueError:
        return False


# Verified against when the e-mail is unknown, so response time does not reveal which accounts exist.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    return user if user and ok else None


def create_session(db: Session, user: User) -> str:
    now = datetime.now(UTC)
    db.execute(delete(AuthSession).where(AuthSession.expires_at < now))
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=_token_hash(token),
            expires_at=now + timedelta(hours=get_settings().session_hours),
        )
    )
    db.commit()
    return token


def delete_session(db: Session, token: str) -> None:
    db.execute(delete(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    db.commit()


def session_user(db: Session, request: Request) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.scalar(
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_hash == _token_hash(token), AuthSession.expires_at > datetime.now(UTC))
    )


def reject_cross_site(request: Request) -> None:
    """CSRF defence on top of SameSite=Lax, which still lets sibling subdomains send the cookie."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-site request blocked")


class LoginThrottle:
    """Sliding window of failed sign-ins per client and e-mail (in memory, so per worker process)."""

    def __init__(self, limit: int = 8, window_s: int = 300):
        self.limit, self.window_s = limit, window_s
        self._failures: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: tuple[str, str]) -> None:
        with self._lock:
            cutoff = time.monotonic() - self.window_s
            for k in [k for k, v in self._failures.items() if not v or v[-1] < cutoff]:
                del self._failures[k]
            hits = self._failures.get(key)
            while hits and hits[0] < cutoff:
                hits.popleft()
            if hits and len(hits) >= self.limit:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Too many failed sign-ins. Please wait a few minutes and try again.",
                    headers={"Retry-After": str(self.window_s)},
                )

    def fail(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures[key].append(time.monotonic())

    def clear(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures.pop(key, None)


throttle = LoginThrottle()


def client_ip(request: Request) -> str:
    # The edge proxy (Traefik) replaces any client-sent X-Forwarded-For, nginx then appends to it.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")
