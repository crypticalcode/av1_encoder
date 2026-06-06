"""End-to-end worker tests driving the fake ``av1-encode`` stub.

Exercises the claim -> subprocess -> log-parse -> DB -> SSE path deterministically
without a real encoding toolchain. A real-toolchain encode is a manual check.
"""

import json
import threading
import time
from pathlib import Path

from webui import db, worker
from webui import jobs as jobs_mod


def _wait_status(job_id, status, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        row = db.get_job(job_id)
        if row and row["status"] == status:
            return row
        time.sleep(0.05)
    return db.get_job(job_id)


def test_worker_runs_stub_to_done(webui_env, sample_config):
    job_id = jobs_mod.create_job("e2e", sample_config)
    assert worker.claim_and_run_once() == job_id

    row = db.get_job(job_id)
    assert row["status"] == db.DONE
    assert row["total_scenes"] == 10
    assert row["processed_total"] == 2
    assert row["done_scenes"] == 2

    outputs = json.loads(row["output_paths"])
    assert outputs and all(Path(p).exists() for p in outputs)


def test_worker_marks_failed_on_fatal(webui_env, sample_config, monkeypatch):
    monkeypatch.setenv("AV1WEB_STUB_MODE", "fail")
    job_id = jobs_mod.create_job("fail", sample_config)
    worker.claim_and_run_once()

    row = db.get_job(job_id)
    assert row["status"] == db.FAILED
    assert "stub_failure" in (row["error_detail"] or "")


def test_worker_cancel_tree_kills_and_marks_cancelled(webui_env, monkeypatch):
    monkeypatch.setenv("AV1WEB_STUB_MODE", "hang")
    monkeypatch.setenv("AV1WEB_STUB_HANG", "30")
    config = {"general": {"input": "/tmp/c.mkv", "test_range": "0:2"}}
    job_id = jobs_mod.create_job("hang", config)

    thread = threading.Thread(target=worker.claim_and_run_once)
    thread.start()
    try:
        row = _wait_status(job_id, db.RUNNING, timeout=10)
        assert row["status"] == db.RUNNING

        db.request_cancel(job_id)
        # If the tree-kill failed, the 30s sleep would outlast this join.
        thread.join(timeout=15)
        assert not thread.is_alive(), "worker did not return; process tree not killed"
        assert db.get_job(job_id)["status"] == db.CANCELLED
    finally:
        thread.join(timeout=5)


def test_sse_progress_and_log_replay_on_terminal_job(webui_env, sample_config):
    from fastapi.testclient import TestClient

    from webui.server import create_app

    client = TestClient(create_app())

    job_id = jobs_mod.create_job("sse", sample_config)
    worker.claim_and_run_once()
    assert db.get_job(job_id)["status"] == db.DONE

    # Both streams terminate for a finished job, so a plain GET buffers fully.
    progress = client.get(f"/jobs/{job_id}/stream/progress").text
    assert "event: progress" in progress
    assert "event: done" in progress
    assert "progress-bar" in progress

    log = client.get(f"/jobs/{job_id}/stream/log").text
    assert "scene=0" in log
    assert "event: end" in log
