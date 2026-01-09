import json
import subprocess
from pathlib import Path
from typing import Dict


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
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        
        # Fallback: check stream side data first, then frame side data
        stream = data['streams'][0]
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
                    return str(float(val.split('/')[0])/float(val.split('/')[1])) if '/' in str(val) else str(val)
                
                r_x, r_y = fmt(item['red_x']), fmt(item['red_y'])
                g_x, g_y = fmt(item['green_x']), fmt(item['green_y'])
                b_x, b_y = fmt(item['blue_x']), fmt(item['blue_y'])
                wp_x, wp_y = fmt(item['white_point_x']), fmt(item['white_point_y'])
                max_l, min_l = fmt(item['max_luminance']), fmt(item['min_luminance'])
                
                params['mastering-display'] = (
                                    f"G({g_x},{g_y})B({b_x},{b_y})R({r_x},{r_y})"
                                    f"WP({wp_x},{wp_y})L({max_l},{min_l})"
                                )            
            if 'Content light level metadata' in side_type:
                params['content-light'] = f"{item.get('max_content', '0')},{item.get('max_average', '0')}"

        return params
    except Exception as e:
        print(f"[Warning] HDR detection failed: {e}")
        return {}