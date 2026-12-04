# -*- coding: utf-8 -*-
"""Runtime configuration loaded exclusively from environment variables.

Secrets and database URLs must never be committed to the repository. See
`.env.example` for the supported variable names.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:  # pragma: no cover - fail fast on bad config
        raise RuntimeError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    database_url: str
    app_env: str
    ticket_hmac_secret: str
    checkin_open_minutes: int
    checkin_close_minutes: int
    ticket_ttl_seconds: int
    rate_limit_per_second: int
    rate_limit_backend: str
    redis_url: str


def load_settings() -> Settings:
    secret = os.getenv("TICKET_HMAC_SECRET", "").strip()
    if not secret:
        raise RuntimeError(
            "TICKET_HMAC_SECRET is required; set it in the environment, never in code"
        )
    rate_limit_backend = os.getenv("RATE_LIMIT_BACKEND", "memory")
    if rate_limit_backend == "redis":
        try:
            import redis  # noqa: F401 - fail fast when the backend is selected
        except ImportError as exc:
            raise RuntimeError(
                "RATE_LIMIT_BACKEND=redis requires the 'redis' package"
            ) from exc
    return Settings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres@127.0.0.1:5432/demo2229",
        ),
        app_env=os.getenv("APP_ENV", "local"),
        ticket_hmac_secret=secret,
        checkin_open_minutes=_int_env("CHECKIN_OPEN_MINUTES", 120),
        checkin_close_minutes=_int_env("CHECKIN_CLOSE_MINUTES", 60),
        ticket_ttl_seconds=_int_env("TICKET_TTL_SECONDS", 300),
        rate_limit_per_second=_int_env("RATE_LIMIT_PER_SECOND", 5),
        rate_limit_backend=rate_limit_backend,
        redis_url=os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
    )


settings = load_settings()
