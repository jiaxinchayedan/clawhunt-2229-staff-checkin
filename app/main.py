# -*- coding: utf-8 -*-
"""FastAPI entry point for the staff QR check-in service."""
from __future__ import annotations

from fastapi import FastAPI

from app.api.mini import staff_checkins
import app.models.event  # noqa: F401 - register tables on Base.metadata

app = FastAPI(title="会员空间 · 员工扫码签到核验接口", version="1.0.0")
app.include_router(staff_checkins.router)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}
