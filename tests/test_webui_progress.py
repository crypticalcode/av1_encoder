"""Unit tests for the pure log-line progress parser."""

from webui import progress
from webui.progress import ProgressState, parse_line

# Lines carry the per-job file handler prefix (timestamp + level + logger name).
PREFIX = "2026-06-06 12:00:00 I av1_encoder "


def p(msg: str) -> str:
    return PREFIX + msg


def test_parse_each_event_kind():
    assert parse_line(p("scene=3 status=start frames=300:400")).kind == "scene"
    assert parse_line(p("pipeline scenes=0:2 total=10")).kind == "pipeline_total"
    assert parse_line(p("pipeline status=ok output=clip_AV1_Merged.mkv parts=2")).kind == "pipeline_done"
    assert parse_line(p("scene_detect status=start reason=x")).kind == "scene_detect"
    assert parse_line(p("encode mode=fixed_crf crf=32")).kind == "encode"
    assert parse_line(p("task=run_video_pipeline status=ok dur=1.0s")).kind == "task"
    assert parse_line(p("fatal stage=run_video_pipeline type=EncoderError detail=boom")).kind == "fatal"
    assert parse_line(p("some unrelated debug line")) is None


def test_pipeline_done_output_with_no_spaces_in_name():
    ev = parse_line(p("pipeline status=ok output=My_Clip_AV1_Merged.mkv parts=5"))
    assert ev.data["output"] == "My_Clip_AV1_Merged.mkv"
    assert ev.data["parts"] == "5"


def test_state_accumulates_counts_and_outputs():
    state = ProgressState()
    lines = [
        "task=run_video_pipeline status=start",
        "scene_detect status=start reason=missing_scene_file",
        "pipeline scenes=0:2 total=10",
        "scene=0 status=start frames=0:100",
        "encode mode=fixed_crf crf=32",
        "scene=0 status=ok output=clip_sc0000.mkv",
        "scene=1 status=skip output=clip_sc0001.mkv",
        "pipeline status=ok output=clip_AV1_Merged.mkv parts=2",
        "task=run_video_pipeline status=ok dur=2.0s",
    ]
    for line in lines:
        state.update(p(line))

    assert state.total_scenes == 10
    assert state.processed_total == 2
    assert state.done_scenes == 2
    assert state.fraction() == 1.0
    assert state.outputs == ["clip_AV1_Merged.mkv"]
    assert state.fatal is None
    assert state.current_stage == progress.STAGE_MERGING


def test_state_does_not_double_count_scene_index():
    state = ProgressState()
    state.update(p("pipeline scenes=0:3 total=3"))
    state.update(p("scene=0 status=ok output=a.mkv"))
    state.update(p("scene=0 status=ok output=a.mkv"))  # duplicate
    assert state.done_scenes == 1


def test_state_marks_fatal():
    state = ProgressState()
    state.update(p("fatal stage=run_video_pipeline type=EncoderError detail=stub_failure"))
    assert state.fatal is not None
    assert "stub_failure" in state.fatal
    assert state.current_stage == progress.STAGE_FAILED


def test_fraction_none_before_total_known():
    assert ProgressState().fraction() is None
