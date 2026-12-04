# -*- coding: utf-8 -*-
"""FastAPI dependencies: DB session, viewer, clock and rate limiter."""
from __future__ import annotations

from datetime import datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.clock import now_utc
from app.db.session import get_db
from app.iam.base import Viewer
from app.iam.stub import viewer_from_request
from app.services.ratelimit import RateLimiter, get_limiter


def db_session() -> Session:
    yield from get_db()


def current_viewer(request: Request) -> Viewer:
    return viewer_from_request(request)


def get_now() -> datetime:
    return now_utc()


def get_rate_limiter() -> RateLimiter:
    return get_limiter()


def require_staff(viewer: Viewer = Depends(current_viewer)) -> Viewer:
    if not viewer.is_authenticated:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "NOT_AUTHENTICATED", "message": "需要登录"},
        )
    if not viewer.has_any_role("event_staff", "site_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "FORBIDDEN_ROLE",
                "message": "仅活动员工或站点管理员可执行签到核验",
            },
        )
    return viewer


__all__ = [
    "db_session",
    "current_viewer",
    "get_now",
    "get_rate_limiter",
    "require_staff",
    "Viewer",
]
