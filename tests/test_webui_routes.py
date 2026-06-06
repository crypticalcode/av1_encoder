"""Route-level tests via FastAPI TestClient (no worker)."""

from webui import config_form, db


def _full_form():
    fields = config_form.build_fields()
    form = {f.path: f.render_value() for f in fields if f.type != "bool"}
    for f in fields:
        if f.type == "bool" and f.checked:
            form[f.path] = "true"
    return form


def test_healthz(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_dashboard_empty(client):
    # Empty dashboard shows the welcome card, not a bare table.
    assert "Welcome to the AV1 Encoder" in client.get("/").text


def test_new_form_renders_fields(client):
    body = client.get("/jobs/new").text
    assert "video.params.preset" in body
    assert "video.params.crf" in body  # injected rate-control field
    assert "Advanced settings" in body


def test_post_creates_queued_job_and_redirects(client):
    form = _full_form()
    form.update({"__name": "ds9", "general.input": "/tmp/clip.mkv", "general.test_range": "0:2"})
    r = client.post("/jobs", data=form, follow_redirects=False)
    assert r.status_code == 303
    job_id = int(r.headers["location"].rsplit("/", 1)[1])
    row = db.get_job(job_id)
    assert row["status"] == db.QUEUED
    assert row["name"] == "ds9"
    # job dir + settings.toml were written
    from webui import jobs as jobs_mod

    assert jobs_mod.paths_for(job_id).settings_toml.exists()


def test_post_invalid_number_re_renders_with_error(client):
    form = _full_form()
    form["general.workers"] = "abc"
    r = client.post("/jobs", data=form, follow_redirects=False)
    assert r.status_code == 200
    assert "general.workers" in r.text and "error" in r.text.lower()


def test_job_detail_404(client):
    assert client.get("/jobs/999").status_code == 404


def test_cancel_queued_via_route(client):
    form = _full_form()
    form.update({"general.input": "/tmp/clip.mkv"})
    job_id = int(client.post("/jobs", data=form, follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/jobs/{job_id}/cancel", follow_redirects=False)
    assert r.status_code == 303
    assert db.get_job(job_id)["status"] == db.CANCELLED


def test_rerun_clones_a_new_queued_job(client):
    form = _full_form()
    form.update({"__name": "orig", "general.input": "/tmp/clip.mkv"})
    job_id = int(client.post("/jobs", data=form, follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/jobs/{job_id}/rerun", follow_redirects=False)
    new_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert new_id != job_id
    new_row = db.get_job(new_id)
    assert new_row["status"] == db.QUEUED
    assert "rerun" in new_row["name"]
