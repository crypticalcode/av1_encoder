"""The ``av1-worker`` process: claim queued jobs and run them to completion.

One job at a time (the encoder already saturates cores via its own thread pool
and Av1an). The worker claims atomically, runs ``av1-encode`` as a subprocess,
tails the per-job ``job.log`` to derive progress, honours cancel requests by
tree-killing the process, and writes the terminal status.
"""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from . import db, jobs, runner, settings
from .progress import STAGE_DONE, STAGE_FAILED, ProgressState

MEDIA_SUFFIXES = (".mkv", ".webm", ".mp4", ".ivf", ".mov")


class _Tailer:
    """Yields complete new lines appended to a (possibly not-yet-created) file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._offset = 0
        self._buf = ""

    def read_new(self) -> list[str]:
        if not self._path.exists():
            return []
        lines: list[str] = []
        with open(self._path, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(self._offset)
            chunk = fh.read()
            self._offset = fh.tell()
        self._buf += chunk
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            lines.append(line)
        return lines


def _resolve_outputs(state: ProgressState, out_dir: Path) -> list[str]:
    results: list[str] = []
    for name in state.outputs:
        candidate = out_dir / name
        if candidate.exists():
            results.append(str(candidate))
    if not results and out_dir.exists():
        for path in sorted(out_dir.glob("*")):
            if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES:
                results.append(str(path))
    return results


def _console_tail(console_log: Path, max_lines: int = 20) -> str:
    if not console_log.exists():
        return ""
    text = console_log.read_text(encoding="utf-8", errors="replace")
    return "\n".join(text.splitlines()[-max_lines:]).strip()


def reconcile_stale() -> None:
    """Mark any 'running' job whose worker process is gone as failed."""
    for row in db.running_jobs():
        if not runner.pid_alive(row["worker_pid"]):
            db.finish_job(
                row["id"],
                status=db.FAILED,
                error_detail="worker process disappeared (stale job reconciled)",
                current_stage=STAGE_FAILED,
            )


def run_job(row: sqlite3.Row) -> str:
    """Run a claimed job to a terminal state. Returns the final status."""
    job_id = int(row["id"])
    paths = jobs.paths_for(job_id)
    console_log = paths.root / "console.log"

    proc = runner.start(paths.settings_toml, console_log)
    state = ProgressState()
    tailer = _Tailer(paths.log)
    poll = settings.poll_interval()

    def pump() -> None:
        for line in tailer.read_new():
            state.update(line)

    cancelled = False
    while proc.poll() is None:
        pump()
        db.update_progress(
            job_id,
            total_scenes=state.total_scenes,
            processed_total=state.processed_total,
            done_scenes=state.done_scenes,
            current_stage=state.current_stage,
        )
        if db.is_cancel_requested(job_id):
            runner.terminate_tree(proc)
            cancelled = True
            break
        time.sleep(poll)

    proc.wait()
    pump()  # drain anything written between last poll and exit
    # Persist the final counters (a fast job may have exited before any poll).
    db.update_progress(
        job_id,
        total_scenes=state.total_scenes,
        processed_total=state.processed_total,
        done_scenes=state.done_scenes,
        current_stage=state.current_stage,
    )

    if cancelled or db.is_cancel_requested(job_id):
        db.finish_job(job_id, status=db.CANCELLED, current_stage="cancelled")
        return db.CANCELLED

    if proc.returncode == 0 and state.fatal is None:
        outputs = _resolve_outputs(state, paths.out_dir)
        db.finish_job(job_id, status=db.DONE, output_paths=outputs, current_stage=STAGE_DONE)
        return db.DONE

    detail = state.fatal or _console_tail(console_log) or f"exit code {proc.returncode}"
    db.finish_job(job_id, status=db.FAILED, error_detail=detail, current_stage=STAGE_FAILED)
    return db.FAILED


def claim_and_run_once(worker_pid: int | None = None) -> int | None:
    """Claim one queued job (if any) and run it. Returns the job id or None."""
    pid = worker_pid if worker_pid is not None else os.getpid()
    row = db.claim_next(pid)
    if row is None:
        return None
    run_job(row)
    return int(row["id"])


def main() -> None:
    db.init_db()
    reconcile_stale()
    pid = os.getpid()
    poll = settings.poll_interval()
    print(f"av1-worker started pid={pid} data={settings.data_dir()}", flush=True)
    while True:
        try:
            ran = claim_and_run_once(pid)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            print(f"av1-worker error: {type(exc).__name__}: {exc}", flush=True)
            ran = None
        if ran is None:
            time.sleep(poll)


if __name__ == "__main__":
    main()
