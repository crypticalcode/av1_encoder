import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config, engine, filters, media, utils
from .aspects import EncoderError, exception_handler, task_logger
from .logging_utils import configure_logging, get_logger
from .scenes import detect_scenes

logger = get_logger(__name__)


def _extension(value: str) -> str:
    return value if value.startswith(".") else f".{value}"


def get_scene_list(scene_path: Path):
    """
    Functional Generator: Transforms JSON data into a clean list of work.
    Supports rich dictionaries, lists of pairs, and flat lists.
    """
    if not scene_path.exists():
        raise EncoderError(f"scene_file missing path={scene_path}")
    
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
            
    if not parsed_scenes:
        raise EncoderError(f"scene_file empty path={scene_path}")

    return parsed_scenes


def process_scene(idx, frames, vid, cfg, out_dir, temp_dir, aspect_correction):
    """
    Encapsulated Logic: Processes a single scene chunk.
    This is the 'Worker' in our pipeline.
    """
    f_start, f_end = frames
    video_cfg = cfg.get("video", {})
    pipeline_cfg = cfg.get("pipeline", {})
    
    # Update file tag to show QTGMC and/or Denoiser
    deint_tag = video_cfg.get("deinterlacer", "").upper()
    den_tag = video_cfg.get("denoiser", "NONE").upper()
    tag = f"_{deint_tag}_{den_tag}" if deint_tag else f"_{den_tag}"
    
    output_ext = _extension(str(pipeline_cfg.get("scene_output_extension")))
    output = out_dir / f"{vid.stem}_sc{idx:04d}{tag}{output_ext}"
    
    if output.exists():
        logger.info("scene=%s status=skip output=%s", idx, output.name)
        return output

    logger.info("scene=%s status=start frames=%s:%s", idx, f_start, f_end)

    # 1. Autocrop Logic
    if video_cfg.get("autocrop"):
        crop_values = utils.detect_crop(vid, cfg)
        video_cfg.setdefault("denoise_settings", {}).update(
            zip(["crop_top", "crop_bottom"], crop_values)
        )

    # 2. VapourSynth & FFV1 Pre-bake
    script_ext = _extension(str(pipeline_cfg.get("script_extension")))
    vpy = out_dir / f"{vid.stem}_s{idx}{script_ext}"
    vpy.write_text(filters.generate_vapoursynth_script(
        source_path=vid,
        denoiser=video_cfg.get("denoiser"),
        settings=video_cfg.get("denoise_settings"),
        trim=(f_start, f_end),
        aspect_correction=aspect_correction,
        deinterlacer=video_cfg.get("deinterlacer"),
        deinterlace_settings=video_cfg.get("deinterlace_settings"),
        config=cfg,
    ))
    
    intermediate_ext = _extension(str(pipeline_cfg.get("intermediate_extension")))
    ffv1 = temp_dir / f"{vid.stem}_s{idx}{intermediate_ext}"
    if not ffv1.exists():
        utils.encode_intermediate_ffv1(vpy, ffv1, cfg)

    # 3. Encode
    cmd = engine.build_av1an_command(ffv1, output, None, cfg, media.get_hdr_params(vid))
    utils.execute_command(cmd)

    logger.info("scene=%s status=ok output=%s", idx, output.name)
    return output

@task_logger
def run_video_pipeline(vid: Path, args, cfg):
    """
    The Orchestrator: Manages the lifecycle of a single video file.
    """
    # Setup Directories (Concise Pathlib)
    general_cfg = cfg.get("general", {})
    pipeline_cfg = cfg.get("pipeline", {})
    out_dir = Path(cfg.get("output_folder", vid.parent))
    temp_dir = Path(general_cfg.get("temp_dir", out_dir))
    for d in [out_dir, temp_dir]:
            d.mkdir(parents=True, exist_ok=True)
    # Discover Work
    scene_file = out_dir / f"{utils.sanitize_stem(vid.stem)}{pipeline_cfg.get('scene_file_suffix')}"
    
    if not scene_file.exists():
        logger.info("scene_detect status=start reason=missing_scene_file")
        detect_scenes(
            vid,
            scene_file,
            threshold=float(general_cfg.get("scene_threshold")),
            show_progress=bool(general_cfg.get("scene_show_progress")),
        )
    
    scenes = get_scene_list(scene_file)
    aspect_correction = media.get_non_anamorphic_dimensions(vid)
    if aspect_correction.get("needs_resize"):
        logger.info(
            "aspect_resize width=%s height=%s",
            aspect_correction["width"],
            aspect_correction["height"],
        )
    
# Slice scenes based on CLI range OR config file
    target_range = args.scenes or cfg.get("general", {}).get("test_range")
    
    if target_range:
        try:
            s_idx, e_idx = map(int, str(target_range).split(':'))
        except ValueError as exc:
            raise EncoderError(f"scene_range invalid value={target_range}") from exc
        # Ensure we don't try to process more scenes than actually exist
        e_idx = min(e_idx, len(scenes))
    else:
        s_idx, e_idx = 0, len(scenes)

    if s_idx < 0 or e_idx < 0 or s_idx >= e_idx:
        raise EncoderError(f"scene_range empty start={s_idx} end={e_idx} total={len(scenes)}")
        
    logger.info("pipeline scenes=%s:%s total=%s", s_idx, e_idx, len(scenes))

    scene_indices = list(range(s_idx, min(e_idx, len(scenes))))
    strict_errors = bool(general_cfg.get("strict_errors", True))
    concurrent_scenes = int(general_cfg.get("concurrent_scenes") or 1)
    concurrent_scenes = max(1, concurrent_scenes)
    if strict_errors and concurrent_scenes > 1:
        logger.info("pipeline concurrency=1 reason=strict_errors requested=%s", concurrent_scenes)
        concurrent_scenes = 1

    if concurrent_scenes > 1 and len(scene_indices) > 1:
        logger.info("pipeline concurrency=%s", concurrent_scenes)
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
                try:
                    completed_parts[idx] = future.result()
                except Exception as exc:
                    for pending in futures:
                        pending.cancel()
                    raise EncoderError(f"scene={idx} failed: {exc}") from exc

        encoded_parts = [completed_parts[i] for i in scene_indices]
    else:
        encoded_parts = [
            process_scene(i, scenes[i], vid, cfg, out_dir, temp_dir, aspect_correction)
            for i in scene_indices
        ]

    # Final Merge
    valid_parts = [p for p in encoded_parts if p]
    if len(valid_parts) > 1:
        merged_ext = _extension(str(pipeline_cfg.get("scene_output_extension")))
        merged_output = out_dir / f"{vid.stem}{pipeline_cfg.get('merged_suffix')}{merged_ext}"
        utils.concat_videos(merged_output, valid_parts, cfg)
        logger.info("pipeline status=ok output=%s parts=%s", merged_output.name, len(valid_parts))
    elif len(valid_parts) == 1:
        logger.info("pipeline status=ok output=%s parts=1", valid_parts[0].name)
    else:
        raise EncoderError(f"pipeline no_outputs scenes={s_idx}:{e_idx}")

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
    if not cfg.get("input"):
        raise EncoderError("config input_missing hint=set_[general].input_or_pass_-i")

    input_path = Path(cfg["input"])
    if not input_path.exists():
        raise EncoderError(f"input missing path={input_path}")
    
    # Discovery: Identify all target files
    input_glob = str(cfg.get("pipeline", {}).get("input_glob"))
    files = [input_path] if input_path.is_file() else list(input_path.glob(input_glob))
    if not files:
        raise EncoderError(f"input no_files path={input_path} glob={input_glob}")
    
    # Execution Pipeline
    for f in files:
        run_video_pipeline(f, args, cfg)
            
if __name__ == "__main__":
    cli()
