# -*- coding: utf-8 -*-
"""POST /api/mini/staff/checkins — staff QR check-in verification."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import db_session, get_now, get_rate_limiter, require_staff
from app.iam.base import Viewer
from app.schemas.checkin import CheckinRequest, CheckinResponse
from app.services.checkin import perform_checkin
from app.services.ratelimit import RateLimiter

router = APIRouter()


@router.post("/api/mini/staff/checkins")
def staff_checkin(
    payload: CheckinRequest,
    db: Session = Depends(db_session),
    viewer: Viewer = Depends(require_staff),
    now=Depends(get_now),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> JSONResponse:
    outcome = perform_checkin(db, viewer, payload, now, limiter)
    body = CheckinResponse(**outcome.body)
    return JSONResponse(
        status_code=outcome.status_code,
        content=body.model_dump(mode="json", exclude_none=True),
    )
