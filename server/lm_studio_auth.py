"""Shared optional authentication for the local LM Studio HTTP API."""
from __future__ import annotations

import os


def lm_studio_headers(token: str | None = None) -> dict[str, str]:
    """Build a Bearer header from configuration without exposing the token."""
    value = token if token is not None else os.environ.get('LM_STUDIO_API_TOKEN', '')
    value = value.strip()
    return {'Authorization': f'Bearer {value}'} if value else {}
