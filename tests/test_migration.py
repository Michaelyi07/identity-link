"""Migration-level checks: real alembic upgrade head against PostgreSQL 16 (conftest runs it)."""
import uuid

from sqlalchemy import inspect, text


def _columns(engine, table):
    insp = inspect(engine)
    return {c["name"]: c for c in insp.get_columns(table)}


def test_track_identity_link_columns_and_unique(engine):
    cols = _columns(engine, "track_identity_link")
    for name in ("anon_id", "contact_id", "linked_at", "source"):
        assert name in cols, f"missing column {name}"
    with engine.connect() as conn:
        linked_at_type = conn.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name='track_identity_link' AND column_name='linked_at'"
            )
        ).scalar()
        assert linked_at_type == "timestamp with time zone"
        uq = conn.execute(
            text(
                "SELECT conname FROM pg_constraint WHERE conrelid = 'track_identity_link'::regclass "
                "AND contype='u'"
            )
        ).scalars().all()
        assert "uq_track_identity_link_anon_id" in uq


def test_business_convention_columns_on_all_tables(engine):
    for table in ("track_event", "track_identity_link", "identity_link_conflict"):
        cols = _columns(engine, table)
        for name in ("id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"):
            assert name in cols, f"{table} missing convention column {name}"
        id_type = engine.dialect.type_compiler.process(cols["id"]["type"])
        assert "UUID" in id_type.upper()


def test_downgrade_and_upgrade_roundtrip(engine):
    # down to base then back up: proves the migration file is the real schema source
    from alembic import command
    from alembic.config import Config
    from pathlib import Path
    import os

    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "migrations"))
    command.downgrade(cfg, "base")
    insp = inspect(engine)
    assert not insp.has_table("track_identity_link")
    command.upgrade(cfg, "head")
    insp = inspect(engine)
    assert insp.has_table("track_identity_link")
    assert insp.has_table("track_event")
    assert insp.has_table("identity_link_conflict")


def test_unique_constraint_actually_blocks_second_link(engine):
    from sqlalchemy import text as t

    anon = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            t(
                "INSERT INTO track_identity_link (id, anon_id, contact_id, source) "
                "VALUES (gen_random_uuid(), :anon, :c1, 'auth_success')"
            ),
            {"anon": str(anon), "c1": str(uuid.uuid4())},
        )
    try:
        with engine.begin() as conn:
            conn.execute(
                t(
                    "INSERT INTO track_identity_link (id, anon_id, contact_id, source) "
                    "VALUES (gen_random_uuid(), :anon, :c2, 'auth_success')"
                ),
                {"anon": str(anon), "c2": str(uuid.uuid4())},
            )
        raise AssertionError("second link for same anon_id should violate UNIQUE(anon_id)")
    except Exception as exc:
        assert "uq_track_identity_link_anon_id" in str(exc) or "duplicate key" in str(exc)
