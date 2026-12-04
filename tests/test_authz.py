# -*- coding: utf-8 -*-
"""Acceptance criterion 3: non-staff callers get 403; other-site events get 404."""
from __future__ import annotations

from tests.conftest import MEMBER_HEADERS, PATH, body, ticket_for

ADMIN_HEADERS = {"Authorization": "Bearer demo-admin-token"}
SITE_B_HEADERS = {"Authorization": "Bearer demo-site-b-staff-token"}


def test_member_is_forbidden(client, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=MEMBER_HEADERS
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error_code"] == "FORBIDDEN_ROLE"


def test_anonymous_is_401(client, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no))
    )
    assert response.status_code == 401


def test_site_admin_is_allowed(client, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=ADMIN_HEADERS
    )
    assert response.status_code == 200
    assert response.json()["result"] == "ok"


def test_other_site_event_is_404(client, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=SITE_B_HEADERS
    )
    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "EVENT_NOT_FOUND"
