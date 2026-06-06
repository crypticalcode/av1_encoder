import json
import subprocess
from pathlib import Path
from typing import Dict, Optional, Tuple

from .aspects import CommandExecutionError, EncoderError
from .logging_utils import compact_text


def _parse_ratio(ratio: str) -> Optional[Tuple[int, int]]:
    """Parses ratio values like '4:3' and returns (num, den)."""
    if not ratio or ratio in {"N/A", "0:1", "0:0"}:
        return None

    if ":" not in ratio:
        return None

    try:
        num_s, den_s = ratio.split(":", 1)
        num = int(num_s)
        den = int(den_s)
        if num <= 0 or den <= 0:
            return None
        return num, den
    except (TypeError, ValueError):
        return None


def get_hdr_params(filepath: Path) -> Dict[str, str]:
    """
    Extracts HDR metadata using ffprobe and formats it for SVT-AV1.
    Preserves exact logic for converting fraction strings to floats.
    """
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_streams", "-select_streams", "v:0",
        "-show_frames", "-read_intervals", "%+#1",
        "-show_entries",
        "stream=color_primaries,color_transfer,color_space,chroma_location,side_data_list",
        str(filepath)
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise CommandExecutionError(cmd, result.returncode, stdout=result.stdout, stderr=result.stderr)

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise EncoderError(f"ffprobe_hdr invalid_json file={filepath} detail={compact_text(exc)}") from exc

    streams = data.get("streams", [])
    if not streams:
        raise EncoderError(f"ffprobe_hdr no_video_stream file={filepath}")

    # Fallback: check stream side data first, then frame side data
    stream = streams[0]
    params = {}

    # 1. Color Primaries / Matrix / Transfer
    prim = stream.get('color_primaries', '')
    if 'bt2020' in prim:
        params['color-primaries'] = 'bt2020'

    trans = stream.get('color_transfer', '')
    if 'smpte2084' in trans or 'pq' in trans:
        params['transfer-characteristics'] = 'smpte2084'

    matrix = stream.get('color_space', '')
    if 'bt2020nc' in matrix or 'bt2020-ncl' in matrix:
        params['matrix-coefficients'] = 'bt2020-ncl'

    chroma = stream.get('chroma_location', '')
    if 'topleft' in chroma:
        params['chroma-sample-position'] = 'topleft'
    elif 'left' in chroma:
        params['chroma-sample-position'] = 'vertical'

    # 2. Side Data (Mastering Display & Content Light)
    side_data = stream.get('side_data_list', [])
    if not side_data and 'frames' in data and data['frames']:
        side_data = data['frames'][0].get('side_data_list', [])

    for item in side_data:
        side_type = item.get('side_data_type', '')

        if 'Mastering display metadata' in side_type:
            def fmt(val: str) -> str:
                return str(float(val.split('/')[0]) / float(val.split('/')[1])) if '/' in str(val) else str(val)

            try:
                r_x, r_y = fmt(item['red_x']), fmt(item['red_y'])
                g_x, g_y = fmt(item['green_x']), fmt(item['green_y'])
                b_x, b_y = fmt(item['blue_x']), fmt(item['blue_y'])
                wp_x, wp_y = fmt(item['white_point_x']), fmt(item['white_point_y'])
                max_l, min_l = fmt(item['max_luminance']), fmt(item['min_luminance'])
            except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
                detail = compact_text(exc)
                raise EncoderError(f"ffprobe_hdr invalid_mastering_display file={filepath} detail={detail}") from exc

            params['mastering-display'] = (
                f"G({g_x},{g_y})B({b_x},{b_y})R({r_x},{r_y})"
                f"WP({wp_x},{wp_y})L({max_l},{min_l})"
            )
        if 'Content light level metadata' in side_type:
            params['content-light'] = f"{item.get('max_content', '0')},{item.get('max_average', '0')}"

    return params


def get_non_anamorphic_dimensions(filepath: Path) -> Dict[str, int | bool]:
    """
    Reads stream geometry and computes square-pixel target dimensions.
    Returns {'needs_resize': bool, 'width': int, 'height': int}.
    """
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_streams", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,sample_aspect_ratio,display_aspect_ratio",
        str(filepath)
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise CommandExecutionError(cmd, result.returncode, stdout=result.stdout, stderr=result.stderr)

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise EncoderError(f"ffprobe_aspect invalid_json file={filepath} detail={compact_text(exc)}") from exc

    streams = data.get("streams", [])
    if not streams:
        raise EncoderError(f"ffprobe_aspect no_video_stream file={filepath}")

    stream = streams[0]
    try:
        width = int(stream.get("width", 0) or 0)
        height = int(stream.get("height", 0) or 0)
    except (TypeError, ValueError) as exc:
        raise EncoderError(f"ffprobe_aspect invalid_dimensions file={filepath} detail={compact_text(exc)}") from exc

    if width <= 0 or height <= 0:
        raise EncoderError(f"ffprobe_aspect invalid_dimensions file={filepath} width={width} height={height}")

    sar = _parse_ratio(str(stream.get("sample_aspect_ratio", "")))
    if sar is None:
        # DAR fallback if SAR is unavailable.
        dar = _parse_ratio(str(stream.get("display_aspect_ratio", "")))
        if dar is None:
            return {"needs_resize": False, "width": width, "height": height}
        dar_num, dar_den = dar
        display_width = (height * dar_num) / dar_den
    else:
        sar_num, sar_den = sar
        display_width = (width * sar_num) / sar_den

    target_width = max(2, int(round(display_width / 2.0) * 2))
    target_height = height if height % 2 == 0 else height + 1

    needs_resize = target_width != width or target_height != height
    return {
        "needs_resize": needs_resize,
        "width": target_width,
        "height": target_height,
    }
