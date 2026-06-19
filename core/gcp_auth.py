"""Mint a short-lived OAuth access token from the service-account JSON, for Google
APIs that accept OAuth (e.g. Places API New) — so no separate API key is needed."""
from __future__ import annotations
import os
from .config import CONFIG


def access_token() -> str | None:
    path = CONFIG.ee_credentials
    if not (path and os.path.exists(path)):
        return None
    from google.oauth2.service_account import Credentials
    from google.auth.transport.requests import Request as GoogleRequest
    creds = Credentials.from_service_account_file(
        path, scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    creds.refresh(GoogleRequest())
    return creds.token
