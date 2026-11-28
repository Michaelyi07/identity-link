"""Identity-link write logic (conflict-safe, race-safe).

Guarantees:
- One anon_id links to at most one contact (UNIQUE(anon_id) + INSERT ... ON CONFLICT DO NOTHING).
- A different contact on an already-linked anon_id is recorded as a conflict;
  the original link row is never overwritten (no UPDATE path on track_identity_link).
- Same-contact re-link is idempotent.
- Raw events (track_event) are never rewritten by this module.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import config
from .db import new_uuid
from .models import IdentityLinkConflict, TrackIdentityLink

CONFLICT_REASON = "anon_id_already_linked_to_different_contact"


def record_auth_success(
    session,
    *,
    anon_id: uuid.UUID,
    contact_id: uuid.UUID,
    source: str = "auth_success",
    org_id: str | None = None,
    site_id: str | None = None,
) -> dict:
    """Write the link for an auth_success. Returns {"status": linked|already_linked|conflict, ...}.

    Race-safe: the first committer wins the UNIQUE(anon_id) slot; the loser
    records a conflict row instead of touching the winner's link.
    org_id/site_id default to the env-provided context (config.py), never
    hardcoded literals in this signature.
    """
    org_id = org_id or config.DEFAULT_ORG_ID
    site_id = site_id or config.DEFAULT_SITE_ID
    existing = _find_link(session, anon_id)
    if existing is not None:
        return _resolve_against_winner(session, existing, anon_id, contact_id, source)

    stmt = (
        pg_insert(TrackIdentityLink.__table__)
        .values(
            id=new_uuid(),
            anon_id=anon_id,
            contact_id=contact_id,
            # linked_at omitted -> server_default now() (server time, UTC) applies
            source=source,
            org_id=org_id,
            site_id=site_id,
            created_by="identity_link",
        )
        .on_conflict_do_nothing(index_elements=[TrackIdentityLink.__table__.c.anon_id])
    )
    result = session.execute(stmt)
    if result.rowcount == 1:
        session.commit()
        winner = _find_link(session, anon_id)
        return {"status": "linked", "link_id": winner.id, "conflict_recorded": False}

    # Lost the race: someone else inserted the link for this anon_id first.
    session.rollback()
    winner = _find_link(session, anon_id)
    return _resolve_against_winner(session, winner, anon_id, contact_id, source)


def _find_link(session, anon_id: uuid.UUID) -> TrackIdentityLink | None:
    return session.execute(
        select(TrackIdentityLink).where(TrackIdentityLink.anon_id == anon_id)
    ).scalar_one_or_none()


def _resolve_against_winner(session, winner, anon_id, contact_id, source) -> dict:
    if winner.contact_id == contact_id:
        session.commit()
        return {"status": "already_linked", "link_id": winner.id, "conflict_recorded": False}
    conflict = IdentityLinkConflict(
        id=new_uuid(),
        anon_id=anon_id,
        existing_link_id=winner.id,
        existing_contact_id=winner.contact_id,
        attempted_contact_id=contact_id,
        reason=CONFLICT_REASON,
        source=source,
        created_by="identity_link",
    )
    session.add(conflict)
    session.commit()
    return {
        "status": "conflict",
        "link_id": winner.id,
        "conflict_recorded": True,
        "conflict_id": conflict.id,
        "existing_contact_id": winner.contact_id,
        "attempted_contact_id": contact_id,
    }
