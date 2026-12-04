# -*- coding: utf-8 -*-
"""Tables used by the staff QR check-in endpoint.

Every business table carries the seven audit columns from `AuditMixin`.
`event_checkins` has a partial unique index on `signup_id` (only live rows),
which is what makes a double scan collapse into a single check-in row even
under concurrency.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import AuditMixin, Base


class Event(Base, AuditMixin):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_site_start", "site_id", "start_at"),
        CheckConstraint("end_at > start_at", name="ck_events_time_order"),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="published", index=True
    )


class EventSignup(Base, AuditMixin):
    __tablename__ = "event_signups"
    __table_args__ = (
        UniqueConstraint("ticket_no", name="uq_event_signups_ticket_no"),
        Index("ix_event_signups_event_status", "event_id", "status"),
        Index("ix_event_signups_event_user", "event_id", "user_id"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    # confirmed / waitlisted / pending_review
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    attendee_name: Mapped[str] = mapped_column(String(80), nullable=False)
    company_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    # Full ticket number. Only the last four characters are ever returned.
    ticket_no: Mapped[str] = mapped_column(String(40), nullable=False)
    ticket_revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    qr_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class EventCheckin(Base, AuditMixin):
    __tablename__ = "event_checkins"
    __table_args__ = (
        Index(
            "uq_event_checkins_signup_active",
            "signup_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_event_checkins_event", "event_id"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
    )
    signup_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("event_signups.id", ondelete="CASCADE"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    operator_name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    checked_in_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class AuditLog(Base, AuditMixin):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_event_created", "event_id", "created_at"),)

    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    result_code: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class OutboxEvent(Base, AuditMixin):
    __tablename__ = "outbox_events"

    event_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
