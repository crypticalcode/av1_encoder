from pathlib import Path
from typing import Any

template_path = Path(__file__).parent / "template.vpy"
with open(template_path, "r") as f:
    template = f.read()
    
def generate_vapoursynth_script(
    source_path: Path, 
    denoiser: str | None = None, 
    settings: dict[str, Any] | None = None, 
    trim: tuple[int, int] | None = None,
    aspect_correction: dict[str, int | bool] | None = None,
    deinterlacer: str | None = None,
    deinterlace_settings: dict[str, Any] | None = None,
) -> str:    
    
    safe_path = str(source_path).replace("\\", "/")
    index_path = source_path.with_suffix(source_path.suffix + ".lwi")
    safe_index = str(index_path).replace("\\", "/")
    
    # 1. Build Deinterlacer Logic (QTGMC)
    deinterlace_logic = ""
    if deinterlacer == "qtgmc":
        preset = deinterlace_settings.get("preset", "Slow") if deinterlace_settings else "Slow"
        tff = deinterlace_settings.get("tff", True) if deinterlace_settings else True
        fpsdivisor = deinterlace_settings.get("fpsdivisor", 1) if deinterlace_settings else 1
        
        deinterlace_logic = (
            f"clip = haf.QTGMC(clip, Preset='{preset}', TFF={tff}, FPSDivisor={fpsdivisor})\n"
        )

    # 2. Build Denoiser Logic
    denoise_logic = ""
    h, a, d, tr, thsad = 1.2, 2, 2, 2, 200
    if settings:
        h = settings.get("h", h)
        a = settings.get("a", a)
        d = settings.get("d", d)
        tr = settings.get("tr", tr)
        thsad = settings.get("thsad", thsad)

    if denoiser == "knlmeans":
        denoise_logic = (
            f'clip = core.knlm.KNLMeansCL(clip, a={a}, d={d}, h={h}, '
            f'channels="Y", device_type="gpu")'
        )
    elif denoiser == "smdegrain":
        pre_h = max(2.0, h * 1.5)
        denoise_logic = (
            f'pre = core.knlm.KNLMeansCL(clip, d=1, a=2, h={pre_h}, '
            f'channels="Y", device_type="gpu")\n'
            f'clip = haf.SMDegrain(clip, tr={tr}, thSAD={thsad}, '
            f'prefilter=pre, RefineMotion=True, contrasharp=True, plane=0)'
        )

    # 3. Build Aspect Logic
    aspect_logic = ""
    if aspect_correction and aspect_correction.get("needs_resize"):
        width = int(aspect_correction.get("width", 0))
        height = int(aspect_correction.get("height", 0))
        if width > 0 and height > 0:
            aspect_logic = (
                f"clip = core.resize.Spline36(clip, width={width}, height={height})\n"
                "clip = core.std.SetFrameProp(clip, prop=\"_SARNum\", intval=1)\n"
                "clip = core.std.SetFrameProp(clip, prop=\"_SARDen\", intval=1)"
            )

    # 4. Inject into template
    script_content = template.format(
        source_path=safe_path,
        cache_path=safe_index,
        deinterlace_logic=deinterlace_logic,
        denoiser_name=denoiser or "None",
        denoise_logic=denoise_logic,
        aspect_logic=aspect_logic,
    ).strip()
    
    if trim:
        start, end = trim
        script_content += f"\nclip = clip[{start}:{end}]"
        
    script_content += "\nclip.set_output()"

    return script_content