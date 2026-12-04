# -*- coding: utf-8 -*-
"""Baseline tables for the staff QR check-in service.

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

AUDIT_COLUMNS = [
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("org_id", UUID(as_uuid=True), nullable=False),
    sa.Column("site_id", UUID(as_uuid=True), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("created_by", UUID(as_uuid=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
]


def upgrade() -> None:
    op.create_table(
        "events",
        *AUDIT_COLUMNS,
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="published"),
        sa.CheckConstraint("end_at > start_at", name="ck_events_time_order"),
    )
    op.create_index("ix_events_site_start", "events", ["site_id", "start_at"])
    op.create_index("ix_events_status", "events", ["status"])

    op.create_table(
        "event_signups",
        *AUDIT_COLUMNS,
        sa.Column("event_id", UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attendee_name", sa.String(80), nullable=False),
        sa.Column("company_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("ticket_no", sa.String(40), nullable=False),
        sa.Column("ticket_revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("qr_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ticket_no", name="uq_event_signups_ticket_no"),
    )
    op.create_index("ix_event_signups_event_id", "event_signups", ["event_id"])
    op.create_index("ix_event_signups_user_id", "event_signups", ["user_id"])
    op.create_index("ix_event_signups_event_status", "event_signups", ["event_id", "status"])
    op.create_index("ix_event_signups_event_user", "event_signups", ["event_id", "user_id"])

    op.create_table(
        "event_checkins",
        *AUDIT_COLUMNS,
        sa.Column("event_id", UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signup_id", UUID(as_uuid=True), sa.ForeignKey("event_signups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("operator_id", UUID(as_uuid=True), nullable=False),
        sa.Column("operator_name", sa.String(80), nullable=False, server_default=""),
        sa.Column("reason", sa.String(160), nullable=True),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_event_checkins_event", "event_checkins", ["event_id"])
    op.create_index(
        "uq_event_checkins_signup_active",
        "event_checkins",
        ["signup_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "audit_logs",
        *AUDIT_COLUMNS,
        sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("result_code", sa.String(40), nullable=False),
        sa.Column("detail", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_audit_logs_event_created", "audit_logs", ["event_id", "created_at"])

    op.create_table(
        "outbox_events",
        *AUDIT_COLUMNS,
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_outbox_events_event_type", "outbox_events", ["event_type"])


def downgrade() -> None:
    op.drop_table("outbox_events")
    op.drop_table("audit_logs")
    op.drop_table("event_checkins")
    op.drop_table("event_signups")
    op.drop_table("events")
