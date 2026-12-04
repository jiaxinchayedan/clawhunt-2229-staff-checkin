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
# 2100-01-01T00:00:00Z. Anything beyond this is a malformed ticket, not a
# valid far-future pass; it also keeps datetime.fromtimestamp in range.
MAX_EPOCH = 4102444800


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
    # A signed but absurd expiry must be a bad ticket, never a 500.
    if epoch < 0 or epoch > MAX_EPOCH:
        raise BadSignatureError("expiry out of range")
    expected = _sign(secret, ticket_no, epoch)
    try:
        matched = hmac.compare_digest(
            expected.encode("ascii"), signature.encode("utf-8")
        )
    except UnicodeEncodeError as exc:  # non-ASCII signature segment
        raise BadSignatureError("malformed signature") from exc
    if not matched:
        raise BadSignatureError("signature mismatch")
    try:
        expires_at = datetime.fromtimestamp(epoch, tz=timezone.utc)
    except (OSError, OverflowError, ValueError) as exc:
        raise BadSignatureError("malformed expiry") from exc
    return TicketClaims(ticket_no=ticket_no, expires_at=expires_at)
