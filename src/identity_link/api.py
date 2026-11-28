"""FastAPI app (factory per test for state isolation).

Routes:
- POST /sdk/track      : SDK event ingestion; server derives contact_id from the
                         Bearer token (S3-MINI stub). A client-supplied contact_id
                         in the body is always ignored.
- POST /sdk/set-user   : SDK setUser call after successful member auth; writes an
                         auth_success event and the identity link.
- POST /events/ingest  : generic event ingestion endpoint; an auth_success event
                         (with valid token) triggers the identity-link write.
- GET  /health         : liveness.
"""
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import config, tokens
from .db import make_session_factory, new_uuid
from .models import TrackEvent
from .service import record_auth_success


class TrackIn(BaseModel):
    anon_id: str
    event_type: str = Field(min_length=1, max_length=64)
    props: dict = Field(default_factory=dict)
    org_id: str = config.DEFAULT_ORG_ID
    site_id: str = config.DEFAULT_SITE_ID
    # Accepted but NEVER used: contact_id is server-derived from the token.
    contact_id: str | None = None


class SetUserIn(BaseModel):
    anon_id: str
    org_id: str = config.DEFAULT_ORG_ID
    site_id: str = config.DEFAULT_SITE_ID
    contact_id: str | None = None  # ignored, same rule as /sdk/track


class IngestIn(BaseModel):
    anon_id: str
    event_type: str
    props: dict = Field(default_factory=dict)
    org_id: str = config.DEFAULT_ORG_ID
    site_id: str = config.DEFAULT_SITE_ID
    contact_id: str | None = None  # ignored, same rule as /sdk/track


def _parse_uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=422, detail=f"invalid {field}: not a UUID")


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _derive_contact_id(authorization: str | None) -> uuid.UUID | None:
    """Server-side contact_id derivation from token signature (stub). None if no/invalid token."""
    token = _bearer(authorization)
    if token is None:
        return None
    sub = tokens.contact_id_from_token(token)
    if sub is None:
        return None
    try:
        return uuid.UUID(sub)
    except ValueError:
        return None


def build_app():
    app = FastAPI(title="identity-link", version="1.0.0")
    session_factory = make_session_factory()

    def _insert_event(session, *, anon_id, event_type, contact_id, props, org_id, site_id, source):
        event = TrackEvent(
            id=new_uuid(),
            event_type=event_type,
            anon_id=anon_id,
            contact_id=contact_id,
            props=dict(props),
            org_id=org_id,
            site_id=site_id,
            created_by=source,
        )
        session.add(event)
        session.commit()
        return event

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/sdk/track")
    def sdk_track(body: TrackIn, authorization: str | None = Header(default=None)):
        anon_id = _parse_uuid(body.anon_id, "anon_id")
        contact_id = _derive_contact_id(authorization)  # server-side only
        if body.event_type == "auth_success" and contact_id is None:
            raise HTTPException(
                status_code=401, detail="auth_success requires a valid member token"
            )
        session = session_factory()
        try:
            event = _insert_event(
                session,
                anon_id=anon_id,
                event_type=body.event_type,
                contact_id=contact_id,
                props=body.props,
                org_id=body.org_id,
                site_id=body.site_id,
                source="sdk",
            )
            response = {
                "event_id": str(event.id),
                "contact_id": str(contact_id) if contact_id else None,
            }
            if body.event_type == "auth_success":
                result = record_auth_success(
                    session,
                    anon_id=anon_id,
                    contact_id=contact_id,
                    source="auth_success",
                    org_id=body.org_id,
                    site_id=body.site_id,
                )
                response.update(
                    link_status=result["status"],
                    conflict_recorded=result["conflict_recorded"],
                )
            return response
        finally:
            session.close()

    @app.post("/sdk/set-user")
    def sdk_set_user(body: SetUserIn, authorization: str | None = Header(default=None)):
        anon_id = _parse_uuid(body.anon_id, "anon_id")
        contact_id = _derive_contact_id(authorization)
        if contact_id is None:
            raise HTTPException(status_code=401, detail="missing or invalid member token")
        session = session_factory()
        try:
            event = _insert_event(
                session,
                anon_id=anon_id,
                event_type="auth_success",
                contact_id=contact_id,
                props={"via": "sdk_set_user"},
                org_id=body.org_id,
                site_id=body.site_id,
                source="sdk",
            )
            result = record_auth_success(
                session,
                anon_id=anon_id,
                contact_id=contact_id,
                source="auth_success",
                org_id=body.org_id,
                site_id=body.site_id,
            )
            return {
                "event_id": str(event.id),
                "link_status": result["status"],
                "conflict_recorded": result["conflict_recorded"],
            }
        finally:
            session.close()

    @app.post("/events/ingest")
    def events_ingest(body: IngestIn, authorization: str | None = Header(default=None)):
        anon_id = _parse_uuid(body.anon_id, "anon_id")
        contact_id = _derive_contact_id(authorization)
        session = session_factory()
        try:
            if body.event_type == "auth_success" and contact_id is None:
                raise HTTPException(
                    status_code=401,
                    detail="auth_success requires a valid member token",
                )
            event = _insert_event(
                session,
                anon_id=anon_id,
                event_type=body.event_type,
                contact_id=contact_id,
                props=body.props,
                org_id=body.org_id,
                site_id=body.site_id,
                source="events_ingest",
            )
            response = {"event_id": str(event.id)}
            if body.event_type == "auth_success":
                result = record_auth_success(
                    session,
                    anon_id=anon_id,
                    contact_id=contact_id,
                    source="auth_success",
                    org_id=body.org_id,
                    site_id=body.site_id,
                )
                response.update(
                    link_status=result["status"],
                    conflict_recorded=result["conflict_recorded"],
                )
            return response
        finally:
            session.close()

    return app
