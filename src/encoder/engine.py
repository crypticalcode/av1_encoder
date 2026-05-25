from pathlib import Path
from typing import Dict, List, Optional

from .logging_utils import get_logger

LANG_TITLES = {
    "deu": "Deutsch", "ger": "Deutsch",
    "eng": "English", "jpn": "Japanese", 
    "fra": "Français", "ita": "Italiano"
}
logger = get_logger(__name__)

def build_audio_args(config: Dict, output_mode: str) -> str:
    audio_ops = []
    metadata_ops = []
    
    audio_cfg = config.get("audio", {})
    # CHANGE: Default to empty list if missing
    languages = audio_cfg.get("languages", []) 
    
    # Check if list is not empty (and not "all")
    if languages and "all" not in languages:
        audio_ops.append("-map -0:a")
        out_idx = 0
        
        # CHANGE: Iterate directly over the list, no .split() needed
        for lang_code in languages:
            audio_ops.append(f"-map 0:m:language:{lang_code}?")
            title = LANG_TITLES.get(lang_code, lang_code.capitalize())
            metadata_ops.append(f'-metadata:s:a:{out_idx} title="{title}"')
            out_idx += 1

    # 2. Output Mode Specifics
    if output_mode == "web":
        # Web: Opus, Stereo, Loudnorm
        audio_ops.append("-c:a libopus -b:a 128k")
        audio_ops.append('-af "aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11"')
    else:
        # Archive: Copy or specific codec
        codec = config.get("audio_codec", "copy")
        if codec == "copy":
            audio_ops.append("-c:a copy")
        else:
            audio_ops.append(f"-c:a {codec}")
            if config.get("audio_bitrate") and config["audio_bitrate"] != "0":
                audio_ops.append(f"-b:a {config['audio_bitrate']}")
            if config.get("audio_channels") and str(config["audio_channels"]) != "0":
                audio_ops.append(f"-ac {config['audio_channels']}")
            
            # Fix layout for Opus in MKV if needed
            audio_ops.append('-af "aformat=channel_layouts=7.1|5.1|stereo"')

    # Combine all parts
    return " ".join(audio_ops + metadata_ops) 

def build_misc_args(output_mode: str) -> str:
    """Handles subtitles and chapters based on mode."""
    if output_mode == "web":
        return "-sn -map_chapters -1" # No subs, no chapters
    return "-c:s copy -c:t copy" # Keep everything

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
    metric = video_cfg.get("method", "ssimulacra2") # Default to ssimulacra2 if TQ is on
    probe_slow = video_cfg.get("probe_slow", False)
    # 2. Base SVT Config
    #    Note: We do NOT set "crf" here by default anymore.
    svt_config = {
        "preset": "6", "tune": "0",
        "enable-variance-boost": "1", "enable-qm": "1", "qm-min": "0",
        "lookahead": "120", "color-range": "0"
    }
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
        logger.info("[Engine] Mode: Target Quality (%s=%s)", metric, target_quality)
    else:
        # FIXED CRF MODE
        # If user didn't specify a CRF in [video.params], set a default
        if "crf" not in svt_config:
            svt_config["crf"] = "45"
            logger.info("[Engine] Mode: Fixed CRF (Default: 45)")
        else:
            logger.info("[Engine] Mode: Fixed CRF (%s)", svt_config["crf"])

    # Generate SVT string
    svt_params_str = " ".join([f"--{k} {v}" for k, v in svt_config.items()])

    # 5. Extract General Settings
    gen_cfg = config.get("general", {})
    mode = gen_cfg.get("output_mode", "archive")
    workers = gen_cfg.get("workers")
    min_scene = gen_cfg.get("min_scene_len")

    # 6. Build Audio & Misc
    audio_arg = build_audio_args(config, mode)
    misc_arg = build_misc_args(mode)

    # 7. Construct Command
    cmd = [
        "av1an", "-i", str(proxy_script if proxy_script else input_file),
        "--encoder", "svt-av1", 
        "--tile-auto", "--chunk-order", "random",
        "-v", svt_params_str,
        "-a", f"{audio_arg} {misc_arg}",
        "-o", str(output_file),
        "-k", "--verbose"
    ]
    
    # Add Target Quality Flags
    if target_quality:
        cmd.extend(["--target-metric", str(metric)])         # e.g. ssimulacra2
        cmd.extend(["--target-quality", str(target_quality)]) # e.g. 80
        
        if probe_slow:
            cmd.extend(["--probe-video-params", "copy"])
            logger.info("[Engine] High Accuracy Mode: --probe-slow enabled")
            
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

    logger.debug("[Engine] Final Command: %s", " ".join(cmd))

    return cmd