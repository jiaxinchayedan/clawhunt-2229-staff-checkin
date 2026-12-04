# -*- coding: utf-8 -*-
"""FastAPI entry point for the staff QR check-in service."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import app.models.event  # noqa: F401 - register tables on Base.metadata
from app.api.mini import staff_checkins

app = FastAPI(title="会员空间 · 员工扫码签到核验接口", version="1.0.0")
app.include_router(staff_checkins.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return 422 without echoing the raw input.

    The default handler copies the invalid value into the response. A JSON
    string with a lone surrogate (U+D800) cannot be encoded to UTF-8, which
    would turn a validation error into a 500. Only loc/msg/type are returned.
    """
    detail = [
        {
            "loc": list(error.get("loc", [])),
            "msg": error.get("msg", "invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}
