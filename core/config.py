"""Central config: credentials, API keys, and analysis defaults (from env)."""
from __future__ import annotations
import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


@dataclass
class Config:
    gcp_project: str = os.getenv("GOOGLE_CLOUD_PROJECT", "gen-lang-client-0709485529")
    # Service-account JSON. Defaults to one level up, beside the repo, as agreed.
    ee_credentials: str = os.getenv(
        "GOOGLE_APPLICATION_CREDENTIALS",
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                     "gen-lang-client-0709485529-7db838c888b4.json"),
    )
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
