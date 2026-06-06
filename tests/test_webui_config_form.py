"""Config-form field metadata, type coercion, round-trip, and validation."""

import tomllib

from webui import config_form

SEED = config_form  # convenience


def _fields(seed_path):
    return config_form.build_fields(seed_path)


def test_types_inferred_from_seed(webui_env):
    from webui import settings

    by_path = {f.path: f for f in config_form.build_fields(settings.seed_toml())}
    assert by_path["general.workers"].type == "int"
    assert by_path["general.strict_errors"].type == "bool"
    assert by_path["general.scene_threshold"].type == "float"
    # [video.params] are numeric, not strings.
    assert by_path["video.params.preset"].type == "int"
    assert by_path["video.params.enable-variance-boost"].type == "int"
    # the one list field
    assert by_path["audio.languages"].type == "list"


def test_injected_rate_control_fields_present(webui_env):
    paths = {f.path for f in config_form.build_fields()}
    assert "video.params.crf" in paths
    assert "video.method" in paths
    assert "video.target_quality" in paths
    assert "video.probe_slow" in paths
    assert "general.test_range" in paths


def test_coerce_and_toml_roundtrip_preserves_types(webui_env):
    fields = config_form.build_fields()
    form = {f.path: f.render_value() for f in fields if f.type != "bool"}
    for f in fields:
        if f.type == "bool" and f.checked:
            form[f.path] = "true"
    form["general.test_range"] = "0:2"
    form["video.params.crf"] = "32"
    form["audio.languages"] = "eng, deu, jpn"

    config = config_form.coerce_form(form, fields)
    roundtrip = tomllib.loads(config_form.to_toml(config))

    assert roundtrip["general"]["workers"] == 1
    assert roundtrip["general"]["strict_errors"] is True
    assert roundtrip["general"]["scene_threshold"] == 27.0
    assert roundtrip["video"]["params"]["preset"] == 2  # stays int
    assert roundtrip["video"]["params"]["crf"] == 32
    assert roundtrip["video"]["params"]["enable-variance-boost"] == 1  # hyphen key preserved
    assert roundtrip["audio"]["languages"] == ["eng", "deu", "jpn"]
    assert roundtrip["general"]["test_range"] == "0:2"


def test_empty_optional_fields_are_omitted(webui_env):
    fields = config_form.build_fields()
    form = {"general.input": "/tmp/x.mkv"}  # everything else blank
    config = config_form.coerce_form(form, fields)
    # crf was blank -> not present, so the encoder default applies later.
    assert "crf" not in config.get("video", {}).get("params", {})
    assert "test_range" not in config.get("general", {})


def test_bad_number_raises_form_error(webui_env):
    fields = config_form.build_fields()
    form = {"general.workers": "not-a-number"}
    try:
        config_form.coerce_form(form, fields)
    except config_form.FormError as exc:
        assert "general.workers" in str(exc)
    else:
        raise AssertionError("expected FormError")


def test_validate_skips_when_defaults_missing(webui_env, tmp_path):
    # defaults.toml is not shipped, so validation degrades gracefully.
    cfg_path = tmp_path / "s.toml"
    cfg_path.write_text(config_form.to_toml({"general": {"output_mode": "web"}}), encoding="utf-8")
    result = config_form.validate(cfg_path)
    assert result.ok is True
    assert result.skipped is True
