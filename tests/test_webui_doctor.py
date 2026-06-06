"""Preflight 'doctor' checks and remediation."""

from webui import doctor


def test_run_checks_includes_resources_tools_and_deps(webui_env):
    names = {c.name for c in doctor.run_checks()}
    assert "Encoder resource: defaults.toml" in names
    assert "Encoder resource: template.vpy" in names
    assert "Tool: ffmpeg" in names
    assert "Tool: SvtAv1EncApp" in names
    assert any(n.startswith("Python package") for n in names)


def test_packaged_resources_are_present(webui_env):
    # defaults.toml and template.vpy ship with the package and must be found.
    by_name = {c.name: c for c in doctor.run_checks()}
    assert by_name["Encoder resource: defaults.toml"].ok is True
    assert by_name["Encoder resource: template.vpy"].ok is True


def test_ready_when_everything_present(webui_env, monkeypatch):
    monkeypatch.setattr(doctor, "_which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(doctor, "_has_module", lambda mod: True)
    info = doctor.summary(doctor.run_checks())
    assert info["ready"] is True
    assert info["critical_failures"] == []


def test_not_ready_when_tools_missing(webui_env, monkeypatch):
    monkeypatch.setattr(doctor, "_which", lambda name: None)
    monkeypatch.setattr(doctor, "_has_module", lambda mod: True)
    info = doctor.summary(doctor.run_checks())
    assert info["ready"] is False
    assert any(c.name == "Tool: av1an" for c in info["critical_failures"])


def test_remediation_is_os_aware():
    assert "brew" in doctor.remediation("ffmpeg", "Darwin")["text"]
    assert "winget" in doctor.remediation("ffmpeg", "Windows")["text"]
    assert doctor.remediation("ffmpeg", "Linux")["url"].startswith("http")
    assert doctor.remediation(None)["text"] == ""


def test_init_resources_reports_nothing_missing(webui_env):
    # Resources are packaged, so a healthy checkout has nothing to create.
    assert doctor.init_resources() == []
