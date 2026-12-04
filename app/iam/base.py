# -*- coding: utf-8 -*-
"""Viewer identity contract shared by the real IAM module and the local stub."""
from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Viewer:
    user_id: uuid.UUID | None
    site_id: uuid.UUID
    is_authenticated: bool
    org_id: uuid.UUID | None = None
    display_name: str = ""
    roles: tuple[str, ...] = ()

    def has_any_role(self, *roles: str) -> bool:
        return bool(set(self.roles) & set(roles))
