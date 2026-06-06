"""Onboarding surfaces: setup/help pages, welcome state, wizard, file picker."""

import json

from webui import db, jobs


def test_setup_page_renders(client):
    body = client.get("/setup").text
    assert "Setup check" in body
    assert "defaults.toml" in body


def test_help_page_renders(client):
    assert "Getting started" in client.get("/help").text


def test_dashboard_shows_welcome_when_empty(client):
    body = client.get("/").text
    assert "Welcome to the AV1 Encoder" in body
    assert "Read the guide" in body


def test_dashboard_shows_queue_when_jobs_exist(client):
    jobs.create_job("x", {"general": {"input": "/tmp/x.mkv"}})
    body = client.get("/").text
    assert "Queue" in body
    assert "Welcome" not in body


def test_wizard_form_has_browse_and_quality(client):
    body = client.get("/start").text
    assert "Create your first encode" in body
    assert "Browse" in body
    assert "Balanced" in body


def test_wizard_creates_job_with_quality_and_test_run(client):
    resp = client.post(
        "/start",
        data={"__name": "vac", "input": "/tmp/holiday.mkv", "quality": "archive", "test_run": "on"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    job_id = int(resp.headers["location"].rsplit("/", 1)[1])

    config = json.loads(db.get_job(job_id)["config_json"])
    assert config["video"]["params"]["crf"] == 20  # archive preset
    assert config["general"]["output_mode"] == "archive"
    assert config["general"]["test_range"] == "0:2"
    assert config["general"]["input"] == "/tmp/holiday.mkv"


def test_wizard_without_test_run_omits_range(client):
    resp = client.post(
        "/start",
        data={"input": "/tmp/a.mkv", "quality": "balanced"},
        follow_redirects=False,
    )
    job_id = int(resp.headers["location"].rsplit("/", 1)[1])
    config = json.loads(db.get_job(job_id)["config_json"])
    assert "test_range" not in config["general"]
    assert config["video"]["params"]["crf"] == 28  # balanced preset


def test_wizard_requires_input(client):
    body = client.post("/start", data={"quality": "balanced"}, follow_redirects=False).text
    assert "choose a video" in body.lower()


def test_file_browser_lists_videos_and_clamps_to_root(client, tmp_path, monkeypatch):
    root = tmp_path / "videos"
    (root / "sub").mkdir(parents=True)
    (root / "movie.mkv").write_bytes(b"x")
    (root / "notes.txt").write_text("ignore me")
    monkeypatch.setenv("AV1WEB_BROWSE_ROOT", str(root))

    data = client.get("/api/browse").json()
    names = {e["name"] for e in data["entries"]}
    assert "movie.mkv" in names  # video shown
    assert "notes.txt" not in names  # non-video hidden
    assert "sub" in names  # folder shown
    assert data["parent"] is None  # at root, can't go up

    # Trying to escape the root clamps back to it.
    escaped = client.get("/api/browse", params={"path": "/etc"}).json()
    assert escaped["current"] == str(root.resolve())


def test_presenter_explainer_is_plain_language(webui_env):
    job_id = jobs.create_job("e", {"general": {"input": "/tmp/e.mkv"}})
    from webui import presenters

    view = presenters.job_view(db.get_job(job_id))
    assert "queue" in view["explainer"].lower()
