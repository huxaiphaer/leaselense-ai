import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete, select, text

from app.auth import hash_password, normalize_email, verify_password
from app.config import get_settings
from app.db import SessionLocal
from app.models import AuthSession, Tenant, User
from app.security import RedactingFilter, hash_api_key
from app.views import auth, contracts, dashboard, demo, documents
from app.views.errors import register_error_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactingFilter())


def seed_demo_account() -> None:
    """Create the demo tenant and user, or bring their secrets in line with the settings.

    Idempotent, and serialised by an advisory lock because several workers start at once.
    """
    s = get_settings()
    key_hash = hash_api_key(s.demo_tenant_api_key)
    email = normalize_email(s.demo_user_email)
    with SessionLocal() as db:
        db.execute(text("select pg_advisory_xact_lock(727001)"))
        tenant = db.scalar(select(Tenant).where(Tenant.api_key_hash == key_hash)) or db.scalar(
            select(Tenant).where(Tenant.name == s.demo_tenant_name).order_by(Tenant.created_at)
        )
        if tenant is None:
            tenant = Tenant(name=s.demo_tenant_name, api_key_hash=key_hash)
            db.add(tenant)
        tenant.api_key_hash = key_hash  # a rotated key keeps the tenant and its documents
        db.flush()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            db.add(
                User(
                    tenant_id=tenant.id,
                    email=email,
                    name=s.demo_user_name,
                    password_hash=hash_password(s.demo_user_password),
                )
            )
        elif not verify_password(s.demo_user_password, user.password_hash):
            user.password_hash = hash_password(s.demo_user_password)
            db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_demo_account()
    yield


settings = get_settings()
app = FastAPI(
    title="LeaseLens AI",
    version="0.1.0",
    description=(
        "AI-powered commercial lease analysis for tenants in Germany. Sign in with "
        "`POST /api/v1/auth/login` or send an `X-API-Key` header; data is isolated per tenant.\n\n"
        "Not legal advice: contractual facts are quoted with page references, calculations are "
        "deterministic and AI interpretations are labelled."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
register_error_handlers(app)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(contracts.router)
app.include_router(dashboard.router)
app.include_router(demo.router)


@app.get("/health", tags=["health"])
def health():
    with SessionLocal() as db:
        db.execute(text("select 1"))
    return {
        "status": "ok",
        "llm_enabled": settings.llm_enabled,
        "model": settings.llm_model if settings.llm_enabled else None,
        "embeddings": "openai" if settings.use_remote_embeddings else "hash",
    }
