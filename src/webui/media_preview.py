"""Output preview helpers: sizes, ratios, HDR params, thumbnails, range serving.

Sizes and the source/output ratio always work (``os.stat``). HDR params and
thumbnails are best-effort: they reuse the encoder's ffprobe helpers and ffmpeg,
which may be absent in CI — callers must tolerate ``None``.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


@dataclass
class OutputInfo:
    path: Path
    name: str
    size_bytes: int
    ratio: float | None  # output_size / source_size


def _human(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def human_size(num: int) -> str:
    return _human(float(num))


def list_outputs(output_paths: list[str], source: str | None) -> list[OutputInfo]:
    source_size = None
    if source and Path(source).exists():
        source_size = Path(source).stat().st_size
    infos: list[OutputInfo] = []
    for raw in output_paths:
        path = Path(raw)
        if not path.exists():
            continue
        size = path.stat().st_size
        ratio = (size / source_size) if source_size else None
        infos.append(OutputInfo(path=path, name=path.name, size_bytes=size, ratio=ratio))
    return infos


def hdr_params(path: Path) -> dict[str, str] | None:
    """Best-effort HDR metadata via the encoder's own helper (needs ffprobe)."""
    try:
        from encoder.media import get_hdr_params

        return get_hdr_params(path)
    except Exception:  # noqa: BLE001 - ffprobe missing or non-HDR source
        return None


def dimensions(path: Path) -> dict | None:
    try:
        from encoder.media import get_non_anamorphic_dimensions

        return get_non_anamorphic_dimensions(path)
    except Exception:  # noqa: BLE001
        return None


def make_thumbnail(video: Path, dest: Path, at_seconds: float = 1.0) -> Path | None:
    """Extract a single JPEG frame with ffmpeg. Returns ``None`` if unavailable."""
    if dest.exists():
        return dest
    if shutil.which("ffmpeg") is None:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-ss", str(at_seconds), "-i", str(video),
        "-frames:v", "1", "-vf", "scale=320:-1", str(dest),
    ]
    result = subprocess.run(cmd, capture_output=True)
    return dest if result.returncode == 0 and dest.exists() else None


@dataclass
class RangeSlice:
    start: int
    end: int  # inclusive
    size: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def parse_range(header: str | None, file_size: int) -> RangeSlice | None:
    """Parse a single ``bytes=start-end`` Range header. Returns ``None`` if absent."""
    if not header or not header.startswith("bytes="):
        return None
    spec = header[len("bytes="):].split(",")[0].strip()
    start_s, _, end_s = spec.partition("-")
    if start_s == "":  # suffix range: bytes=-N (last N bytes)
        n = int(end_s)
        start = max(0, file_size - n)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1
    end = min(end, file_size - 1)
    if start > end:
        return None
    return RangeSlice(start=start, end=end, size=file_size)


def iter_file_range(path: Path, slice_: RangeSlice, chunk: int = 1024 * 256) -> Iterator[bytes]:
    remaining = slice_.length
    with open(path, "rb") as fh:
        fh.seek(slice_.start)
        while remaining > 0:
            data = fh.read(min(chunk, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data
