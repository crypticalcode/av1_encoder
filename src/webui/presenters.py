"""Convert DB rows into plain dicts the templates render. Keeps logic out of Jinja."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import db

# Plain-language explanation of the current stage, for non-technical users.
_EXPLAINERS = {
    "queued": "Waiting in the queue to start.",
    "starting": "Getting things ready…",
    "detecting scenes": "Finding the scene cuts in your video…",
    "encoding": (
        "Encoding scenes. The bar advances once per scene — a single scene can take a "
        "while, so it may look paused. That's normal."
    ),
    "merging": "Joining the encoded scenes into the final file…",
    "done": "Finished! Your file is ready.",
    "failed": "Something went wrong. See the details below.",
    "cancelled": "This encode was cancelled.",
    "cancelling": "Cancelling…",
}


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
    explainer = _EXPLAINERS.get(row["current_stage"] or "", "")

    return {
        "explainer": explainer,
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
