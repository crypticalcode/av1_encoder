"""Runtime configuration for the web UI, sourced from environment variables.

All paths are resolved lazily so tests can point ``AV1WEB_DATA`` at a tmp dir
via ``monkeypatch.setenv`` before the first call.
"""

from __future__ import annotations

import os
from pathlib import Path

# Repo root = .../src/webui/settings.py -> parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Base directory for the SQLite DB and per-job folders."""
    return Path(os.environ.get("AV1WEB_DATA", "webui_data")).resolve()


def db_path() -> Path:
    return data_dir() / "av1web.sqlite"


def jobs_dir() -> Path:
    return data_dir() / "jobs"


def seed_toml() -> Path:
    """The TOML the config form seeds its fields/types from.

    Defaults to the committed ``settings.example.toml`` (``defaults.toml`` is
    not shipped in the repo). Override with ``AV1WEB_SEED_TOML``.
    """
    env = os.environ.get("AV1WEB_SEED_TOML")
    if env:
        return Path(env)
    return _REPO_ROOT / "settings.example.toml"


def encode_cmd() -> str:
    """The encoder entry point the worker invokes.

    Override with ``AV1WEB_ENCODE_CMD`` (e.g. the fake stub used in tests).
    The value is split on whitespace to allow ``python path/to/stub.py``.
    """
    return os.environ.get("AV1WEB_ENCODE_CMD", "av1-encode")


def host() -> str:
    return os.environ.get("AV1WEB_HOST", "127.0.0.1")


def port() -> int:
    return int(os.environ.get("AV1WEB_PORT", "8000"))


def poll_interval() -> float:
    """Worker claim-loop / progress poll cadence in seconds."""
    return float(os.environ.get("AV1WEB_POLL_INTERVAL", "1.0"))
