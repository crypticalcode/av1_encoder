"""Shared fixtures for the web-UI tests.

Each test gets an isolated ``AV1WEB_DATA`` dir, the committed
``settings.example.toml`` as the form seed, and the fake encoder stub as the
``av1-encode`` command — so nothing depends on a real encoding toolchain or on
the (unshipped) ``defaults.toml``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
STUB = REPO_ROOT / "tests" / "fixtures" / "fake_av1_encode.py"
SEED = REPO_ROOT / "settings.example.toml"


@pytest.fixture
def webui_env(tmp_path, monkeypatch):
    monkeypatch.setenv("AV1WEB_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("AV1WEB_SEED_TOML", str(SEED))
    monkeypatch.setenv("AV1WEB_ENCODE_CMD", f"{sys.executable} {STUB}")
    monkeypatch.setenv("AV1WEB_POLL_INTERVAL", "0.1")
    from webui import db

    db.init_db()
    return tmp_path


@pytest.fixture
def client(webui_env):
    from fastapi.testclient import TestClient

    from webui.server import create_app

    return TestClient(create_app())


@pytest.fixture
def sample_config():
    return {
        "general": {"input": "/tmp/clip.mkv", "test_range": "0:2", "strict_errors": True},
        "video": {"params": {"preset": 2, "crf": 32}},
        "audio": {"languages": ["eng"]},
    }
