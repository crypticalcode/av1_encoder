from pathlib import Path
from types import SimpleNamespace

import pytest

from encoder import config as config_module
from encoder import engine, filters, media, utils
from encoder.aspects import CommandExecutionError, EncoderError


def _default_cfg():
    return config_module.load_config(SimpleNamespace(config_file=None, input=None, output=None, log_level=None))


def test_vapoursynth_script_generation():
    cfg = _default_cfg()
    script = filters.generate_vapoursynth_script(
        Path("video.mkv"),
        "knlmeans",
        settings=cfg["video"]["denoise_settings"],
        config=cfg,
    )
    assert "import vapoursynth" in script
    assert "core.knlm.KNLMeansCL" in script
    assert 'source="video.mkv"' in script


def test_vapoursynth_script_aspect_correction_block():
    cfg = _default_cfg()
    script = filters.generate_vapoursynth_script(
        Path("video.mkv"),
        "none",
        aspect_correction={"needs_resize": True, "width": 1440, "height": 1080},
        config=cfg,
    )

    assert "core.resize.Spline36(clip, width=1440, height=1080)" in script
    assert 'prop="_SARNum", intval=1' in script
    assert 'prop="_SARDen", intval=1' in script


def test_qtgmc_generation_requires_havsfunc():
    cfg = _default_cfg()
    script = filters.generate_vapoursynth_script(
        Path("video.mkv"),
        "none",
        deinterlacer="qtgmc",
        deinterlace_settings={"preset": "Slow", "tff": True, "fpsdivisor": 1},
        config=cfg,
    )

    assert "from vsdeinterlace import QTempGaussMC" not in script
    assert "havsfunc.QTGMC" in script
    assert "QTGMC requested, but havsfunc.QTGMC is unavailable." in script
    assert "clip = haf.QTGMC(clip, Preset='Slow', TFF=True, FPSDivisor=1)" in script


def test_bob_deinterlacer_generation_uses_builtin_resize():
    cfg = _default_cfg()
    script = filters.generate_vapoursynth_script(
        Path("video.mkv"),
        "none",
        deinterlacer="bob",
        deinterlace_settings={"tff": True, "fpsdivisor": 2},
        config=cfg,
    )

    assert "clip = core.resize.Bob(clip, tff=True)" in script
    assert "clip = clip[::2]" in script

def test_av1an_command_structure(tmp_path):
    # 1. Create a real temporary file so .exists() returns True
    scene_file = tmp_path / "scenes.json"
    scene_file.touch() 
    
    fake_cfg = _default_cfg()
    fake_cfg["general"]["output_mode"] = "web"
    fake_cfg["audio"].update(
        {
            "languages": ["eng"],
            "codec": "libopus",
            "bitrate": "128k",
            "channel_layout": "stereo",
            "loudnorm": "I=-16:TP=-1.5:LRA=11",
        }
    )
    fake_cfg["mux"].update({"keep_subtitles": False, "keep_chapters": False, "keep_attachments": False})
    fake_hdr = {"color-primaries": "bt2020"}
    
    cmd = engine.build_av1an_command(
        Path("in.mkv"), 
        Path("out.webm"), 
        scene_file,  # Pass the temp file path
        fake_cfg, 
        fake_hdr
    )
    
    cmd_str = " ".join(cmd)
    
    # Assert specific flags exist
    assert "--color-primaries bt2020" in cmd_str
    assert "-c:a libopus" in cmd_str 
    # Check for the dynamic temp path
    assert f"--scenes {str(scene_file)}" in cmd_str
    assert "--chunk-method hybrid" in cmd_str
    assert "--split-method none" in cmd_str
    assert "-x 0" in cmd_str


def test_av1an_verbose_is_off_by_default(tmp_path):
    scene_file = tmp_path / "scenes.json"
    scene_file.touch()

    cfg = _default_cfg()
    cmd = engine.build_av1an_command(Path("in.mkv"), Path("out.mkv"), scene_file, cfg, {})

    assert "--verbose" not in cmd


def test_execute_command_raises_concise_error(monkeypatch):
    def fake_run(cmd, capture_output, check):
        assert capture_output is True
        assert check is False
        return utils.subprocess.CompletedProcess(cmd, 2, stdout=b"", stderr=b"first failure\nfollow up noise")

    monkeypatch.setattr(utils.subprocess, "run", fake_run)

    with pytest.raises(CommandExecutionError) as exc_info:
        utils.execute_command(["av1an", "-i", "in.mkv", "-o", "out.mkv"])

    message = str(exc_info.value)
    assert "cmd_failed rc=2" in message
    assert "exe=av1an" in message
    assert "first failure" in message
    assert "follow up noise" in message


def test_execute_command_reports_diagnostic_tail(monkeypatch):
    stderr = "\n".join(
        [
            "INFO banner",
            "INFO queue details",
            "WARNING harmless setup warning",
            "ERROR encoder failed because output path is locked",
        ]
    ).encode()

    def fake_run(cmd, capture_output, check):
        return utils.subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=stderr)

    monkeypatch.setattr(utils.subprocess, "run", fake_run)

    with pytest.raises(CommandExecutionError) as exc_info:
        utils.execute_command(["av1an", "-i", "in.mkv", "-o", "out.mkv"])

    message = str(exc_info.value)
    assert "INFO banner" not in message
    assert "WARNING harmless setup warning" in message
    assert "ERROR encoder failed because output path is locked" in message


def test_detect_crop_parses_ffmpeg_cropdetect_line(monkeypatch):
    stderr = (
        "[Parsed_cropdetect_0 @ 000001] x1:0 x2:767 y1:1 y2:574 w:768 h:574 x:0 y:1 pts:1 "
        "crop=768:574:0:1\n"
    )

    def fake_run(cmd, capture_output, text, check):
        assert capture_output is True
        assert text is True
        assert check is False
        return utils.subprocess.CompletedProcess(cmd, 0, stdout="", stderr=stderr)

    monkeypatch.setattr(utils.subprocess, "run", fake_run)

    assert utils.detect_crop(Path("video.mkv"), _default_cfg()) == (1, 1)


def test_audio_settings_are_honored():
    cfg = _default_cfg()
    cfg["audio"].update({"codec": "aac", "bitrate": "192k", "channels": 2, "channel_layout": ""})

    audio_args = engine.build_audio_args(cfg, "archive")

    assert "-c:a aac" in audio_args
    assert "-b:a 192k" in audio_args
    assert "-ac 2" in audio_args


def test_mux_settings_are_honored():
    cfg = _default_cfg()
    cfg["mux"].update({"keep_subtitles": False, "keep_chapters": False, "keep_attachments": False})

    misc_args = engine.build_misc_args(cfg, "web")

    assert "-sn" in misc_args
    assert "-map_chapters -1" in misc_args
    assert "-map -0:t" in misc_args


def test_vspipe_failure_reports_vapoursynth_error(tmp_path, monkeypatch):
    vpy = tmp_path / "scene.vpy"
    out = tmp_path / "scene.mkv"
    out.touch()
    cfg = _default_cfg()

    started_cmds: list[list[str]] = []

    class _FakeStream:
        def __init__(self, data: bytes = b""):
            self._data = data
            self.closed = False

        def read(self):
            return self._data

        def close(self):
            self.closed = True

    class _FakeProcess:
        def __init__(self, cmd, **kwargs):
            started_cmds.append(cmd)
            self.cmd = cmd
            self.stdout = _FakeStream() if cmd[0] == "vspipe" else None
            self.stderr = (
                _FakeStream(b"QTGMC requested, but havsfunc.QTGMC is unavailable")
                if cmd[0] == "vspipe"
                else _FakeStream(b"invalid stdin")
            )
            self.returncode = 1 if cmd[0] == "vspipe" else 1

        def communicate(self):
            return b"", self.stderr.read()

        def wait(self):
            return self.returncode

    monkeypatch.setattr(utils.subprocess, "Popen", _FakeProcess)

    try:
        utils.encode_intermediate_ffv1(vpy, out, cfg)
    except EncoderError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected EncoderError")

    assert "vspipe failed" in message
    assert "QTGMC requested" in message
    assert not out.exists()
    assert "-f" in started_cmds[1]
    assert "yuv4mpegpipe" in started_cmds[1]


def test_ffprobe_hdr_failure_is_fatal(monkeypatch):
    def fake_run(cmd, capture_output, text, check):
        assert capture_output is True
        assert text is True
        assert check is False
        return media.subprocess.CompletedProcess(cmd, 1, stdout="", stderr="probe failed")

    monkeypatch.setattr(media.subprocess, "run", fake_run)

    with pytest.raises(CommandExecutionError) as exc_info:
        media.get_hdr_params(Path("video.mkv"))

    assert "cmd_failed rc=1" in str(exc_info.value)
    assert "probe failed" in str(exc_info.value)


def test_ffprobe_aspect_missing_stream_is_fatal(monkeypatch):
    def fake_run(cmd, capture_output, text, check):
        assert capture_output is True
        assert text is True
        assert check is False
        return media.subprocess.CompletedProcess(cmd, 0, stdout='{"streams":[]}', stderr="")

    monkeypatch.setattr(media.subprocess, "run", fake_run)

    with pytest.raises(EncoderError, match="ffprobe_aspect no_video_stream"):
        media.get_non_anamorphic_dimensions(Path("video.mkv"))
