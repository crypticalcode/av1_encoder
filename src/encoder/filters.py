from importlib import resources
from pathlib import Path
from typing import Any


def _load_template() -> str:
    try:
        return resources.files(__package__).joinpath("template.vpy").read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "Missing package resource 'encoder/template.vpy'. Reinstall av1-encoder from the project root."
        ) from exc


def generate_vapoursynth_script(
    source_path: Path, 
    denoiser: str | None = None, 
    settings: dict[str, Any] | None = None, 
    trim: tuple[int, int] | None = None,
    aspect_correction: dict[str, int | bool] | None = None,
    deinterlacer: str | None = None,
    deinterlace_settings: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> str:    
    vs_cfg = (config or {}).get("vapoursynth", {})
    
    safe_path = str(source_path).replace("\\", "/")
    index_path = source_path.with_suffix(source_path.suffix + ".lwi")
    safe_index = str(index_path).replace("\\", "/")
    plugin_subdir = str(vs_cfg.get("plugin_subdir", "")).replace("/", '", "')
    source_logic = (
        "import os\n"
        f'plugin_dir = os.path.join(os.environ.get("{vs_cfg.get("plugin_env")}", ""), "{plugin_subdir}")\n'
        "def load_plugin(plugin_name):\n"
        "    plugin_path = os.path.join(plugin_dir, plugin_name)\n"
        "    if os.path.isfile(plugin_path):\n"
        "        try:\n"
        "            core.std.LoadPlugin(path=plugin_path)\n"
        "        except Exception:\n"
        "            pass\n"
        f'load_plugin("{vs_cfg.get("bestsource_plugin")}")\n'
        'if not hasattr(core, "bs"):\n'
        f'    load_plugin("{vs_cfg.get("ffms2_plugin")}")\n'
        'if not hasattr(core, "bs") and not hasattr(core, "ffms2"):\n'
        f'    load_plugin("{vs_cfg.get("lsmash_plugin")}")\n'
        'if hasattr(core, "bs"):\n'
        f'    clip = core.bs.VideoSource(source="{safe_path}")\n'
        'elif hasattr(core, "ffms2"):\n'
        f'    clip = core.ffms2.Source(source="{safe_path}", cachefile="{safe_index}.ffindex")\n'
        'elif hasattr(core, "lsmas"):\n'
        f'    clip = core.lsmas.LWLibavSource(source="{safe_path}", cachefile="{safe_index}")\n'
        "else:\n"
        '    raise RuntimeError("No VapourSynth source plugin found. '
        'Install L-SMASH-Works, FFMS2, or BestSource.")'
    )
    
    # 1. Build Deinterlacer Logic
    deinterlace_logic = ""
    if deinterlacer == "qtgmc":
        deinterlace_settings = deinterlace_settings or {}
        preset = deinterlace_settings.get("preset", "Slow")
        tff = deinterlace_settings.get("tff", True)
        fpsdivisor = deinterlace_settings.get("fpsdivisor", 1)
        
        deinterlace_logic = (
            'if haf is None or not hasattr(haf, "QTGMC"):\n'
            '    raise RuntimeError("QTGMC requested, but havsfunc.QTGMC is unavailable.")\n'
            f"clip = haf.QTGMC(clip, Preset='{preset}', TFF={tff}, FPSDivisor={fpsdivisor})\n"
        )
    elif deinterlacer == "bob":
        deinterlace_settings = deinterlace_settings or {}
        tff = deinterlace_settings.get("tff", True)
        fpsdivisor = int(deinterlace_settings.get("fpsdivisor", 1) or 1)
        deinterlace_logic = f"clip = core.resize.Bob(clip, tff={tff})\n"
        if fpsdivisor == 2:
            deinterlace_logic += "clip = clip[::2]\n"

    # 2. Build Denoiser Logic
    denoise_logic = ""
    settings = settings or {}
    h = settings.get("h")
    a = settings.get("a")
    d = settings.get("d")
    tr = settings.get("tr")
    thsad = settings.get("thsad")
    channels = settings.get("channels")
    device_type = settings.get("device_type")
    knlmeans_plugin = vs_cfg.get("knlmeans_plugin")
    denoiser_name = (denoiser or "none").lower()
    prefilter = str(settings.get("prefilter", "")).lower()
    qtgmc_prefilter = prefilter == "qtgmc" or bool(settings.get("qtgmc_prefilter"))
    qtgmc_strength = settings.get("qtgmc_ezdenoise", h if h is not None else 1.0)
    qtgmc_preset = settings.get("qtgmc_preset", "Slower")
    qtgmc_noise_preset = settings.get("qtgmc_noise_preset", "Slower")

    def qtgmc_denoise_step(output_var: str, input_var: str = "clip") -> str:
        return (
            'if haf is None or not hasattr(haf, "QTGMC"):\n'
            '    raise RuntimeError("QTGMC denoiser requested, but havsfunc.QTGMC is unavailable.")\n'
            f"{output_var} = haf.QTGMC({input_var}, Preset='{qtgmc_preset}', InputType=1, "
            f"EZDenoise={qtgmc_strength}, NoisePreset='{qtgmc_noise_preset}')"
        )

    if denoiser_name == "qtgmc":
        denoise_logic = qtgmc_denoise_step("clip")
    elif denoiser_name == "knlmeans":
        input_clip = "pre" if qtgmc_prefilter else "clip"
        prefilter_logic = f'{qtgmc_denoise_step("pre")}\n' if qtgmc_prefilter else ""
        denoise_logic = (
            prefilter_logic +
            f'load_plugin("{knlmeans_plugin}")\n'
            f'clip = core.knlm.KNLMeansCL({input_clip}, a={a}, d={d}, h={h}, '
            f'channels="{channels}", device_type="{device_type}")'
        )
    elif denoiser_name == "smdegrain":
        if qtgmc_prefilter:
            prefilter_logic = f'{qtgmc_denoise_step("pre")}\n'
        else:
            pre_h = max(settings.get("smdegrain_pre_h_min"), h * settings.get("smdegrain_pre_h_multiplier"))
            prefilter_logic = (
                f'load_plugin("{knlmeans_plugin}")\n'
                f'pre = core.knlm.KNLMeansCL(clip, d={settings.get("smdegrain_pre_d")}, '
                f'a={settings.get("smdegrain_pre_a")}, h={pre_h}, '
                f'channels="{channels}", device_type="{device_type}")\n'
            )
        denoise_logic = (
            prefilter_logic +
            f'clip = haf.SMDegrain(clip, tr={tr}, thSAD={thsad}, '
            f'prefilter=pre, RefineMotion={settings.get("refine_motion")}, '
            f'contrasharp={settings.get("contrasharp")}, plane={settings.get("plane")})'
        )

    # 3. Build Aspect Logic
    aspect_logic = ""
    if aspect_correction and aspect_correction.get("needs_resize"):
        width = int(aspect_correction.get("width", 0))
        height = int(aspect_correction.get("height", 0))
        if width > 0 and height > 0:
            resize_filter = vs_cfg.get("resize_filter")
            aspect_logic = (
                f"clip = core.resize.{resize_filter}(clip, width={width}, height={height})\n"
                "clip = core.std.SetFrameProp(clip, prop=\"_SARNum\", intval=1)\n"
                "clip = core.std.SetFrameProp(clip, prop=\"_SARDen\", intval=1)"
            )

    pipeline_steps = []
    if trim:
        start, end = trim
        pipeline_steps.append(f"clip = clip[{start}:{end}]")
    if deinterlace_logic:
        pipeline_steps.append(deinterlace_logic.rstrip())
    if denoise_logic:
        pipeline_steps.append(denoise_logic.rstrip())
    video_pipeline_logic = "\n".join(pipeline_steps)

    # 4. Inject into template
    script_content = _load_template().format(
        source_logic=source_logic,
        video_pipeline_logic=video_pipeline_logic,
        aspect_logic=aspect_logic,
    ).strip()

    return script_content
