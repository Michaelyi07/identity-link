# Verification Log — Anonymous ID to Contact Identity Linking (conflict-safe)

Environment (from `evidence/env_versions.txt`, recorded 2026-11-28):

- Python 3.13.14 (MSC v.1944 64 bit, AMD64) on Windows
- PostgreSQL 16.9 (Visual C++ build 1943, 64 bit) on loopback port 5433 (local instance)
- fastapi 0.165.0 / sqlalchemy 2.1.8 / alembic 1.20.1 / psycopg2-binary 2.9.13 /
  httpx 0.28.1 / pydantic 2.14.4 / uvicorn 0.54.0 / pytest 9.2.0

## Test run

Command:

```bash
python -m pytest tests/ -v
```

Raw output: `evidence/pytest_full_output.txt` (tail):

```
============================= 34 passed in 11.83s =============================
```

The suite runs against a real PostgreSQL 16 instance: conftest creates the test
database `identity_link_test`, drops/recreates the `public` schema and executes
`alembic upgrade head` in-process; the migration file is the only schema source
(no `create_all` anywhere in the repo).

## Mutation experiments (implementation mutated -> tests went red -> reverted)

| Mutation | Test that went red |
|---|---|
| Removed `ON CONFLICT (anon_id) DO NOTHING` from the link insert | `tests/test_concurrency.py::test_race_safe_insert_mechanism_is_on_conflict_do_nothing` |
| Overwrote the existing link instead of recording a conflict | `tests/test_link_service.py::test_ac2_conflict_recorded_and_original_intact` |
| Trusted client-supplied `contact_id` instead of token derivation | `tests/test_server_identity.py::test_client_supplied_contact_id_ignored` |

Each mutation was applied, the targeted test failed, then the change was
reverted (`git checkout -- <file>`) and the full suite re-run green.

## Acceptance criteria mapping

| AC (ticket) | Test |
|---|---|
| 1. auth_success 后生成关联记录（测试） | `tests/test_link_service.py::test_ac1_auth_success_writes_link`, `::test_ac1_via_api_ingest`, `::test_ac1_via_api_set_user`, `::test_ac1_via_sdk_track_auth_success_writes_link` |
| 2. 冲突关联被记录且原关联不变（测试） | `tests/test_link_service.py::test_ac2_conflict_recorded_and_original_intact`, `tests/test_concurrency.py::test_concurrent_auth_single_winner` |
| 3. 原始事件表中的 contact_id 不被回填改写（测试） | `tests/test_raw_events.py::test_ac3_no_backfill_ever_rewrites_raw_events`, `::test_ac3_api_full_flow_leaves_raw_rows_unmodified` |

Additional edge coverage: SDK v4 generation/reuse/corruption regeneration
(`tests/test_sdk_anon_id.py`), token-derived contact_id with client value ignored,
missing/expired/tampered token leaving contact_id unset (`tests/test_server_identity.py`),
same-contact re-link idempotency, migration columns + UNIQUE constraint +
downgrade/upgrade roundtrip (`tests/test_migration.py`), attribution join for
pre-auth events (`tests/test_attribution.py`).
