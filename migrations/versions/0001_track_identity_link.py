"""track_event, track_identity_link, identity_link_conflict

Revision ID: 0001_track_identity_link
Revises:
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001_track_identity_link"
down_revision = None
branch_labels = None
depends_on = None

BUSINESS_COLUMNS = (
    sa.Column("org_id", sa.String(64), nullable=False, server_default="org-demo-0000"),
    sa.Column("site_id", sa.String(64), nullable=False, server_default="site-demo-0000"),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column(
        "updated_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    ),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
)


def upgrade() -> None:
    op.create_table(
        "track_event",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("anon_id", UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=True),
        sa.Column("props", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        *BUSINESS_COLUMNS,
    )
    op.create_index("ix_track_event_anon_id", "track_event", ["anon_id"])

    op.create_table(
        "track_identity_link",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("anon_id", UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "linked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("source", sa.String(64), nullable=False),
        *BUSINESS_COLUMNS,
        sa.UniqueConstraint("anon_id", name="uq_track_identity_link_anon_id"),
    )

    op.create_table(
        "identity_link_conflict",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("anon_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "existing_link_id",
            UUID(as_uuid=True),
            sa.ForeignKey("track_identity_link.id"),
            nullable=False,
        ),
        sa.Column("existing_contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("attempted_contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.String(128), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        *BUSINESS_COLUMNS,
    )
    op.create_index(
        "ix_identity_link_conflict_anon_id", "identity_link_conflict", ["anon_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_identity_link_conflict_anon_id", table_name="identity_link_conflict")
    op.drop_table("identity_link_conflict")
    op.drop_table("track_identity_link")
    op.drop_index("ix_track_event_anon_id", table_name="track_event")
    op.drop_table("track_event")
