"""Aggregation-side attribution query (integration point for S3-TRK-009).

TRK-009 daily aggregation itself is out of scope for this ticket; this module
provides the join the aggregation layer will call: raw pre-auth events
(contact_id IS NULL, not rewritten) are attributed to the contact through
track_identity_link by anon_id.
"""
import uuid

from sqlalchemy import select

from .models import TrackEvent, TrackIdentityLink


def attributed_pre_auth_events(session, *, org_id: str | None = None):
    """Yield rows: (event_id, anon_id, event_type, linked_contact_id).

    Only events that are still anonymous in the raw table (contact_id IS NULL)
    but whose anon_id has a link are attributed. The raw rows themselves are
    read, never modified.
    """
    stmt = (
        select(
            TrackEvent.id.label("event_id"),
            TrackEvent.anon_id.label("anon_id"),
            TrackEvent.event_type.label("event_type"),
            TrackEvent.created_at.label("event_time"),
            TrackIdentityLink.contact_id.label("attributed_contact_id"),
        )
        .join(TrackIdentityLink, TrackIdentityLink.anon_id == TrackEvent.anon_id)
        .where(TrackEvent.contact_id.is_(None))
        .where(TrackIdentityLink.deleted_at.is_(None))
        .order_by(TrackEvent.created_at)
    )
    if org_id is not None:
        stmt = stmt.where(TrackEvent.org_id == org_id)
    return session.execute(stmt).all()


def contact_history(session, *, contact_id: uuid.UUID):
    """Full event view for a contact: post-auth events directly + pre-auth via link."""
    link_rows = (
        select(TrackIdentityLink.anon_id)
        .where(TrackIdentityLink.contact_id == contact_id)
        .where(TrackIdentityLink.deleted_at.is_(None))
        .scalar_subquery()
    )
    stmt = (
        select(TrackEvent)
        .where(
            (TrackEvent.contact_id == contact_id)
            | (TrackEvent.contact_id.is_(None) & TrackEvent.anon_id.in_(link_rows))
        )
        .order_by(TrackEvent.created_at)
    )
    return session.execute(stmt).scalars().all()
