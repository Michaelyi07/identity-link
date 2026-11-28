"""Test fixtures: real PostgreSQL 16 (via alembic migrations, no create_all)."""
import os
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

os.environ.setdefault("IDENTITY_LINK_TOKEN_SECRET", "test-secret-fabricated-not-a-real-key")
TEST_DB = "identity_link_test"
BASE_URL = os.environ.get(
    "IDENTITY_LINK_TEST_BASE_URL", "postgresql+psycopg2://postgres@127.0.0.1:5433/postgres"
)

base_url_obj = make_url(BASE_URL)
TEST_DB_URL = base_url_obj.set(database=TEST_DB).render_as_string(hide_password=False)
os.environ["IDENTITY_LINK_DATABASE_URL"] = TEST_DB_URL


def _ensure_database() -> None:
    admin = create_engine(
        base_url_obj.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": TEST_DB}
        ).first()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    admin.dispose()


def _run_migrations() -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    _ensure_database()
    admin = create_engine(TEST_DB_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    admin.dispose()
    _run_migrations()
    yield


@pytest.fixture()
def engine():
    eng = create_engine(TEST_DB_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def clean_tables(engine):
    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE track_event, track_identity_link, identity_link_conflict CASCADE")
        )
    yield engine


@pytest.fixture()
def session(clean_tables):
    from sqlalchemy.orm import Session

    with Session(clean_tables) as s:
        yield s


@pytest.fixture()
def app(clean_tables):
    from identity_link.api import build_app

    return build_app()


@pytest.fixture()
def client(app):
    from fastapi.testclient import TestClient

    return TestClient(app)


@pytest.fixture()
def token_factory():
    from identity_link import tokens

    def _make(contact_id: str | None = None, ttl_seconds: int = 3600, expired: bool = False):
        cid = contact_id or str(uuid.uuid4())
        if expired:
            # issue then verify with a moved-forward clock: simplest is tiny ttl already past
            tok = tokens.issue_token(cid, ttl_seconds=-10)
        else:
            tok = tokens.issue_token(cid, ttl_seconds=ttl_seconds)
        return cid, tok

    return _make
