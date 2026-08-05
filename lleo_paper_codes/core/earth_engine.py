"""Earth Engine init via the shared service-account JSON. Initialized once."""
from __future__ import annotations
import os
from .config import CONFIG

_INITED = False


def ensure_ee():
    """Initialize Earth Engine exactly once. Raises if it cannot authenticate."""
    global _INITED
    if _INITED:
        return
    import ee
    from google.oauth2.service_account import Credentials
    from google.auth.transport.requests import Request as GoogleRequest

    path = CONFIG.ee_credentials
    if path and os.path.exists(path):
        creds = Credentials.from_service_account_file(
            path, scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        if creds.expired:
            creds.refresh(GoogleRequest())
        ee.Initialize(creds, project=CONFIG.gcp_project)
    else:
        ee.Initialize(project=CONFIG.gcp_project)  # ambient creds fallback
    _INITED = True
