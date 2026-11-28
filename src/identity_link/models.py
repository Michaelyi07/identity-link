"""ORM models (SQLAlchemy 2 style).

Business tables carry the platform-wide convention columns:
id (UUID), org_id, site_id, created_at, created_by, updated_at, deleted_at (soft delete).
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, new_uuid


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)


class OrgSiteMixin:
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, default="org-demo-0000")
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="site-demo-0000")


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TrackEvent(TimestampMixin, OrgSiteMixin, Base):
    """Raw event rows. INSERT-only by design: no backfill/rewrite path exists."""

    __tablename__ = "track_event"

    id: Mapped[uuid.UUID] = _uuid_pk()
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    anon_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    props: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class TrackIdentityLink(TimestampMixin, OrgSiteMixin, Base):
    """One anon_id links to at most one contact (UNIQUE(anon_id)).

    linked_at is server time (timestamptz default now(), UTC-based).
    The original link row is never updated once written.
    """

    __tablename__ = "track_identity_link"
    __table_args__ = (
        UniqueConstraint("anon_id", name="uq_track_identity_link_anon_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    anon_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)


class IdentityLinkConflict(TimestampMixin, OrgSiteMixin, Base):
    """Conflict record: a linked anon_id saw a different contact. Original link untouched."""

    __tablename__ = "identity_link_conflict"
    __table_args__ = (
        Index("ix_identity_link_conflict_anon_id", "anon_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    anon_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    existing_link_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("track_identity_link.id"), nullable=False
    )
    existing_contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    attempted_contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
