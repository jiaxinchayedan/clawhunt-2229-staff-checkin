# -*- coding: utf-8 -*-
"""Create one fictional event, one confirmed signup and print a signed QR payload.

Usage: python scripts/seed_demo.py
Requires DATABASE_URL and TICKET_HMAC_SECRET, and a migrated database.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.iam.stub import ORG_ID, SITE_A, USER_ADMIN  # noqa: E402
from app.models.event import Event, EventSignup  # noqa: E402
from app.services.ticket import sign_ticket_payload  # noqa: E402


def main() -> int:
    now = datetime.now(timezone.utc)
    event_id = uuid.uuid4()
    ticket_no = f"TI-{now:%Y%m%d}-{uuid.uuid4().hex[:4]}"
    expires_at = now + timedelta(seconds=settings.ticket_ttl_seconds)

    with Session(engine) as session:
        session.add(
            Event(
                id=event_id,
                org_id=ORG_ID,
                site_id=SITE_A,
                created_by=USER_ADMIN,
                title="演示活动 · 虚构资源对接会",
                start_at=now - timedelta(minutes=30),
                end_at=now + timedelta(hours=2),
                status="published",
            )
        )
        session.add(
            EventSignup(
                org_id=ORG_ID,
                site_id=SITE_A,
                created_by=USER_ADMIN,
                event_id=event_id,
                user_id=uuid.uuid4(),
                status="confirmed",
                attendee_name="演示会员甲",
                company_name="虚构示例企业",
                ticket_no=ticket_no,
                qr_expires_at=expires_at,
            )
        )
        session.commit()

    payload = sign_ticket_payload(ticket_no, expires_at, settings.ticket_hmac_secret)
    print(f"event_id={event_id}")
    print(f"qr_payload={payload}")
    print(f"expires_at={expires_at.isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
