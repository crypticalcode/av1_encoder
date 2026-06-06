"""Shared Jinja2 environment and small view helpers.

Kept separate from ``server.py`` so routers can import ``templates`` without a
circular import through the app factory.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

from .media_preview import human_size

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


def _percent(fraction: float | None) -> str:
    if fraction is None:
        return ""
    return f"{round(fraction * 100)}%"


templates.env.filters["human_size"] = human_size
templates.env.filters["percent"] = _percent
