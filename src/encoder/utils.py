import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from enum import Enum
from pathlib import Path
from typing import Any

from .aspects import CommandExecutionError, EncoderError, command_logger
from .logging_utils import compact_text, get_logger

logger = get_logger(__name__)

CROPDETECT_PATTERN = re.compile(r"crop=(?P<width>\d+):(?P<height>\d+):(?P<x>\d+):(?P<y>\d+)")


def _decode_output(data: bytes | None) -> str:
    if not data:
        return ""
    return data.decode("utf-8", errors="ignore").strip()


def _remove_partial_output(path: Path) -> None:
    path.unlink(missing_ok=True)


# Use an Enum to avoid magic strings for sanitization modes
class SanitizeMode(str, Enum):
    FILE_SYSTEM = "fs"
    STRICT = "strict"

@command_logger
def execute_command(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    """
    Standardized wrapper for subprocess calls.
    The @command_logger aspect handles the printing/timing.
    Failures raise CommandExecutionError so the pipeline stops at the first
    failed external tool instead of emitting follow-up errors.
    """
    result = subprocess.run(cmd, capture_output=True, check=False)
    if result.returncode != 0:
        raise CommandExecutionError(cmd, result.returncode, stdout=result.stdout, stderr=result.stderr)
    return result

def sanitize_stem(stem: str, mode: SanitizeMode = SanitizeMode.FILE_SYSTEM) -> str:
    """
    Cleans filenames to prevent shell or filesystem issues.
    Uses Pathlib for logic rather than string slicing.
    """
    # Replace common problematic characters
    illegal_chars = [' ', '(', ')', '[', ']', '{', '}', "'", '"', '&']
    clean = stem
    for char in illegal_chars:
        clean = clean.replace(char, "_")
    
    if mode == SanitizeMode.STRICT:
        clean = "".join(c for c in clean if c.isalnum() or c == "_")
        
    return clean.strip("_")


def _parse_cropdetect(stderr: str) -> tuple[int, int]:
    matches = list(CROPDETECT_PATTERN.finditer(stderr))
    if not matches:
        raise EncoderError("cropdetect no_crop_output")

    match = matches[-1]
    offset_y = int(match.group("y"))
    return offset_y, offset_y


def detect_crop(video_path: Path, config: dict[str, Any] | None = None) -> tuple[int, int]:
    """
    Uses ffmpeg to detect black bars.
    Returns a tuple of (crop_top, crop_bottom).
    """
    crop_cfg = (config or {}).get("tools", {}).get("cropdetect", {})
    # Break long command into a list for Ruff compliance and readability
    cmd = [
        str(crop_cfg.get("ffmpeg")), "-ss", str(crop_cfg.get("start_time")), "-i", str(video_path),
        "-vframes", str(crop_cfg.get("frames")), "-vf", str(crop_cfg.get("filter")),
        "-f", str(crop_cfg.get("format")), "-"
    ]
    
    # We use a standard subprocess here because we need to parse the stderr
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise CommandExecutionError(cmd, result.returncode, stdout=result.stdout, stderr=result.stderr)
    
    try:
        crop_top, crop_bottom = _parse_cropdetect(result.stderr)
    except EncoderError as exc:
        raise EncoderError(f"cropdetect parse_failed file={video_path} detail={compact_text(exc)}") from exc

    logger.info("cropdetect file=%s top=%s bottom=%s", video_path.name, crop_top, crop_bottom)
    return crop_top, crop_bottom

def encode_intermediate_ffv1(
    vpy_path: Path,
    output_path: Path,
    config: dict[str, Any] | None = None,
) -> None:
    """
    Encodes a VapourSynth script to a lossless FFV1 MKV.
    Uses vspipe to process the script and pipes raw Y4M data to ffmpeg.
    """
    tools_cfg = (config or {}).get("tools", {})
    vspipe_cfg = tools_cfg.get("vspipe", {})
    ffmpeg_cfg = tools_cfg.get("ffmpeg", {})
    ffv1_cfg = tools_cfg.get("ffv1", {})

    vspipe_cmd = [str(vspipe_cfg.get("executable")), "-c", str(vspipe_cfg.get("container")), str(vpy_path), "-"]
    ffmpeg_cmd = [
        str(ffmpeg_cfg.get("executable")),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "yuv4mpegpipe",
        "-i",
        "-",
        "-c:v",
        str(ffv1_cfg.get("codec")),
        "-coder",
        str(ffv1_cfg.get("coder")),
        "-context",
        str(ffv1_cfg.get("context")),
        str(output_path),
    ]
    
    logger.info("ffv1_pipe status=start script=%s output=%s", vpy_path.name, output_path.name)
    
    # 1. Start vspipe, capturing its error stream.
    vspipe_proc = subprocess.Popen(
        vspipe_cmd, 
        stdout=subprocess.PIPE, 
        stderr=subprocess.PIPE
    )
    
    # 2. Start ffmpeg, feeding it vspipe's output stream
    pipe_stdout = vspipe_proc.stdout
    if pipe_stdout is None:
        raise EncoderError(f"vspipe stdout_missing script={vpy_path}")

    ffmpeg_proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=pipe_stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    
    # 3. Close vspipe stdout in this process so ffmpeg gets EOF when vspipe finishes
    pipe_stdout.close()
    
    # 4. Drain vspipe stderr while ffmpeg consumes stdout. This avoids hiding the
    # real VapourSynth error behind FFmpeg's generic "input file -" failure.
    pipe_stderr = vspipe_proc.stderr
    if pipe_stderr is None:
        raise EncoderError(f"vspipe stderr_missing script={vpy_path}")

    with ThreadPoolExecutor(max_workers=1) as pool:
        vspipe_stderr_future = pool.submit(pipe_stderr.read)
        ffmpeg_stdout, ffmpeg_stderr = ffmpeg_proc.communicate()
        vspipe_proc.wait()
        vs_err = _decode_output(vspipe_stderr_future.result())

    ffmpeg_err = _decode_output(ffmpeg_stderr)
    ffmpeg_out = _decode_output(ffmpeg_stdout)
    
    # 5. Error Handling
    if vspipe_proc.returncode != 0:
        _remove_partial_output(output_path)
        details = vs_err or ffmpeg_err or "No diagnostic output was produced."
        raise EncoderError(f"vspipe failed script={vpy_path.name} detail={compact_text(details)}")
        
    if ffmpeg_proc.returncode != 0:
        _remove_partial_output(output_path)
        details = ffmpeg_err or ffmpeg_out or vs_err or "No diagnostic output was produced."
        raise EncoderError(f"ffmpeg_ffv1 failed script={vpy_path.name} detail={compact_text(details)}")

def concat_videos(output_path: Path, parts: list[Path], config: dict[str, Any] | None = None) -> None:
    """
    Merges multiple MKV chunks into one file.
    """
    tools_cfg = (config or {}).get("tools", {})
    ffmpeg_cfg = tools_cfg.get("ffmpeg", {})
    concat_cfg = tools_cfg.get("concat", {})
    list_file = output_path.with_suffix(".txt")
    
    # Concise Pathlib usage for writing the concat list
    content = "\n".join([f"file '{p.absolute().as_posix()}'" for p in parts])
    list_file.write_text(content, encoding="utf-8")
    
    cmd = [
        str(ffmpeg_cfg.get("executable")), "-y", "-f", str(concat_cfg.get("format")),
        "-safe", str(concat_cfg.get("safe")),
        "-i", str(list_file), "-c", str(concat_cfg.get("codec")), str(output_path)
    ]
    
    execute_command(cmd)
    
    # Cleanup
    list_file.unlink(missing_ok=True)
    for p in parts:
        p.unlink(missing_ok=True)
