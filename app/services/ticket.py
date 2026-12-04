# -*- coding: utf-8 -*-
"""Ticket QR payload signing and verification.

Payload format: ``v1.<ticket_no>.<expires_epoch>.<hmac_sha256_hex>``

The signature covers the version, ticket number and expiry, so a member cannot
change the event, extend the expiry or forge a ticket without the server-side
secret. The secret is read from ``TICKET_HMAC_SECRET`` only.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

VERSION = "v1"


class BadSignatureError(Exception):
    """Raised when the payload is malformed or the HMAC does not match."""


@dataclass(frozen=True)
class TicketClaims:
    ticket_no: str
    expires_at: datetime


def _sign(secret: str, ticket_no: str, expires_epoch: int) -> str:
    message = f"{VERSION}.{ticket_no}.{expires_epoch}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, sha256).hexdigest()


def sign_ticket_payload(ticket_no: str, expires_at: datetime, secret: str) -> str:
    epoch = int(expires_at.timestamp())
    return f"{VERSION}.{ticket_no}.{epoch}.{_sign(secret, ticket_no, epoch)}"


def verify_ticket_payload(payload: str, secret: str) -> TicketClaims:
    """Verify the signature and return the claims; raise on any mismatch."""
    if not isinstance(payload, str) or payload.count(".") != 3:
        raise BadSignatureError("malformed payload")
    version, ticket_no, raw_epoch, signature = payload.split(".")
    if version != VERSION or not ticket_no or not raw_epoch:
        raise BadSignatureError("unsupported payload")
    try:
        epoch = int(raw_epoch)
    except ValueError as exc:
        raise BadSignatureError("malformed expiry") from exc
    expected = _sign(secret, ticket_no, epoch)
    if not hmac.compare_digest(expected, signature):
        raise BadSignatureError("signature mismatch")
    return TicketClaims(
        ticket_no=ticket_no,
        expires_at=datetime.fromtimestamp(epoch, tz=timezone.utc),
    )
