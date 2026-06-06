import json
import logging
from pathlib import Path
from types import SimpleNamespace

from encoder import logging_utils, main


class _FakeFuture:
    def __init__(self, value):
        self._value = value

    def result(self):
        return self._value


def test_log_level_precedence_rules():
    assert logging_utils._resolve_effective_level("INFO", "DEBUG") == logging.DEBUG
    assert logging_utils._resolve_effective_level("DEBUG", None, quiet=True) == logging.WARNING
    assert logging_utils._resolve_effective_level("WARNING", None, verbose_count=1) == logging.INFO
    assert logging_utils._resolve_effective_level("WARNING", None, verbose_count=2) == logging.DEBUG
    assert logging_utils._resolve_effective_level("ERROR", None) == logging.ERROR


def test_run_video_pipeline_concurrent_branch_preserves_output_order(tmp_path, monkeypatch):
    vid = tmp_path / "episode.mkv"
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    scene_file = out_dir / "episode_scenes.json"
    scene_file.write_text(json.dumps([[0, 10], [10, 20], [20, 30]]), encoding="utf-8")

    cfg = {
        "output_folder": str(out_dir),
        "general": {
            "temp_dir": str(tmp_path / "temp"),
            "concurrent_scenes": 3,
            "strict_errors": False,
            "scene_threshold": 27.0,
            "scene_show_progress": True,
        },
        "pipeline": {"scene_file_suffix": "_scenes.json", "scene_output_extension": "mkv", "merged_suffix": "_AV1_Merged"},
        "video": {},
    }
    args = SimpleNamespace(scenes=None)

    max_workers_seen = [0]
    submitted_count = [0]
    merged_parts: list[str] = []

    class _FakeExecutor:
        def __init__(self, max_workers):
            max_workers_seen[0] = max_workers

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def submit(self, fn, *fn_args, **fn_kwargs):
            submitted_count[0] += 1
            return _FakeFuture(fn(*fn_args, **fn_kwargs))

    def fake_as_completed(futures):
        # Return in reverse completion order to ensure pipeline reorders by scene index.
        return list(futures.keys())[::-1]

    def fake_process_scene(idx, *_args, **_kwargs):
        return Path(f"part_{idx}.mkv")

    def fake_concat(_output_path, parts, *_args):
        merged_parts[:] = [str(p) for p in parts]

    monkeypatch.setattr(main, "ThreadPoolExecutor", _FakeExecutor)
    monkeypatch.setattr(main, "as_completed", fake_as_completed)
    monkeypatch.setattr(main, "process_scene", fake_process_scene)
    monkeypatch.setattr(main.media, "get_non_anamorphic_dimensions", lambda *_a, **_k: {"needs_resize": False})
    monkeypatch.setattr(main, "detect_scenes", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("unexpected")))
    monkeypatch.setattr(main.utils, "concat_videos", fake_concat)

    main.run_video_pipeline(vid, args, cfg)

    assert max_workers_seen[0] == 3
    assert submitted_count[0] == 3
    assert merged_parts == ["part_0.mkv", "part_1.mkv", "part_2.mkv"]


def test_run_video_pipeline_strict_errors_forces_sequential_processing(tmp_path, monkeypatch):
    vid = tmp_path / "episode.mkv"
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    scene_file = out_dir / "episode_scenes.json"
    scene_file.write_text(json.dumps([[0, 10], [10, 20]]), encoding="utf-8")

    cfg = {
        "output_folder": str(out_dir),
        "general": {"temp_dir": str(tmp_path / "temp"), "concurrent_scenes": 4, "strict_errors": True},
        "pipeline": {"scene_file_suffix": "_scenes.json", "scene_output_extension": "mkv", "merged_suffix": "_AV1_Merged"},
        "video": {},
    }
    processed = []

    monkeypatch.setattr(
        main,
        "ThreadPoolExecutor",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("unexpected executor")),
    )
    monkeypatch.setattr(main.media, "get_non_anamorphic_dimensions", lambda *_a, **_k: {"needs_resize": False})
    monkeypatch.setattr(main, "process_scene", lambda idx, *_a, **_k: processed.append(idx) or Path(f"part_{idx}.mkv"))
    monkeypatch.setattr(main.utils, "concat_videos", lambda *_a, **_k: None)

    main.run_video_pipeline(vid, SimpleNamespace(scenes=None), cfg)

    assert processed == [0, 1]


def test_run_video_pipeline_uses_configured_scene_detection_threshold(tmp_path, monkeypatch):
    vid = tmp_path / "episode.mkv"
    out_dir = tmp_path / "out"
    captured = {}

    cfg = {
        "output_folder": str(out_dir),
        "general": {
            "temp_dir": str(tmp_path / "temp"),
            "concurrent_scenes": 1,
            "scene_threshold": 31.5,
            "scene_show_progress": False,
        },
        "pipeline": {"scene_file_suffix": "_scenes.json", "scene_output_extension": "mkv", "merged_suffix": "_AV1_Merged"},
        "video": {},
    }

    def fake_detect_scenes(_vid, scene_file, threshold, show_progress):
        captured["threshold"] = threshold
        captured["show_progress"] = show_progress
        scene_file.write_text(json.dumps([[0, 10]]), encoding="utf-8")

    monkeypatch.setattr(main, "detect_scenes", fake_detect_scenes)
    monkeypatch.setattr(main.media, "get_non_anamorphic_dimensions", lambda *_a, **_k: {"needs_resize": False})
    monkeypatch.setattr(main, "process_scene", lambda *_a, **_k: Path("part_0.mkv"))

    main.run_video_pipeline(vid, SimpleNamespace(scenes=None), cfg)

    assert captured == {"threshold": 31.5, "show_progress": False}


def test_run_video_pipeline_reports_single_output(tmp_path, monkeypatch, caplog):
    vid = tmp_path / "episode.mkv"
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    scene_file = out_dir / "episode_scenes.json"
    scene_file.write_text(json.dumps([[0, 10]]), encoding="utf-8")

    cfg = {
        "output_folder": str(out_dir),
        "general": {"temp_dir": str(tmp_path / "temp"), "concurrent_scenes": 1},
        "pipeline": {"scene_file_suffix": "_scenes.json", "scene_output_extension": "mkv", "merged_suffix": "_AV1_Merged"},
        "video": {},
    }

    monkeypatch.setattr(main.media, "get_non_anamorphic_dimensions", lambda *_a, **_k: {"needs_resize": False})
    monkeypatch.setattr(main, "process_scene", lambda *_a, **_k: Path("part_0.mkv"))

    caplog.set_level(logging.INFO, logger="av1_encoder")
    main.run_video_pipeline(vid, SimpleNamespace(scenes=None), cfg)

    assert "pipeline status=ok output=part_0.mkv parts=1" in caplog.text
