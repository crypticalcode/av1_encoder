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
        "general": {"temp_dir": str(tmp_path / "temp"), "concurrent_scenes": 3},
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

    def fake_concat(_output_path, parts):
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
