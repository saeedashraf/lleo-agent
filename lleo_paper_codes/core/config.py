"""Central config: credentials, API keys, and analysis defaults (from env)."""
from __future__ import annotations
import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _default_credentials() -> str:
    """Locate the service-account JSON when GOOGLE_APPLICATION_CREDENTIALS is
    unset: first `service-account.json` in the repo root, then beside the repo.
    Returns "" if nothing is found (Earth Engine then tries ambient creds)."""
    for folder in (_REPO_ROOT, os.path.dirname(_REPO_ROOT)):
        candidate = os.path.join(folder, "service-account.json")
        if os.path.exists(candidate):
            return candidate
    return ""


def _project_from_credentials(path: str) -> str:
    """Read `project_id` from the service-account JSON so GOOGLE_CLOUD_PROJECT
    does not have to be set separately."""
    if not (path and os.path.exists(path)):
        return ""
    try:
        import json
        with open(path, "r", encoding="utf-8") as fh:
            return str(json.load(fh).get("project_id", ""))
    except Exception:
        return ""


_EE_CREDENTIALS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or _default_credentials()


@dataclass
class Config:
    # Service-account JSON (Earth Engine + Places OAuth). Set
    # GOOGLE_APPLICATION_CREDENTIALS, or drop `service-account.json` in / beside the repo.
    ee_credentials: str = _EE_CREDENTIALS
    # GCP project: env var, else the project_id inside the JSON.
    gcp_project: str = os.getenv("GOOGLE_CLOUD_PROJECT") or _project_from_credentials(_EE_CREDENTIALS)
    # Plain string API keys (NOT covered by the service-account JSON)
    maps_api_key: str = os.getenv("GOOGLE_MAPS_API_KEY", "")
    places_api_key: str = os.getenv("GOOGLE_PLACES_API_KEY", os.getenv("GOOGLE_MAPS_API_KEY", ""))
    openweather_api_key: str = os.getenv("OPENWEATHER_API_KEY", "")
    # Analysis defaults (mirror the original LLEO backend)
    default_buffer_m: int = int(os.getenv("DEFAULT_BUFFER_M", "2000"))
    cloud_cover_threshold: int = int(os.getenv("CLOUD_COVER_THRESHOLD", "20"))
    outputs_dir: str = os.getenv(
        "OUTPUTS_DIR",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "outputs"),
    )


CONFIG = Config()
