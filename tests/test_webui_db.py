"""Queue/claim/CRUD behaviour of the SQLite layer."""

from webui import db, jobs


def _make(name):
    return jobs.create_job(name, {"general": {"input": f"/tmp/{name}.mkv"}})


def test_insert_and_list_orders_newest_first(webui_env):
    a = _make("a")
    b = _make("b")
    rows = db.list_jobs()
    assert [r["id"] for r in rows][:2] == [b, a]
    assert all(r["status"] == db.QUEUED for r in rows)


def test_claim_is_fifo_and_one_at_a_time(webui_env):
    first = _make("first")
    _make("second")
    claimed = db.claim_next(worker_pid=1234)
    assert claimed["id"] == first
    assert claimed["status"] == db.RUNNING
    assert claimed["worker_pid"] == 1234


def test_claim_returns_none_when_empty(webui_env):
    assert db.claim_next(worker_pid=1) is None


def test_double_claim_does_not_hand_out_same_job(webui_env):
    _make("only")
    a = db.claim_next(worker_pid=1)
    b = db.claim_next(worker_pid=2)
    assert a is not None and b is None


def test_finish_sets_terminal_fields(webui_env):
    jid = _make("done")
    db.claim_next(worker_pid=1)
    db.finish_job(jid, status=db.DONE, output_paths=["/tmp/out.mkv"], current_stage="done")
    row = db.get_job(jid)
    assert row["status"] == db.DONE
    assert row["finished_at"] is not None
    assert row["worker_pid"] is None
    import json

    assert json.loads(row["output_paths"]) == ["/tmp/out.mkv"]


def test_cancel_queued_job_immediately(webui_env):
    jid = _make("q")
    assert db.request_cancel(jid) == db.CANCELLED
    assert db.get_job(jid)["status"] == db.CANCELLED


def test_cancel_running_job_flags_for_worker(webui_env):
    jid = _make("r")
    db.claim_next(worker_pid=1)
    assert db.request_cancel(jid) == db.RUNNING
    assert db.is_cancel_requested(jid) is True


def test_progress_update_only_applies_while_running(webui_env):
    jid = _make("p")
    db.claim_next(worker_pid=1)
    db.update_progress(jid, total_scenes=10, processed_total=2, done_scenes=1, current_stage="encoding")
    row = db.get_job(jid)
    assert (row["total_scenes"], row["processed_total"], row["done_scenes"]) == (10, 2, 1)
