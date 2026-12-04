# -*- coding: utf-8 -*-
"""Acceptance criterion 1: each of the eight result codes has a test case."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.iam.stub import ORG_ID, SITE_A, USER_STAFF
from app.models.event import Event, EventCheckin, EventSignup
from app.services.checkin import RESULT_CODES
from tests.conftest import (
    NOW,
    PATH,
    STAFF_HEADERS,
    body,
    create_event,
    ticket_for,
)


def _update_signup(engine, signup_id: uuid.UUID, **values) -> None:
    with Session(engine) as session:
        session.execute(
            update(EventSignup).where(EventSignup.id == signup_id).values(**values)
        )
        session.commit()


def _update_event(engine, event_id: uuid.UUID, **values) -> None:
    with Session(engine) as session:
        session.execute(update(Event).where(Event.id == event_id).values(**values))
        session.commit()


def _add_checkin(engine, seed, operator_name: str = "员工小周") -> None:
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
                operator_name=operator_name,
                checked_in_at=NOW - timedelta(minutes=5),
            )
        )
        session.commit()


def _scenario_ok(engine, seed):
    return seed.event_id, ticket_for(seed.ticket_no)


def _scenario_bad_signature(engine, seed):
    payload = ticket_for(seed.ticket_no)
    tampered = payload[:-1] + ("0" if payload[-1] != "0" else "1")
    return seed.event_id, tampered


def _scenario_expired(engine, seed):
    return seed.event_id, ticket_for(seed.ticket_no, expires_at=NOW - timedelta(seconds=1))


def _scenario_wrong_event(engine, seed):
    other_event = create_event(engine, title="夏季闭门沙龙")
    return other_event, ticket_for(seed.ticket_no)


def _scenario_revoked(engine, seed):
    _update_signup(engine, seed.signup_id, ticket_revoked_at=NOW - timedelta(hours=1))
    return seed.event_id, ticket_for(seed.ticket_no)


def _scenario_not_confirmed(engine, seed):
    _update_signup(engine, seed.signup_id, status="waitlisted")
    return seed.event_id, ticket_for(seed.ticket_no)


def _scenario_outside_window(engine, seed):
    _update_event(
        engine,
        seed.event_id,
        start_at=NOW + timedelta(hours=10),
        end_at=NOW + timedelta(hours=12),
    )
    return seed.event_id, ticket_for(seed.ticket_no)


def _scenario_already(engine, seed):
    _add_checkin(engine, seed)
    return seed.event_id, ticket_for(seed.ticket_no)


SCENARIOS = {
    "bad_signature": _scenario_bad_signature,
    "expired_code": _scenario_expired,
    "wrong_event": _scenario_wrong_event,
    "revoked": _scenario_revoked,
    "not_confirmed": _scenario_not_confirmed,
    "outside_window": _scenario_outside_window,
    "already_checked_in": _scenario_already,
    "ok": _scenario_ok,
}


def test_scenarios_cover_all_eight_codes():
    assert set(SCENARIOS) == set(RESULT_CODES)
    assert len(RESULT_CODES) == 8


@pytest.mark.parametrize("code", list(SCENARIOS))
def test_each_result_code(code, client, engine, seed):
    event_id, payload = SCENARIOS[code](engine, seed)
    response = client.post(
        PATH, json=body(event_id, payload), headers=STAFF_HEADERS
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"] == code


def test_ok_payload_fields(client, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    data = response.json()
    assert data["attendee_name"] == "会员甲"
    assert data["company"] == "虚构科技有限公司"
    assert data["ticket_last4"] == "9f2c"
    assert data["first_time_at_site"] is True


def test_already_checked_in_returns_first_time_and_operator(client, engine, seed):
    _add_checkin(engine, seed, operator_name="员工小周")
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    data = response.json()
    assert data["result"] == "already_checked_in"
    assert data["operator_name"] == "员工小周"
    assert datetime.fromisoformat(data["first_checkin_at"]) == NOW - timedelta(minutes=5)


def test_wrong_event_reports_correct_event_title(client, engine, seed):
    other_event = create_event(engine, title="夏季闭门沙龙")
    response = client.post(
        PATH,
        json=body(other_event, ticket_for(seed.ticket_no)),
        headers=STAFF_HEADERS,
    )
    assert response.json()["result"] == "wrong_event"
    assert response.json()["correct_event_title"] == "春季资源对接会"


def test_empty_qr_payload_is_422(client, seed):
    response = client.post(
        PATH,
        json={"event_id": str(seed.event_id), "qr_payload": ""},
        headers=STAFF_HEADERS,
    )
    assert response.status_code == 422


def test_only_one_checkin_row_per_ticket(client, engine, seed):
    payload = ticket_for(seed.ticket_no)
    client.post(PATH, json=body(seed.event_id, payload), headers=STAFF_HEADERS)
    client.post(PATH, json=body(seed.event_id, payload), headers=STAFF_HEADERS)
    with Session(engine) as session:
        count = session.execute(select(func.count()).select_from(EventCheckin)).scalar_one()
    assert count == 1
