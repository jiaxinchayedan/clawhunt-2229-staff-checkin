# -*- coding: utf-8 -*-
"""Local IAM stub for the S2-IAM integration point.

Production replaces `viewer_from_request` with the real S2-IAM session lookup.
The stub maps a handful of fictional bearer tokens to viewers with roles. Roles
come from IAM only; the request body or headers can never grant a role.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException, Request, status

from app.iam.base import Viewer

ORG_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
SITE_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
SITE_B = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")

USER_STAFF = uuid.UUID("a0000000-0000-4000-8000-000000000010")
USER_STAFF2 = uuid.UUID("a0000000-0000-4000-8000-000000000012")
USER_ADMIN = uuid.UUID("a0000000-0000-4000-8000-000000000011")
USER_MEMBER = uuid.UUID("a0000000-0000-4000-8000-000000000001")
USER_STAFF_B = uuid.UUID("b0000000-0000-4000-8000-000000000010")

DEMO_TOKENS: dict[str, Viewer] = {
    "demo-staff-token": Viewer(
        user_id=USER_STAFF,
        site_id=SITE_A,
        is_authenticated=True,
        org_id=ORG_ID,
        display_name="员工小周",
        roles=("event_staff",),
    ),
    "demo-admin-token": Viewer(
        user_id=USER_ADMIN,
        site_id=SITE_A,
        is_authenticated=True,
        org_id=ORG_ID,
        display_name="站点管理员小林",
        roles=("site_admin",),
    ),
    "demo-member-token": Viewer(
        user_id=USER_MEMBER,
        site_id=SITE_A,
        is_authenticated=True,
        org_id=ORG_ID,
        display_name="会员小陈",
        roles=("member",),
    ),
    "demo-staff2-token": Viewer(
        user_id=USER_STAFF2,
        site_id=SITE_A,
        is_authenticated=True,
        org_id=ORG_ID,
        display_name="员工小吴",
        roles=("event_staff",),
    ),
    "demo-site-b-staff-token": Viewer(
        user_id=USER_STAFF_B,
        site_id=SITE_B,
        is_authenticated=True,
        org_id=ORG_ID,
        display_name="B站员工",
        roles=("event_staff",),
    ),
}


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def viewer_from_request(request: Request) -> Viewer:
    token = _bearer_token(request)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "NOT_AUTHENTICATED", "message": "需要登录"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    viewer = DEMO_TOKENS.get(token)
    if viewer is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "INVALID_TOKEN", "message": "登录状态无效"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    return viewer
