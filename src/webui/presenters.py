"""Convert DB rows into plain dicts the templates render. Keeps logic out of Jinja."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import db


def job_view(row: sqlite3.Row) -> dict[str, Any]:
    status = row["status"]
    processed = row["processed_total"]
    done = row["done_scenes"] or 0
    pct: int | None = None
    if processed:
        pct = min(100, round(100 * done / processed))
    elif status == db.DONE:
        pct = 100

    if status == db.RUNNING:
        label = row["current_stage"] or "running"
        if processed:
            label = f"{label} · {done}/{processed} scenes"
    elif status == db.QUEUED:
        label = "queued"
    else:
        label = status

    outputs = json.loads(row["output_paths"]) if row["output_paths"] else []

    return {
        "id": row["id"],
        "name": row["name"] or f"job {row['id']}",
        "status": status,
        "stage": row["current_stage"],
        "done": done,
        "total": processed,
        "total_scenes": row["total_scenes"],
        "pct": pct,
        "label": label,
        "created_at": (row["created_at"] or "")[:19].replace("T", " "),
        "started_at": (row["started_at"] or "")[:19].replace("T", " "),
        "finished_at": (row["finished_at"] or "")[:19].replace("T", " "),
        "input": row["input_path"],
        "output_dir": row["output_dir"],
        "outputs": outputs,
        "error_detail": row["error_detail"],
        "is_active": status in (db.QUEUED, db.RUNNING),
    }
