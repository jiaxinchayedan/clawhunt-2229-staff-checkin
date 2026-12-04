# -*- coding: utf-8 -*-
"""Core QR check-in verification.

Result codes short-circuit in this fixed order:

    bad_signature -> expired_code -> wrong_event -> revoked -> not_confirmed
    -> already_checked_in -> outside_window -> ok

A duplicate scan is idempotent even after the window closes: `already_checked_in`
is decided before `outside_window`. Every branch writes one audit row. Only `ok`
writes a check-in row and an outbox `checkin.created` event, in the same
transaction.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.iam.base import Viewer
from app.models.event import Event, EventCheckin, EventSignup, OutboxEvent
from app.schemas.checkin import CheckinRequest
from app.services.audit import record_checkin_audit
from app.services.ratelimit import RateLimiter
from app.services.ticket import BadSignatureError, verify_ticket_payload

# The eight result codes promised to the customer.
RESULT_CODES = (
    "ok",
    "already_checked_in",
    "expired_code",
    "bad_signature",
    "wrong_event",
    "revoked",
    "not_confirmed",
    "outside_window",
)

MESSAGES = {
    "ok": "签到成功",
    "already_checked_in": "该票已签到",
    "expired_code": "二维码已过期，请会员刷新",
    "bad_signature": "二维码无效，请会员刷新",
    "wrong_event": "二维码不属于当前活动",
    "revoked": "该票已作废",
    "not_confirmed": "报名尚未确认，不能签到",
    "outside_window": "不在签到时间内",
    "rate_limited": "操作过于频繁，请稍后再试",
}


@dataclass
class Outcome:
    status_code: int
    body: dict


def _audit(
    viewer: Viewer,
    event_id: uuid.UUID | None,
    result_code: str,
    detail: dict | None = None,
    client_scan_at: datetime | None = None,
) -> None:
    if viewer.user_id is None or viewer.org_id is None:
        raise RuntimeError("audit requires an authenticated staff viewer")
    payload = dict(detail or {})
    if client_scan_at is not None:
        payload["client_scan_at"] = client_scan_at.isoformat()
    record_checkin_audit(
        actor_id=viewer.user_id,
        org_id=viewer.org_id,
        site_id=viewer.site_id,
        event_id=event_id,
        result_code=result_code,
        detail=payload,
    )


def _fail(
    viewer: Viewer,
    event_id: uuid.UUID | None,
    code: str,
    client_scan_at: datetime | None = None,
    **extra: object,
) -> Outcome:
    _audit(viewer, event_id, code, {"result": code}, client_scan_at=client_scan_at)
    body = {"result": code, "message": MESSAGES[code]}
    body.update({k: v for k, v in extra.items() if v is not None})
    return Outcome(200, body)


def perform_checkin(
    db: Session,
    viewer: Viewer,
    request: CheckinRequest,
    now: datetime,
    limiter: RateLimiter,
) -> Outcome:
    if viewer.user_id is None or viewer.org_id is None:
        raise RuntimeError("check-in requires an authenticated staff viewer")

    # Rate limit first: it protects every downstream query.
    if not limiter.allow(str(viewer.user_id), now.timestamp()):
        _audit(
            viewer,
            request.event_id,
            "rate_limited",
            {"result": "rate_limited"},
            client_scan_at=request.client_scan_at,
        )
        return Outcome(
            429,
            {"result": "rate_limited", "message": MESSAGES["rate_limited"]},
        )

    # 1. Signature.
    try:
        claims = verify_ticket_payload(
            request.qr_payload, settings.ticket_hmac_secret
        )
    except BadSignatureError:
        return _fail(
            viewer, request.event_id, "bad_signature",
            client_scan_at=request.client_scan_at,
        )

    # 2. QR expiry (signed expiry; the row keeps the same value for auditing).
    if now >= claims.expires_at:
        return _fail(
            viewer, request.event_id, "expired_code",
            client_scan_at=request.client_scan_at,
        )

    signup = db.execute(
        select(EventSignup).where(
            EventSignup.ticket_no == claims.ticket_no,
            EventSignup.deleted_at.is_(None),
            EventSignup.org_id == viewer.org_id,
        )
    ).scalar_one_or_none()
    if signup is None:
        return _fail(
            viewer, request.event_id, "bad_signature",
            client_scan_at=request.client_scan_at,
        )
    # The ticket row may expire earlier than the signed payload (the member
    # refreshes the QR by extending qr_expires_at). Honour the earlier one.
    if now >= signup.qr_expires_at:
        return _fail(
            viewer, request.event_id, "expired_code",
            client_scan_at=request.client_scan_at,
        )

    # The target event must be visible to this staff member's site.
    event = db.execute(
        select(Event).where(
            Event.id == request.event_id,
            Event.site_id == viewer.site_id,
            Event.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if event is None:
        _audit(
            viewer,
            request.event_id,
            "event_not_found",
            {"result": "event_not_found"},
            client_scan_at=request.client_scan_at,
        )
        # A 404 is a transport-level error, not one of the eight result codes.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "EVENT_NOT_FOUND", "message": "活动不存在"},
        )

    ticket_event = db.execute(
        select(Event).where(
            Event.id == signup.event_id,
            Event.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if ticket_event is None or ticket_event.site_id != viewer.site_id:
        # A ticket from another site is treated as invalid, never "wrong event"
        # (which would leak the other site's event title).
        return _fail(
            viewer, event.id, "bad_signature",
            client_scan_at=request.client_scan_at,
        )

    # 3. Ticket belongs to the scanned event.
    if signup.event_id != event.id:
        return _fail(
            viewer,
            event.id,
            "wrong_event",
            client_scan_at=request.client_scan_at,
            correct_event_title=ticket_event.title,
        )

    # 4. Revoked.
    if signup.ticket_revoked_at is not None:
        return _fail(
            viewer, event.id, "revoked",
            client_scan_at=request.client_scan_at,
        )

    # 5. Signup must be confirmed.
    if signup.status != "confirmed":
        return _fail(
            viewer, event.id, "not_confirmed",
            client_scan_at=request.client_scan_at,
        )

    # 6. Duplicate scan: idempotent even after the window closes.
    existing = db.execute(
        select(EventCheckin)
        .where(
            EventCheckin.signup_id == signup.id,
            EventCheckin.deleted_at.is_(None),
        )
        .order_by(EventCheckin.checked_in_at.asc())
    ).scalars().first()
    if existing is not None:
        return _fail(
            viewer,
            event.id,
            "already_checked_in",
            client_scan_at=request.client_scan_at,
            first_checkin_at=existing.checked_in_at,
            operator_name=existing.operator_name,
        )

    # 7. Time window: [start - open, end + close].
    window_open = event.start_at - timedelta(minutes=settings.checkin_open_minutes)
    window_close = event.end_at + timedelta(minutes=settings.checkin_close_minutes)
    if not (window_open <= now <= window_close):
        return _fail(
            viewer, event.id, "outside_window",
            client_scan_at=request.client_scan_at,
        )

    # 8/9. Race-safe insert: the partial unique index decides the winner.
    stmt = (
        pg_insert(EventCheckin)
        .values(
            id=uuid.uuid4(),
            org_id=viewer.org_id,
            site_id=viewer.site_id,
            created_by=viewer.user_id,
            event_id=event.id,
            signup_id=signup.id,
            method="qr",
            operator_id=viewer.user_id,
            operator_name=viewer.display_name,
            checked_in_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=["signup_id"],
            index_where=EventCheckin.deleted_at.is_(None),
        )
        .returning(EventCheckin.id)
    )
    inserted_id = db.execute(stmt).scalar_one_or_none()
    if inserted_id is None:
        db.rollback()
        existing = db.execute(
            select(EventCheckin)
            .where(
                EventCheckin.signup_id == signup.id,
                EventCheckin.deleted_at.is_(None),
            )
            .order_by(EventCheckin.checked_in_at.asc())
        ).scalars().first()
        first_checkin_at = existing.checked_in_at if existing else None
        operator_name = existing.operator_name if existing else None
        return _fail(
            viewer,
            event.id,
            "already_checked_in",
            client_scan_at=request.client_scan_at,
            first_checkin_at=first_checkin_at,
            operator_name=operator_name,
        )

    # First time at this site? Count this member's other check-ins at the site.
    prior = db.execute(
        select(func.count())
        .select_from(EventCheckin)
        .join(EventSignup, EventSignup.id == EventCheckin.signup_id)
        .join(Event, Event.id == EventCheckin.event_id)
        .where(
            EventSignup.user_id == signup.user_id,
            Event.site_id == viewer.site_id,
            EventCheckin.deleted_at.is_(None),
            EventCheckin.signup_id != signup.id,
        )
    ).scalar_one()
    first_time_at_site = prior == 0

    db.add(
        OutboxEvent(
            org_id=viewer.org_id,
            site_id=viewer.site_id,
            created_by=viewer.user_id,
            event_type="checkin.created",
            payload={
                "event_id": str(event.id),
                "signup_id": str(signup.id),
                "method": "qr",
                "operator_id": str(viewer.user_id),
                "checked_in_at": now.isoformat(),
            },
        )
    )
    db.commit()

    _audit(
        viewer,
        event.id,
        "ok",
        {"result": "ok", "signup_id": str(signup.id)},
        client_scan_at=request.client_scan_at,
    )

    return Outcome(
        200,
        {
            "result": "ok",
            "message": MESSAGES["ok"],
            "attendee_name": signup.attendee_name,
            "company": signup.company_name,
            "ticket_last4": signup.ticket_no[-4:],
            "first_time_at_site": first_time_at_site,
        },
    )
