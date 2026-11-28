# identity-link — Anonymous ID to Contact Identity Linking (conflict-safe)

Backend service + SDK-side client that links anonymous pre-auth events to a
member contact after authentication, without ever rewriting raw events.

- On first launch the SDK generates an `anon_id` (UUID v4) and persists it locally.
- After successful member auth the SDK calls `setUser` with the member token.
- The server derives `contact_id` from the token signature (stub of S3-MINI);
  a client-supplied `contact_id` is always ignored.
- The server maintains `track_identity_link` (anon_id, contact_id, linked_at, source).
  An `auth_success` event writes the link. One `anon_id` links to at most one
  contact (UNIQUE constraint). A different contact on an already-linked `anon_id`
  is recorded as a conflict — the original link is never overwritten.
- Raw events (`track_event`) are insert-only: no backfill/rewrite path exists.
- The aggregation layer (S3-TRK-009) attributes pre-auth anonymous events to the
  contact through `identity_link.attribution` (join by anon_id).

## Stack

Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16.
Business tables carry the convention columns: id (UUID), org_id, site_id,
created_at, created_by, updated_at, deleted_at (soft delete).

## Configuration (env-only, no secrets in code)

| Variable | Purpose |
|---|---|
| `IDENTITY_LINK_DATABASE_URL` | SQLAlchemy URL, e.g. `postgresql+psycopg2://<user>:<password>@<db-host>:5432/identity_link` |
| `IDENTITY_LINK_TOKEN_SECRET` | HMAC secret for the member-token stub |

## Run

```bash
pip install -e .
pip install -r requirements.txt
export IDENTITY_LINK_DATABASE_URL="postgresql+psycopg2://<user>:<password>@<db-host>:5432/identity_link"
export IDENTITY_LINK_TOKEN_SECRET="change-me"
alembic upgrade head
uvicorn identity_link.api:build_app --factory --host 0.0.0.0 --port 8000
```

Endpoints: `POST /sdk/track`, `POST /sdk/set-user`, `POST /events/ingest`, `GET /health`.

`pip install -e .` makes the `identity_link` package importable (src layout), which
is required for `uvicorn` and recommended for `alembic`; the test suite works
without installation via `pytest.ini` (`pythonpath = . src`).

## Offline / containerized run

```bash
docker compose up -d db          # PostgreSQL 16 (postgres:16-alpine) on :5432
export IDENTITY_LINK_DATABASE_URL="postgresql+psycopg2://identity:identity@<db-host>:5432/identity_link"
export IDENTITY_LINK_TOKEN_SECRET="change-me"
alembic upgrade head
uvicorn identity_link.api:build_app --factory --host 0.0.0.0 --port 8000
```

Deterministic self-test subset (no database, no network):

```bash
python -m pytest   tests/test_sdk_anon_id.py::test_first_launch_generates_v4   tests/test_sdk_anon_id.py::test_reused_on_relaunch   tests/test_sdk_anon_id.py::test_corrupted_store_regenerated   tests/test_sdk_anon_id.py::test_non_v4_id_regenerated   tests/test_attribution.py::test_sdk_set_user_sends_token_and_anon_id   tests/test_attribution.py::test_sdk_track_without_token_omits_auth_header   -q
```

## Test

```bash
export IDENTITY_LINK_DATABASE_URL="postgresql+psycopg2://<user>:<password>@<db-host>:5432/identity_link_test"
export IDENTITY_LINK_TEST_BASE_URL="postgresql+psycopg2://<user>:<password>@<db-host>:5432/postgres"
export IDENTITY_LINK_TOKEN_SECRET="test-secret-fabricated-not-a-real-key"
python -m pytest tests/ -q
```

Tests run against a real PostgreSQL 16 instance: the conftest creates the test
database, drops/recreates the public schema and runs `alembic upgrade head` —
the migration file is the only schema source (no `create_all`).

## SDK side

```python
from identity_link.sdk.client import AnonIdStore, SdkClient

store = AnonIdStore("./data/anon_id.json")
sdk = SdkClient(store, "https://your-server")
sdk.track("page_view")                    # anonymous event (no token)
sdk.set_user(token)                       # after member auth; writes auth_success + link
sdk.track("member_home", token=token)     # contact_id derived server-side from token
```

If the store file is missing, corrupt, or holds a non-v4 id, a fresh UUID v4 is
generated and persisted atomically.

## Integration points (stubs in this ticket, per the ticket brief)

| Stub | Where | Real integration |
|---|---|---|
| S3-MINI member token | `identity_link/tokens.py` (HMAC-signed payload with `sub`=contact_id, `exp`) | Replace with real S3-MINI token verification; `contact_id_from_token()` is the single derivation point |
| S2-CRM contact id | `sub` claim in the token payload | The verified token's `sub` is the S2-CRM contact id |
| TRK-002 event schema | `track_event` table (event_type, anon_id, contact_id, props JSONB) | Align column set if TRK-008 lands a different schema |
| TRK-009 aggregation | `identity_link/attribution.py` (attribution join) | The daily aggregation job calls these queries; aggregation itself is out of scope here |

Stub limitations (by design in this ticket): `org_id`/`site_id` on requests are
accepted and persisted as provided (defaults from `IDENTITY_LINK_DEFAULT_ORG_ID` /
`IDENTITY_LINK_DEFAULT_SITE_ID`, falling back to `org-demo-0000`/`site-demo-0000` when unset); tenant-level authorization/ validation belongs to
a separate multi-tenant ticket and is not implemented here.

## Layout

```
src/identity_link/
  api.py            FastAPI routes (factory: build_app)
  service.py        conflict-safe link write logic (INSERT ... ON CONFLICT DO NOTHING)
  models.py         TrackEvent / TrackIdentityLink / IdentityLinkConflict
  tokens.py         member-token stub (sign/verify, contact_id derivation)
  attribution.py    TRK-009 integration queries
  sdk/client.py     AnonIdStore (v4, persisted) + SdkClient
migrations/         Alembic (0001_track_identity_link)
tests/              pytest suite (real PostgreSQL 16)
```
