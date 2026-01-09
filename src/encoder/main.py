import argparse
import json
from pathlib import Path

from . import config, engine, filters, media, utils
from .aspects import exception_handler, task_logger


def get_scene_list(scene_path: Path):
    """
    Functional Generator: Transforms JSON data into a clean list of work.
    Supports both rich dictionaries and flat lists.
    """
    if not scene_path.exists():
        return []
    
    data = json.loads(scene_path.read_text())
    # Handle the 'scenes' key in your specific JSON format
    raw_scenes = data.get("scenes", data) if isinstance(data, dict) else data
    
    # Return (start, end) tuples; handle dicts or legacy ints
    return [(s["start_frame"], s["end_frame"]) if isinstance(s, dict) else (s, None) 
            for s in raw_scenes]

@exception_handler
def process_scene(idx, frames, vid, cfg, out_dir, temp_dir):
    """
    Encapsulated Logic: Processes a single scene chunk.
    This is the 'Worker' in our pipeline.
    """
    f_start, f_end = frames
    tag = f"_{cfg['video'].get('denoiser', 'none').upper()}"
    output = out_dir / f"{vid.stem}_sc{idx:04d}{tag}.mkv"
    
    if output.exists():
        return output

    # 1. Autocrop Logic (using our Aspect-ready utils)
    video_cfg = cfg.get("video", {})
    if video_cfg.get("autocrop"):
        # Functional update: zip keys to values from detect_crop
        crop_values = utils.detect_crop(vid)
        video_cfg["denoise_settings"].update(zip(["crop_top", "crop_bottom"], crop_values))

    # 2. VapourSynth & FFV1 Pre-bake
    vpy = out_dir / f"{vid.stem}_s{idx}.vpy"
    vpy.write_text(filters.generate_vapoursynth_script(
        vid, video_cfg.get("denoiser"), video_cfg.get("denoise_settings"), (f_start, f_end)
    ))
    
    ffv1 = temp_dir / f"{vid.stem}_s{idx}.mkv"
    if not ffv1.exists():
        utils.encode_intermediate_ffv1(vpy, ffv1)

    # 3. Encode
    cmd = engine.build_av1an_command(ffv1, output, None, cfg, media.get_hdr_params(vid))
    utils.execute_command(cmd) 
    
    return output

@task_logger
def run_video_pipeline(vid: Path, args, cfg):
    """
    The Orchestrator: Manages the lifecycle of a single video file.
    """
    # Setup Directories (Concise Pathlib)
    out_dir = Path(cfg.get("output_folder", vid.parent))
    temp_dir = Path(cfg.get("general", {}).get("temp_dir", out_dir))
    for d in [out_dir, temp_dir]:
            d.mkdir(parents=True, exist_ok=True)
    # Discover Work
    scene_file = out_dir / f"{utils.sanitize_stem(vid.stem)}_scenes.json"
    scenes = get_scene_list(scene_file)
    
    # Slice scenes based on CLI range
    s_idx, e_idx = map(int, args.scenes.split(':')) if args.scenes else (0, len(scenes))
    
    # Functional Map: Process scenes and collect results
    # We only process the range requested
    encoded_parts = [
        process_scene(i, scenes[i], vid, cfg, out_dir, temp_dir) 
        for i in range(s_idx, min(e_idx, len(scenes)))
    ]

    # Final Merge
    valid_parts = [p for p in encoded_parts if p]
    if len(valid_parts) > 1:
        utils.concat_videos(out_dir / f"{vid.stem}_AV1_Merged.mkv", valid_parts)

@exception_handler
def cli()-> None:
    """
    Entry Point: Handles IO and triggers the pipeline.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("-c", "--config-file", type=Path)
    parser.add_argument("-i", "--input", type=Path)
    parser.add_argument("--scenes", help="start:end")
    args = parser.parse_args()

    cfg = config.load_config(args)
    input_path = Path(cfg["input"])
    
    # Discovery: Identify all target files
    files = [input_path] if input_path.is_file() else list(input_path.glob("*.mkv"))
    
    # Execution Pipeline
    for f in files:
            run_video_pipeline(f, args, cfg)
            
if __name__ == "__main__":
    cli()