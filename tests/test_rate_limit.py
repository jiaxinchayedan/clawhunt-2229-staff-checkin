# -*- coding: utf-8 -*-
"""Hard requirement: five checks per employee per second."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.event import AuditLog
from tests.conftest import PATH, body, ticket_for

STAFF2_HEADERS = {"Authorization": "Bearer demo-staff2-token"}


def test_sixth_call_in_same_second_is_429(client, engine, seed):
    payload = body(seed.event_id, ticket_for(seed.ticket_no))
    headers = {"Authorization": "Bearer demo-staff-token"}
    codes = []
    bodies = []
    for _ in range(6):
        response = client.post(PATH, json=payload, headers=headers)
        codes.append(response.status_code)
        bodies.append(response.json())

    assert codes[:5] == [200] * 5
    assert codes[5] == 429
    assert bodies[5]["result"] == "rate_limited"

    with Session(engine) as session:
        limited = session.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.result_code == "rate_limited")
        ).scalar_one()
    assert limited == 1


def test_another_employee_is_not_limited(client, seed):
    payload = body(seed.event_id, ticket_for(seed.ticket_no))
    for _ in range(5):
        client.post(PATH, json=payload, headers={"Authorization": "Bearer demo-staff-token"})
    response = client.post(PATH, json=payload, headers=STAFF2_HEADERS)
    assert response.status_code == 200
