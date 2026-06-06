"""Write artifacts to a local per-session folder under outputs/."""
from __future__ import annotations
import os
import datetime
from .config import CONFIG


def new_session_id(prefix: str) -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{ts}_{prefix}"


def session_dir(session_id: str) -> str:
    d = os.path.join(CONFIG.outputs_dir, session_id)
    os.makedirs(d, exist_ok=True)
    return d


def path_for(session_id: str, filename: str) -> str:
    return os.path.join(session_dir(session_id), filename)
