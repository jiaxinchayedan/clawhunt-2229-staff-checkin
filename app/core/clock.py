# -*- coding: utf-8 -*-
"""Clock helpers. `now_utc` is the only place that reads the wall clock.

Tests inject a frozen clock through the FastAPI dependency in
`app.api.deps.get_now`, so every time-dependent rule is deterministic.
"""
from __future__ import annotations

from datetime import datetime, timezone


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
