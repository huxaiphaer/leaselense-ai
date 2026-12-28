"""Test setup. DB tests run against PostgreSQL+pgvector (TEST_DATABASE_URL, CI service or the
docker compose db). LLM calls are disabled unless a test patches them in explicitly."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://leaselens:leaselens@localhost:55432/leaselens_test"
    ),
)
os.environ["LLM_MODE"] = "off"
os.environ["EMBEDDING_PROVIDER"] = "hash"
os.environ.setdefault("STORAGE_DIR", str(ROOT / ".test-storage"))
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "scripts"))

from datetime import date  # noqa: E402

import sqlalchemy as sa  # noqa: E402

TODAY = date(2026, 12, 28)  # fixed "today" so deadline severities are stable


def _ensure_database(url: str) -> bool:
    admin = sa.make_url(url).set(database="postgres")
    try:
        eng = sa.create_engine(admin, isolation_level="AUTOCOMMIT")
        with eng.connect() as c:
            name = sa.make_url(url).database
            if not c.scalar(sa.text("select 1 from pg_database where datname=:n"), {"n": name}):
                c.execute(sa.text(f'create database "{name}"'))
        eng.dispose()
        return True
    except Exception:  # noqa: BLE001
        return False


DB_AVAILABLE = _ensure_database(os.environ["DATABASE_URL"])


@pytest.fixture(scope="session")
def migrated():
    if not DB_AVAILABLE:
        pytest.skip("PostgreSQL with pgvector not available")
    from alembic.config import Config

    from alembic import command
    from app import models  # noqa: F401 - register tables before drop_all
    from app.db import Base, engine

    with engine.begin() as c:
        Base.metadata.drop_all(c)
        c.execute(sa.text("drop table if exists alembic_version"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")
    return True


@pytest.fixture
def client(migrated):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def tenant_key(client):
    """A fresh, empty tenant per test (tests never see each other's data)."""
    import uuid

    from app.db import SessionLocal
    from app.models import Tenant
    from app.security import hash_api_key

    key = f"test-{uuid.uuid4()}"
    with SessionLocal() as db:
        db.add(Tenant(name="Test tenant", api_key_hash=hash_api_key(key)))
        db.commit()
    return key


@pytest.fixture
def headers(tenant_key):
    return {"X-API-Key": tenant_key}


@pytest.fixture
def case_files(tmp_path):
    from cases import build_case

    def make(name: str):
        return build_case(name, tmp_path / name)

    return make


@pytest.fixture
def analyze_case(client, headers, case_files, monkeypatch):
    """Upload + analyse every document of an eval case, in order, with a fixed today."""
    from app.agents import graph

    orig = graph.run_document_analysis
    monkeypatch.setattr(
        "app.services.analysis.run_document_analysis", lambda db, doc_id, today=None: orig(db, doc_id, TODAY)
    )

    def run(name: str):
        docs = []
        for path in case_files(name):
            r = client.post(
                "/api/v1/documents/upload",
                headers=headers,
                files={"file": (path.name, path.read_bytes(), "application/pdf")},
            )
            assert r.status_code == 201, r.text
            doc = r.json()
            if doc["status"] == "uploaded":
                a = client.post(f"/api/v1/documents/{doc['id']}/analyze?sync=true", headers=headers)
                assert a.status_code == 202, a.text
            docs.append(client.get(f"/api/v1/documents/{doc['id']}", headers=headers).json())
        contracts = client.get("/api/v1/contracts", headers=headers).json()
        return docs, contracts

    return run
