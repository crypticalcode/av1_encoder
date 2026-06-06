"""SQLite access layer: the single SQL chokepoint for the queue + job state.

WAL mode + a short ``busy_timeout`` let the web process and the worker share the
file safely. The worker must *not* hold a connection open across a multi-hour
encode: claim in one short transaction, then reopen short connections for
progress/terminal updates.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import settings

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT,
  status TEXT NOT NULL DEFAULT 'queued',
  settings_path TEXT NOT NULL,
  config_json TEXT NOT NULL,
  log_path TEXT NOT NULL,
  input_path TEXT,
  output_dir TEXT,
  output_paths TEXT,
  total_scenes INTEGER,
  processed_total INTEGER,
  done_scenes INTEGER DEFAULT 0,
  current_stage TEXT,
  current_video TEXT,
  worker_pid INTEGER,
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  error_detail TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at);
"""

# Status constants.
QUEUED = "queued"
RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"
TERMINAL = {DONE, FAILED, CANCELLED}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    path = settings.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(_SCHEMA)
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def insert_job(
    *,
    name: str | None,
    settings_path: Path,
    config_json: dict[str, Any],
    log_path: Path,
    input_path: str | None,
    output_dir: str | None,
) -> int:
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO jobs (name, status, settings_path, config_json, log_path,
                              input_path, output_dir, current_stage, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                QUEUED,
                str(settings_path),
                json.dumps(config_json),
                str(log_path),
                input_path,
                output_dir,
                QUEUED,
                now_iso(),
            ),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def update_job_files(
    job_id: int,
    *,
    settings_path: Path,
    log_path: Path,
    config_json: dict[str, Any],
    input_path: str | None,
    output_dir: str | None,
) -> None:
    """Set the on-disk paths once the job dir (named by id) has been built."""
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs SET settings_path=?, log_path=?, config_json=?, input_path=?, output_dir=?
            WHERE id=?
            """,
            (str(settings_path), str(log_path), json.dumps(config_json), input_path, output_dir, job_id),
        )


def claim_next(worker_pid: int) -> sqlite3.Row | None:
    """Atomically claim the oldest queued job for this worker.

    Correct for N workers: the UPDATE only succeeds for one of them
    (``rowcount == 1``). Returns the claimed row, or ``None`` if the queue is
    empty.
    """
    with connect() as conn:
        cur = conn.execute(
            """
            UPDATE jobs SET status=?, worker_pid=?, started_at=?, current_stage=?
            WHERE id=(SELECT id FROM jobs WHERE status=? ORDER BY created_at, id LIMIT 1)
              AND status=?
            """,
            (RUNNING, worker_pid, now_iso(), "starting", QUEUED, QUEUED),
        )
        if cur.rowcount != 1:
            return None
        row = conn.execute(
            "SELECT * FROM jobs WHERE worker_pid=? AND status=? ORDER BY started_at DESC, id DESC LIMIT 1",
            (worker_pid, RUNNING),
        ).fetchone()
        return row


def update_progress(
    job_id: int,
    *,
    total_scenes: int | None,
    processed_total: int | None,
    done_scenes: int,
    current_stage: str | None,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs SET total_scenes=?, processed_total=?, done_scenes=?, current_stage=?
            WHERE id=? AND status=?
            """,
            (total_scenes, processed_total, done_scenes, current_stage, job_id, RUNNING),
        )


def finish_job(
    job_id: int,
    *,
    status: str,
    output_paths: Iterable[str] | None = None,
    error_detail: str | None = None,
    current_stage: str | None = None,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs SET status=?, output_paths=?, error_detail=?, current_stage=?,
                            finished_at=?, worker_pid=NULL
            WHERE id=?
            """,
            (
                status,
                json.dumps(list(output_paths)) if output_paths is not None else None,
                error_detail,
                current_stage,
                now_iso(),
                job_id,
            ),
        )


def get_job(job_id: int) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()


def list_jobs(limit: int = 100) -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()


def running_jobs() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute("SELECT * FROM jobs WHERE status=?", (RUNNING,)).fetchall()


def request_cancel(job_id: int) -> str | None:
    """Mark a queued job cancelled immediately; flag a running one for the worker.

    Returns the resulting status, or ``None`` if the job is already terminal /
    missing. A queued job is cancelled in-band here; a running job is left for
    the worker to reap (it polls and kills the process tree).
    """
    with connect() as conn:
        row = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or row["status"] in TERMINAL:
            return None
        if row["status"] == QUEUED:
            conn.execute(
                "UPDATE jobs SET status=?, finished_at=?, current_stage=? WHERE id=? AND status=?",
                (CANCELLED, now_iso(), "cancelled", job_id, QUEUED),
            )
            return CANCELLED
        # Running: set a dedicated flag the worker observes (kept separate from
        # current_stage, which the progress updater overwrites every poll).
        conn.execute(
            "UPDATE jobs SET cancel_requested=1 WHERE id=? AND status=?",
            (job_id, RUNNING),
        )
        return RUNNING


def is_cancel_requested(job_id: int) -> bool:
    with connect() as conn:
        row = conn.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
        return bool(row and row["cancel_requested"])
