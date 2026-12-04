# -*- coding: utf-8 -*-
"""Acceptance criterion 2: two concurrent scans of one ticket write one row."""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import app
from app.models.event import EventCheckin
from tests.conftest import PATH, STAFF_HEADERS, body, ticket_for


def test_two_concurrent_scans_write_one_row(engine, seed):
    payload = body(seed.event_id, ticket_for(seed.ticket_no))
    barrier = threading.Barrier(2)
    results: list[tuple[int, dict]] = []
    lock = threading.Lock()

    def worker() -> None:
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            response = client.post(PATH, json=payload, headers=STAFF_HEADERS)
            with lock:
                results.append((response.status_code, response.json()))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(results) == 2
    assert {status for status, _ in results} == {200}
    assert {item["result"] for _, item in results} == {"ok", "already_checked_in"}

    with Session(engine) as session:
        count = session.execute(
            select(func.count()).select_from(EventCheckin)
        ).scalar_one()
    assert count == 1
