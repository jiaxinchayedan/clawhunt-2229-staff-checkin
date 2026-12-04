# -*- coding: utf-8 -*-
"""Request/response models for the staff check-in endpoint.

The response model is a strict whitelist (`extra="forbid"`). Member phone,
email and WeChat values are not part of any model, so they cannot leak even if
the database row grows new columns later.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CheckinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: uuid.UUID
    qr_payload: str = Field(min_length=1, max_length=512)
    # Recorded for audit only; the server never trusts it for the time window.
    client_scan_at: datetime | None = None


class CheckinResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: str
    message: str
    attendee_name: str | None = None
    company: str | None = None
    ticket_last4: str | None = None
    first_time_at_site: bool | None = None
    first_checkin_at: datetime | None = None
    operator_name: str | None = None
    correct_event_title: str | None = None
