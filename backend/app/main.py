import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text

from app.api import contracts, dashboard, demo, documents
from app.config import get_settings
from app.db import SessionLocal
from app.models import Tenant
from app.security import RedactingFilter, hash_api_key

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactingFilter())


def seed_demo_tenant() -> None:
    s = get_settings()
    with SessionLocal() as db:
        digest = hash_api_key(s.demo_tenant_api_key)
        if not db.scalar(select(Tenant).where(Tenant.api_key_hash == digest)):
            db.add(Tenant(name=s.demo_tenant_name, api_key_hash=digest))
            db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_demo_tenant()
    yield


settings = get_settings()
app = FastAPI(
    title="LeaseLens AI",
    version="0.1.0",
    description=(
        "AI-powered commercial lease analysis for tenants in Germany. Every request needs an "
        "`X-API-Key` header that identifies the tenant; data is isolated per tenant.\n\n"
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
