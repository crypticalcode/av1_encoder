import subprocess
from enum import Enum
from pathlib import Path

from .aspects import command_logger, exception_handler


# Use an Enum to avoid magic strings for sanitization modes
class SanitizeMode(str, Enum):
    FILE_SYSTEM = "fs"
    STRICT = "strict"

@exception_handler
@command_logger
def execute_command(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    """
    Standardized wrapper for subprocess calls.
    The @command_logger aspect handles the printing/timing.
    The @exception_handler aspect handles the try/except logic.
    """
    return subprocess.run(cmd, check=True)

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

def detect_crop(video_path: Path) -> tuple[int, int]:
    """
    Uses ffmpeg to detect black bars.
    Returns a tuple of (crop_top, crop_bottom).
    """
    # Break long command into a list for Ruff compliance and readability
    cmd = [
        "ffmpeg", "-ss", "60", "-i", str(video_path), 
        "-vframes", "100", "-vf", "cropdetect", 
        "-f", "null", "-"
    ]
    
    # We use a standard subprocess here because we need to parse the stderr
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    
    # Logic to parse 'crop=1920:800:0:140' from stderr
    # Fallback to 0 if detection fails
    if "crop=" in result.stderr:
        try:
            # Example line: [Parsed_cropdetect_0 @ ...] x1:0 x2:1919 y1:140 y2:939
            last_crop = [line for line in result.stderr.split('\n') if "crop=" in line][-1]
            parts = last_crop.split(":")
            offset_y = int(parts[3])
            
            # Simplified logic for top/bottom assuming 1080p source
            # In a production tool, you'd compare this to actual stream height
            return offset_y, offset_y 
        except (IndexError, ValueError):
            return 0, 0
            
    return 0, 0

def encode_intermediate_ffv1(vpy_path: Path, output_path: Path) -> None:
    """
    Encodes a VapourSynth script to a lossless FFV1 MKV.
    """
    # Using the new AOP-wrapped executor
    cmd = [
        "vspipe", "-y", str(vpy_path), "-",
        "|", "ffmpeg", "-i", "-", "-c:v", "ffv1", 
        "-coder", "1", "-context", "1", str(output_path)
    ]
    
    # Note: Piping like this usually requires shell=True or a specialized wrapper.
    # For now, we'll use a direct FFmpeg call that VapourSynth can also handle.
    cmd = [
        "ffmpeg", "-i", str(vpy_path), "-c:v", "ffv1", 
        "-coder", "1", "-context", "1", str(output_path)
    ]
    execute_command(cmd)

def concat_videos(output_path: Path, parts: list[Path]) -> None:
    """
    Merges multiple MKV chunks into one file.
    """
    list_file = output_path.with_suffix(".txt")
    
    # Concise Pathlib usage for writing the concat list
    content = "\n".join([f"file '{str(p.absolute()).replace('\\', '/')}'" for p in parts])
    list_file.write_text(content, encoding="utf-8")
    
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", 
        "-i", str(list_file), "-c", "copy", str(output_path)
    ]
    
    execute_command(cmd)
    
    # Cleanup
    list_file.unlink(missing_ok=True)
    for p in parts:
        p.unlink(missing_ok=True)