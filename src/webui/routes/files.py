"""File-picker backend for the wizard: browse folders/videos under a root.

Novices can't type filesystem paths, so the wizard browses for them. Navigation
is clamped to ``AV1WEB_BROWSE_ROOT`` (default: the user's home directory).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends

from ..auth import get_current_user

router = APIRouter()

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".webm", ".mov", ".avi", ".m2ts", ".ts", ".m4v", ".y4m"}


def _root() -> Path:
    return Path(os.environ.get("AV1WEB_BROWSE_ROOT", str(Path.home()))).resolve()


def _clamp(path: str | None, root: Path) -> Path:
    if not path:
        return root
    current = Path(path).resolve()
    if current == root or root in current.parents:
        return current
    return root


@router.get("/api/browse")
def browse(path: str | None = None, _user=Depends(get_current_user)):
    root = _root()
    current = _clamp(path, root)

    entries = []
    try:
        children = sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except (PermissionError, FileNotFoundError):
        children = []
    for child in children:
        if child.name.startswith("."):
            continue
        if child.is_dir():
            entries.append({"name": child.name, "path": str(child), "is_dir": True})
        elif child.suffix.lower() in VIDEO_EXTENSIONS:
            entries.append({"name": child.name, "path": str(child), "is_dir": False})

    parent = str(current.parent) if current != root else None
    return {"current": str(current), "parent": parent, "root": str(root), "entries": entries}
