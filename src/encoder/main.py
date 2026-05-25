import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config, engine, filters, media, utils
from .aspects import exception_handler, task_logger
from .logging_utils import configure_logging, get_logger
from .scenes import detect_scenes

logger = get_logger(__name__)


def get_scene_list(scene_path: Path):
    """
    Functional Generator: Transforms JSON data into a clean list of work.
    Supports rich dictionaries, lists of pairs, and flat lists.
    """
    if not scene_path.exists():
        return []
    
    data = json.loads(scene_path.read_text())
    raw_scenes = data.get("scenes", data) if isinstance(data, dict) else data
    
    parsed_scenes = []
    for s in raw_scenes:
        if isinstance(s, dict):
            parsed_scenes.append((s["start_frame"], s["end_frame"]))
        elif isinstance(s, (list, tuple)) and len(s) == 2:
            # THIS handles the [start, end] output from scenes.py
            parsed_scenes.append((s[0], s[1]))
        else:
            # Fallback for single flat ints
            parsed_scenes.append((s, None))
            
    return parsed_scenes

@exception_handler
def process_scene(idx, frames, vid, cfg, out_dir, temp_dir, aspect_correction):
    """
    Encapsulated Logic: Processes a single scene chunk.
    This is the 'Worker' in our pipeline.
    """
    f_start, f_end = frames
    video_cfg = cfg.get("video", {})
    
    # Update file tag to show QTGMC and/or Denoiser
    deint_tag = video_cfg.get("deinterlacer", "").upper()
    den_tag = video_cfg.get("denoiser", "NONE").upper()
    tag = f"_{deint_tag}_{den_tag}" if deint_tag else f"_{den_tag}"
    
    output = out_dir / f"{vid.stem}_sc{idx:04d}{tag}.mkv"
    
    if output.exists():
        return output

    # 1. Autocrop Logic
    if video_cfg.get("autocrop"):
        crop_values = utils.detect_crop(vid)
        video_cfg.setdefault("denoise_settings", {}).update(
            zip(["crop_top", "crop_bottom"], crop_values)
        )

    # 2. VapourSynth & FFV1 Pre-bake
    vpy = out_dir / f"{vid.stem}_s{idx}.vpy"
    vpy.write_text(filters.generate_vapoursynth_script(
        source_path=vid,
        denoiser=video_cfg.get("denoiser"),
        settings=video_cfg.get("denoise_settings"),
        trim=(f_start, f_end),
        aspect_correction=aspect_correction,
        deinterlacer=video_cfg.get("deinterlacer"),
        deinterlace_settings=video_cfg.get("deinterlace_settings"),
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
    
    if not scene_file.exists():
        logger.info("[Pipeline] Scene file missing. Running scene detection...")
        # Optional: You can pass a threshold here from your config if you want
        detect_scenes(vid, scene_file)
    
    scenes = get_scene_list(scene_file)
    aspect_correction = media.get_non_anamorphic_dimensions(vid)
    if aspect_correction.get("needs_resize"):
        logger.info(
            "[Pipeline] Applying non-anamorphic resize "
            f"to {aspect_correction['width']}x{aspect_correction['height']}"
        )
    
# Slice scenes based on CLI range OR config file
    target_range = args.scenes or cfg.get("general", {}).get("test_range")
    
    if target_range:
        s_idx, e_idx = map(int, str(target_range).split(':'))
        # Ensure we don't try to process more scenes than actually exist
        e_idx = min(e_idx, len(scenes))
    else:
        s_idx, e_idx = 0, len(scenes)
        
    logger.info("[Pipeline] Processing scenes %s to %s...", s_idx, e_idx)

    scene_indices = list(range(s_idx, min(e_idx, len(scenes))))
    concurrent_scenes = int(cfg.get("general", {}).get("concurrent_scenes", 1) or 1)
    concurrent_scenes = max(1, concurrent_scenes)

    if concurrent_scenes > 1 and len(scene_indices) > 1:
        logger.info("[Pipeline] Running %s scenes concurrently.", concurrent_scenes)
        completed_parts = {}
        with ThreadPoolExecutor(max_workers=concurrent_scenes) as pool:
            futures = {
                pool.submit(
                    process_scene,
                    i,
                    scenes[i],
                    vid,
                    cfg,
                    out_dir,
                    temp_dir,
                    aspect_correction,
                ): i
                for i in scene_indices
            }

            for future in as_completed(futures):
                idx = futures[future]
                completed_parts[idx] = future.result()

        encoded_parts = [completed_parts[i] for i in scene_indices]
    else:
        encoded_parts = [
            process_scene(i, scenes[i], vid, cfg, out_dir, temp_dir, aspect_correction)
            for i in scene_indices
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
    parser.add_argument("--log-level", help="Override log level (DEBUG, INFO, WARNING, ERROR)")
    parser.add_argument("-q", "--quiet", action="store_true", help="Reduce console output to warnings/errors")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="Increase verbosity (-v info, -vv debug)")
    args = parser.parse_args()

    cfg = config.load_config(args)
    configure_logging(cfg, args.log_level, quiet=args.quiet, verbose_count=args.verbose or 0)
    input_path = Path(cfg["input"])
    
    # Discovery: Identify all target files
    files = [input_path] if input_path.is_file() else list(input_path.glob("*.mkv"))
    
    # Execution Pipeline
    for f in files:
            run_video_pipeline(f, args, cfg)
            
if __name__ == "__main__":
    cli()