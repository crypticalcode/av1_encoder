"""Pure parser for the encoder's ``key=value`` log lines.

The encoder logs progress as plain ``logger.info("scene=%s status=...")`` calls.
The per-job *file* handler prefixes every line with
``YYYY-mm-dd HH:MM:SS L av1_encoder ...`` (see ``encoder/logging_utils.py``), so
every pattern here is matched anywhere in the line rather than anchored to the
start. This module has no I/O and no DB access; it is exercised directly in unit
tests against sample lines.

Verified log sources (working tree):
    pipeline scenes=S:E total=T               main.py:151
    scene=N status=start frames=A:B           main.py:67
    scene=N status=ok output=NAME             main.py:99
    scene=N status=skip output=NAME           main.py:64
    scene_detect status=start|analyze|ok ...  main.py:118 / scenes.py
    encode mode=target_quality|fixed_crf ...  engine.py:119/122
    pipeline status=ok output=NAME parts=N    main.py:201/203
    task=run_video_pipeline status=start|ok   aspects.py:124/130
    aspect_resize width=W height=H            main.py:129
    fatal stage=NAME ...                      aspects.py:161/165/170/175
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Friendly stage labels surfaced in the UI.
STAGE_QUEUED = "queued"
STAGE_STARTING = "starting"
STAGE_SCENE_DETECT = "detecting scenes"
STAGE_ENCODING = "encoding"
STAGE_MERGING = "merging"
STAGE_DONE = "done"
STAGE_FAILED = "failed"

_RE_PIPELINE_TOTAL = re.compile(r"\bpipeline scenes=(\d+):(\d+) total=(\d+)")
_RE_PIPELINE_DONE = re.compile(r"\bpipeline status=ok output=(.+?) parts=(\d+)")
_RE_SCENE = re.compile(r"\bscene=(\d+) status=(start|ok|skip)")
_RE_SCENE_DETECT = re.compile(r"\bscene_detect status=(\w+)")
_RE_ENCODE = re.compile(r"\bencode mode=(\w+)")
_RE_TASK = re.compile(r"\btask=(\w+) status=(start|ok)")
_RE_FATAL = re.compile(r"\bfatal stage=(\w+)")


@dataclass
class ProgressEvent:
    """A single recognised log event."""

    kind: str
    data: dict[str, str] = field(default_factory=dict)


def parse_line(line: str) -> ProgressEvent | None:
    """Return a :class:`ProgressEvent` for a recognised line, else ``None``."""
    # Order matters only where patterns could overlap; these do not, but the
    # cheap/common cases are checked first.
    m = _RE_SCENE.search(line)
    if m:
        return ProgressEvent("scene", {"index": m.group(1), "status": m.group(2)})

    m = _RE_PIPELINE_DONE.search(line)
    if m:
        return ProgressEvent("pipeline_done", {"output": m.group(1), "parts": m.group(2)})

    m = _RE_PIPELINE_TOTAL.search(line)
    if m:
        return ProgressEvent(
            "pipeline_total",
            {"start": m.group(1), "end": m.group(2), "total": m.group(3)},
        )

    m = _RE_SCENE_DETECT.search(line)
    if m:
        return ProgressEvent("scene_detect", {"status": m.group(1)})

    m = _RE_ENCODE.search(line)
    if m:
        return ProgressEvent("encode", {"mode": m.group(1)})

    m = _RE_FATAL.search(line)
    if m:
        return ProgressEvent("fatal", {"stage": m.group(1), "detail": line.strip()})

    m = _RE_TASK.search(line)
    if m:
        return ProgressEvent("task", {"name": m.group(1), "status": m.group(2)})

    return None


@dataclass
class ProgressState:
    """Accumulates :func:`parse_line` events into DB-ready fields.

    The worker feeds every log line through :meth:`update` and persists the
    public fields after each batch. Pure: no I/O.
    """

    total_scenes: int | None = None
    processed_total: int | None = None
    done_scenes: int = 0
    current_stage: str = STAGE_QUEUED
    outputs: list[str] = field(default_factory=list)
    fatal: str | None = None
    _done_indices: set[int] = field(default_factory=set, repr=False)

    def update(self, line: str) -> ProgressEvent | None:
        event = parse_line(line)
        if event is None:
            return None

        kind = event.kind
        if kind == "task" and event.data["status"] == "start":
            if self.current_stage in (STAGE_QUEUED, STAGE_FAILED):
                self.current_stage = STAGE_STARTING
        elif kind == "scene_detect":
            self.current_stage = STAGE_SCENE_DETECT
        elif kind == "pipeline_total":
            self.total_scenes = int(event.data["total"])
            self.processed_total = int(event.data["end"]) - int(event.data["start"])
            self.current_stage = STAGE_ENCODING
        elif kind == "scene":
            self.current_stage = STAGE_ENCODING
            if event.data["status"] in ("ok", "skip"):
                idx = int(event.data["index"])
                if idx not in self._done_indices:
                    self._done_indices.add(idx)
                    self.done_scenes = len(self._done_indices)
        elif kind == "pipeline_done":
            self.current_stage = STAGE_MERGING
            out = event.data["output"]
            if out not in self.outputs:
                self.outputs.append(out)
        elif kind == "fatal":
            self.fatal = event.data["detail"]
            self.current_stage = STAGE_FAILED

        return event

    def fraction(self) -> float | None:
        """Coarse completion fraction, or ``None`` when not yet known."""
        if not self.processed_total:
            return None
        return min(1.0, self.done_scenes / self.processed_total)
