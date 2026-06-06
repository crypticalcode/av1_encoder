"""A stand-in for the ``av1-encode`` CLI used by web-UI tests.

It speaks the same contract the worker depends on: read ``-c settings.toml``,
write the encoder's real ``key=value`` log lines to ``[general].log_file``, and
drop dummy outputs in ``[general].output_dir``. No real encoding toolchain is
needed, so the worker -> DB -> progress -> SSE -> outputs path is exercised
deterministically in CI.

Modes (via ``AV1WEB_STUB_MODE``): ``ok`` (default), ``fail`` (emit ``fatal`` and
exit 1), ``hang`` (start a scene then sleep, for cancel tests).
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib


def _config_path(argv: list[str]) -> str:
    for i, arg in enumerate(argv):
        if arg in ("-c", "--config-file"):
            return argv[i + 1]
    raise SystemExit("fake_av1_encode: missing -c <config>")


def main() -> int:
    cfg_path = _config_path(sys.argv[1:])
    with open(cfg_path, "rb") as fh:
        cfg = tomllib.load(fh)
    general = cfg.get("general", {})

    log_file = Path(general["log_file"])
    out_dir = Path(general["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    delay = float(os.environ.get("AV1WEB_STUB_DELAY", "0"))
    mode = os.environ.get("AV1WEB_STUB_MODE", "ok")
    total = 10

    test_range = general.get("test_range")
    if test_range:
        start, end = (int(x) for x in str(test_range).split(":"))
    else:
        start, end = 0, 3
    end = min(end, total)

    log_fh = open(log_file, "a", encoding="utf-8")

    def log(msg: str) -> None:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        log_fh.write(f"{ts} I av1_encoder {msg}\n")
        log_fh.flush()

    stem = Path(str(general.get("input") or "clip")).stem or "clip"

    log("task=run_video_pipeline status=start")

    if mode == "hang":
        log(f"pipeline scenes={start}:{end} total={total}")
        log(f"scene={start} status=start frames=0:100")
        time.sleep(float(os.environ.get("AV1WEB_STUB_HANG", "120")))
        return 0

    log("scene_detect status=start reason=missing_scene_file")
    log(f"scene_detect status=ok scenes={total} output={stem}_scenes.json")
    log(f"pipeline scenes={start}:{end} total={total}")

    parts: list[Path] = []
    for idx in range(start, end):
        log(f"scene={idx} status=start frames={idx * 100}:{idx * 100 + 100}")
        log("encode mode=fixed_crf crf=32")
        if delay:
            time.sleep(delay)
        part = out_dir / f"{stem}_sc{idx:04d}_QTGMC_NONE.mkv"
        part.write_bytes(b"\x00" * 1024)
        log(f"scene={idx} status=ok output={part.name}")
        parts.append(part)

    if mode == "fail":
        log("fatal stage=run_video_pipeline type=EncoderError detail=stub_failure")
        return 1

    if len(parts) > 1:
        merged = out_dir / f"{stem}_AV1_Merged.mkv"
        merged.write_bytes(b"\x00" * 2048)
        log(f"pipeline status=ok output={merged.name} parts={len(parts)}")
    elif parts:
        log(f"pipeline status=ok output={parts[0].name} parts=1")

    log("task=run_video_pipeline status=ok dur=1.00s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
