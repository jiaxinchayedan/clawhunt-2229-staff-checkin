# -*- coding: utf-8 -*-
"""Acceptance criterion 5: the response never contains contact keys."""
from __future__ import annotations

from tests.conftest import PATH, STAFF_HEADERS, body, ticket_for

FORBIDDEN = {"phone", "mobile", "email", "wechat", "weixin"}


def _walk_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_keys(item)


def test_response_has_no_contact_keys(client, engine, seed):
    response = client.post(
        PATH, json=body(seed.event_id, ticket_for(seed.ticket_no)), headers=STAFF_HEADERS
    )
    assert response.status_code == 200
    keys = {key.lower() for key in _walk_keys(response.json())}
    assert keys & FORBIDDEN == set()


def test_no_contact_keys_on_failure_paths(client, engine, seed):
    payload = ticket_for(seed.ticket_no)
    tampered = payload[:-1] + ("0" if payload[-1] != "0" else "1")
    for bad_payload in (tampered, payload):
        response = client.post(
            PATH, json=body(seed.event_id, bad_payload), headers=STAFF_HEADERS
        )
        keys = {key.lower() for key in _walk_keys(response.json())}
        assert keys & FORBIDDEN == set()
