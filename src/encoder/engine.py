from pathlib import Path
from typing import Any, Dict, List, Optional

from .logging_utils import get_logger

logger = get_logger(__name__)


def _enabled(value: Any) -> bool:
    return value not in (None, "", 0, "0", False)


def build_audio_args(config: Dict, output_mode: str) -> str:
    audio_ops = []
    metadata_ops = []
    
    audio_cfg = config.get("audio", {})
    languages = audio_cfg.get("languages", []) 
    lang_titles = audio_cfg.get("language_titles", {})
    
    if languages and "all" not in languages:
        audio_ops.append("-map -0:a")
        out_idx = 0
        
        for lang_code in languages:
            audio_ops.append(f"-map 0:m:language:{lang_code}?")
            title = lang_titles.get(lang_code, lang_code.capitalize())
            metadata_ops.append(f'-metadata:s:a:{out_idx} title="{title}"')
            out_idx += 1

    codec = audio_cfg.get("codec")
    if codec:
        audio_ops.append(f"-c:a {codec}")

    if codec != "copy":
        bitrate = audio_cfg.get("bitrate")
        channels = audio_cfg.get("channels")
        if _enabled(bitrate):
            audio_ops.append(f"-b:a {bitrate}")
        if _enabled(channels):
            audio_ops.append(f"-ac {channels}")

        audio_filters = []
        channel_layout = audio_cfg.get("channel_layout")
        if channel_layout:
            audio_filters.append(f"aformat=channel_layouts={channel_layout}")

        loudnorm = audio_cfg.get("loudnorm")
        if loudnorm:
            audio_filters.append(f"loudnorm={loudnorm}")

        if audio_cfg.get("force_layout_fix") and not channel_layout:
            layout_options = audio_cfg.get("layout_options")
            if layout_options:
                audio_filters.append(f"aformat=channel_layouts={layout_options}")

        if audio_filters:
            audio_ops.append(f'-af "{",".join(audio_filters)}"')

    return " ".join(audio_ops + metadata_ops) 


def build_misc_args(config: Dict, output_mode: str) -> str:
    """Handles subtitles and chapters based on mode."""
    mux_cfg = config.get("mux", {})
    misc_ops = []

    if mux_cfg.get("keep_subtitles"):
        misc_ops.append("-c:s copy")
    else:
        misc_ops.append("-sn")

    if not mux_cfg.get("keep_chapters"):
        misc_ops.append("-map_chapters -1")

    if mux_cfg.get("keep_attachments"):
        misc_ops.append("-c:t copy")
    else:
        misc_ops.append("-map -0:t")

    return " ".join(misc_ops)

def build_av1an_command(
    input_file: Path,
    output_file: Path,
    scene_file: Optional[Path],
    config: Dict,
    hdr_params: Dict,
    proxy_script: Optional[Path] = None
) -> List[str]:
    
    # Get Video Config
    video_cfg = config.get("video", {})
    
    # 1. Check for Target Quality Mode
    #    If 'target_quality' is set, we switch from Fixed CRF to Auto-Probing
    target_quality = video_cfg.get("target_quality")
    metric = video_cfg.get("method")
    probe_slow = video_cfg.get("probe_slow")
    # 2. Base SVT Config
    #    Note: We do NOT set "crf" here by default anymore.
    svt_config = {}
    svt_config.update(hdr_params)
    
    # 3. Merge User Params from [video.params]
    if "params" in video_cfg:
        svt_config.update(video_cfg["params"])
    elif video_cfg.get("params_string"):
        for pair in video_cfg["params_string"].replace(',', ':').split(':'):
            if '=' in pair:
                k, v = pair.split('=')
                svt_config[k.strip()] = v.strip()

    # 4. Rate Control Logic
    if target_quality:
        # TARGET QUALITY MODE
        # We must REMOVE 'crf' from SVT args so Av1an can control it.
        svt_config.pop("crf", None)
        logger.info("encode mode=target_quality metric=%s target=%s", metric, target_quality)
    else:
        # FIXED CRF MODE
        logger.info("encode mode=fixed_crf crf=%s", svt_config.get("crf"))

    # Generate SVT string
    svt_params_str = " ".join([f"--{k} {v}" for k, v in svt_config.items()])

    # 5. Extract General Settings
    gen_cfg = config.get("general", {})
    mode = gen_cfg.get("output_mode")
    workers = gen_cfg.get("workers")
    min_scene = gen_cfg.get("min_scene_len")

    # 6. Build Audio & Misc
    audio_arg = build_audio_args(config, mode)
    misc_arg = build_misc_args(config, mode)

    # 7. Construct Command
    av1an_cfg = config.get("tools", {}).get("av1an", {})
    cmd = [
        av1an_cfg.get("executable"), "-i", str(proxy_script if proxy_script else input_file),
        "--encoder", str(av1an_cfg.get("encoder")),
        "-v", svt_params_str,
        "-a", f"{audio_arg} {misc_arg}",
        "-o", str(output_file),
    ]

    if av1an_cfg.get("tile_auto"):
        cmd.append("--tile-auto")

    chunk_method = av1an_cfg.get("chunk_method")
    if chunk_method:
        cmd.extend(["--chunk-method", str(chunk_method)])

    split_method = av1an_cfg.get("split_method")
    if split_method:
        cmd.extend(["--split-method", str(split_method)])

    extra_split = av1an_cfg.get("extra_split")
    if extra_split is not None:
        cmd.extend(["-x", str(extra_split)])

    chunk_order = av1an_cfg.get("chunk_order")
    if chunk_order:
        cmd.extend(["--chunk-order", str(chunk_order)])

    if av1an_cfg.get("keep"):
        cmd.append("-k")

    if av1an_cfg.get("verbose"):
        cmd.append("--verbose")
    
    # Add Target Quality Flags
    if target_quality:
        cmd.extend(["--target-metric", str(metric)])         # e.g. ssimulacra2
        cmd.extend(["--target-quality", str(target_quality)]) # e.g. 80
        
        if probe_slow:
            cmd.extend(["--probe-video-params", str(av1an_cfg.get("probe_video_params"))])
            logger.info("encode probe_slow=true")
            
        # Optional: Set probe limits if not defined (prevents extremely slow/fast encodes)
        # cmd.extend(["--min-q", "20", "--max-q", "60"]) 

    if scene_file and scene_file.exists():
        cmd.extend(["--scenes", str(scene_file)])
        
    if proxy_script:
         cmd.extend(["--proxy", str(input_file)])

    # Photon Noise
    p_noise = video_cfg.get("photon_noise")
    if p_noise and int(p_noise) > 0:
        cmd.extend(["--photon-noise", str(p_noise)])

    # Workers & Min Scene
    if workers is not None and int(workers) > 0:
        cmd.extend(["-w", str(workers)])

    if min_scene is not None and int(min_scene) > 0:
        cmd.extend(["--min-scene-len", str(min_scene)])

    logger.debug("encode argv=%s", " ".join(cmd))

    return cmd
