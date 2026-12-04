# -*- coding: utf-8 -*-
"""Shared fixtures.

Tests run against a real PostgreSQL 16 database (TEST_DATABASE_URL, default
`demo2229_test`). The schema is created by running the Alembic migration, so
the tests also prove that the migration matches the models. Each test starts
from empty tables.
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# Configuration must be in place before any `app` import.
os.environ.setdefault("TICKET_HMAC_SECRET", "test-only-secret-do-not-use-in-prod")
os.environ.setdefault(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres@127.0.0.1:5432/demo2229_test",
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("APP_ENV", "test")

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.clock import now_utc  # noqa: E402
from app.iam.stub import ORG_ID, SITE_A, SITE_B, USER_ADMIN, USER_STAFF  # noqa: E402
from app.main import app  # noqa: E402
from app.models.event import Event, EventCheckin, EventSignup  # noqa: E402
from app.api.deps import get_now, get_rate_limiter  # noqa: E402
from app.services.ratelimit import InMemoryTokenBucket  # noqa: E402
from app.services.ticket import sign_ticket_payload  # noqa: E402

TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]
ADMIN_URL = os.getenv("TEST_ADMIN_URL", "postgresql://postgres@127.0.0.1:5432/postgres")

# Frozen "now" used by every test: 2026-05-20 17:55 China time.
NOW = datetime(2026, 5, 20, 9, 55, 0, tzinfo=timezone.utc)
STAFF_HEADERS = {"Authorization": "Bearer demo-staff-token"}
MEMBER_HEADERS = {"Authorization": "Bearer demo-member-token"}
PATH = "/api/mini/staff/checkins"


def _ensure_database() -> None:
    target = make_url(TEST_DATABASE_URL)
    if "test" not in (target.database or "").lower():
        raise RuntimeError(f"refusing to use non-test database {target.database!r}")
    admin = make_url(ADMIN_URL)
    with psycopg.connect(
        host=admin.host,
        port=admin.port or 5432,
        user=admin.username,
        password=admin.password,
        dbname=admin.database,
        autocommit=True,
    ) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target.database,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{target.database}"')


@pytest.fixture(scope="session")
def engine():
    _ensure_database()
    cfg = Config(str(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini")))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(cfg, "head")
    eng = create_engine(TEST_DATABASE_URL, pool_pre_ping=True, future=True)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def clean_tables(engine):
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE audit_logs, outbox_events, event_checkins, "
                "event_signups, events RESTART IDENTITY CASCADE"
            )
        )
    yield


@pytest.fixture(autouse=True)
def frozen_dependencies():
    limiter = InMemoryTokenBucket(5, per_seconds=1.0)
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@dataclass
class Seed:
    event_id: uuid.UUID
    signup_id: uuid.UUID
    ticket_no: str
    user_id: uuid.UUID
    attendee_name: str
    company_name: str


def create_event(
    engine,
    *,
    title: str = "春季资源对接会",
    site_id: uuid.UUID = SITE_A,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    status: str = "published",
) -> uuid.UUID:
    with Session(engine) as session:
        event = Event(
            org_id=ORG_ID,
            site_id=site_id,
            created_by=USER_ADMIN,
            title=title,
            start_at=start_at or (NOW - timedelta(hours=1)),
            end_at=end_at or (NOW + timedelta(hours=2)),
            status=status,
        )
        session.add(event)
        session.commit()
        return event.id


def create_signup(
    engine,
    event_id: uuid.UUID,
    *,
    status: str = "confirmed",
    ticket_no: str = "TI-20260520-9f2c",
    expires_at: datetime | None = None,
    name: str = "会员甲",
    company: str = "虚构科技有限公司",
    user_id: uuid.UUID | None = None,
) -> uuid.UUID:
    with Session(engine) as session:
        signup = EventSignup(
            org_id=ORG_ID,
            site_id=SITE_A,
            created_by=USER_ADMIN,
            event_id=event_id,
            user_id=user_id or uuid.uuid4(),
            status=status,
            attendee_name=name,
            company_name=company,
            ticket_no=ticket_no,
            qr_expires_at=expires_at or (NOW + timedelta(seconds=300)),
        )
        session.add(signup)
        session.commit()
        return signup.id


@pytest.fixture
def seed(engine) -> Seed:
    event_id = create_event(engine)
    signup_id = create_signup(engine, event_id)
    return Seed(
        event_id=event_id,
        signup_id=signup_id,
        ticket_no="TI-20260520-9f2c",
        user_id=uuid.uuid4(),
        attendee_name="会员甲",
        company_name="虚构科技有限公司",
    )


def ticket_for(ticket_no: str, expires_at: datetime | None = None) -> str:
    return sign_ticket_payload(
        ticket_no,
        expires_at or (NOW + timedelta(seconds=300)),
        os.environ["TICKET_HMAC_SECRET"],
    )


def body(event_id: uuid.UUID, payload: str) -> dict:
    return {
        "event_id": str(event_id),
        "qr_payload": payload,
        "client_scan_at": NOW.isoformat(),
    }
