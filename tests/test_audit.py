# -*- coding: utf-8 -*-
"""Acceptance criterion 4: failed verifications also write an audit row."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.event import AuditLog, Event, EventCheckin, OutboxEvent
from tests.conftest import NOW, PATH, STAFF_HEADERS, body, ticket_for


def _count(engine, model) -> int:
    with Session(engine) as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


def test_failed_verifications_write_audit_rows(client, engine, seed):
    bad = ticket_for(seed.ticket_no)
    bad = bad[:-1] + ("0" if bad[-1] != "0" else "1")
    expired = ticket_for(seed.ticket_no, expires_at=NOW - timedelta(seconds=1))

    r1 = client.post(PATH, json=body(seed.event_id, bad), headers=STAFF_HEADERS)
    r2 = client.post(PATH, json=body(seed.event_id, expired), headers=STAFF_HEADERS)

    with Session(engine) as session:
        session.execute(
            update(Event)
            .where(Event.id == seed.event_id)
            .values(start_at=NOW + timedelta(hours=10), end_at=NOW + timedelta(hours=12))
        )
        session.commit()
    r3 = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )

    assert [r1.json()["result"], r2.json()["result"], r3.json()["result"]] == [
        "bad_signature",
        "expired_code",
        "outside_window",
    ]

    with Session(engine) as session:
        rows = session.execute(select(AuditLog)).scalars().all()
        by_code = {}
        for row in rows:
            by_code[row.result_code] = by_code.get(row.result_code, 0) + 1
            assert row.actor_id is not None
            assert row.event_id == seed.event_id
    assert by_code == {"bad_signature": 1, "expired_code": 1, "outside_window": 1}
    assert _count(engine, EventCheckin) == 0


def test_success_also_writes_audit(client, engine, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    with Session(engine) as session:
        row = session.execute(select(AuditLog)).scalars().one()
    assert row.result_code == "ok"
    assert row.action == "staff.checkin.verify"


def test_success_emits_checkin_created_outbox(client, engine, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    with Session(engine) as session:
        row = session.execute(select(OutboxEvent)).scalars().one()
    assert row.event_type == "checkin.created"
    assert row.payload["signup_id"] == str(seed.signup_id)
    assert row.payload["method"] == "qr"
    assert row.published_at is None
