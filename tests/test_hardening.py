# -*- coding: utf-8 -*-
"""Regression tests for the v2 hardening pass (independent review findings)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.event import AuditLog, Event, EventCheckin, EventSignup
from app.services.ticket import _sign
from app.iam.stub import ORG_ID, SITE_A, USER_STAFF
from tests.conftest import (
    NOW,
    PATH,
    STAFF_HEADERS,
    body,
    create_event,
    ticket_for,
)


def _audit_rows(engine) -> list[AuditLog]:
    with Session(engine) as session:
        return list(session.execute(select(AuditLog)).scalars().all())


def test_non_ascii_signature_is_bad_signature_not_500(client, engine, seed):
    payload = f"{ticket_for(seed.ticket_no)}中文"
    # Replace the signature with non-ASCII text: signature check must fail
    # cleanly instead of raising TypeError inside hmac.compare_digest.
    parts = payload.split(".")
    payload = ".".join(parts[:3] + ["中文签名"])
    response = client.post(
        PATH, json=body(seed.event_id, payload), headers=STAFF_HEADERS
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "bad_signature"
    rows = _audit_rows(engine)
    assert [row.result_code for row in rows] == ["bad_signature"]


def test_absurd_signed_epoch_is_bad_signature_not_500(client, engine, seed):
    epoch = 253402300800  # year 10000
    signature = _sign("test-only-secret-do-not-use-in-prod", seed.ticket_no, epoch)
    payload = f"v1.{seed.ticket_no}.{epoch}.{signature}"
    response = client.post(
        PATH, json=body(seed.event_id, payload), headers=STAFF_HEADERS
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "bad_signature"
    assert [row.result_code for row in _audit_rows(engine)] == ["bad_signature"]


def test_client_scan_at_is_persisted_in_audit(client, engine, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    rows = _audit_rows(engine)
    assert len(rows) == 1
    assert rows[0].detail["client_scan_at"] == NOW.isoformat()


def test_db_qr_expiry_is_enforced(client, engine, seed):
    with Session(engine) as session:
        session.execute(
            update(EventSignup)
            .where(EventSignup.id == seed.signup_id)
            .values(qr_expires_at=NOW - timedelta(seconds=1))
        )
        session.commit()
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    assert response.json()["result"] == "expired_code"


def test_wrong_event_does_not_leak_soft_deleted_title(client, engine, seed):
    with Session(engine) as session:
        session.execute(
            update(Event)
            .where(Event.id == seed.event_id)
            .values(deleted_at=datetime(2026, 1, 1))
        )
        session.commit()
    other_event = create_event(engine, title="另一场活动")
    response = client.post(
        PATH,
        json=body(other_event, ticket_for(seed.ticket_no)),
        headers=STAFF_HEADERS,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["result"] == "bad_signature"
    assert "correct_event_title" not in payload


def test_duplicate_after_window_returns_already_checked_in(client, engine, seed):
    """A duplicate scan is idempotent even after the check-in window closes."""
    with Session(engine) as session:
        session.add(
            EventCheckin(
                org_id=ORG_ID,
                site_id=SITE_A,
                created_by=USER_STAFF,
                event_id=seed.event_id,
                signup_id=seed.signup_id,
                method="qr",
                operator_id=USER_STAFF,
                operator_name="员工小周",
                checked_in_at=NOW - timedelta(hours=4),
            )
        )
        session.execute(
            update(Event)
            .where(Event.id == seed.event_id)
            .values(
                start_at=NOW - timedelta(hours=4),
                end_at=NOW - timedelta(hours=2),
            )
        )
        session.commit()
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    assert response.json()["result"] == "already_checked_in"


def test_lone_surrogate_payload_returns_422_not_500(client, seed):
    raw = (
        b'{"event_id":"' + str(seed.event_id).encode("ascii")
        + b'","qr_payload":"v1.a.1.'
        + b"\\ud800"
        + b'"}'
    )
    response = client.post(
        PATH,
        content=raw,
        headers={**STAFF_HEADERS, "Content-Type": "application/json"},
    )
    assert response.status_code == 422, response.text
