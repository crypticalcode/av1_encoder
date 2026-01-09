from pathlib import Path
from typing import Any

template_path = Path(__file__).parent / "template.vpy"
with open(template_path, "r") as f:
    template = f.read()
    
def generate_vapoursynth_script(
    source_path: Path, 
    denoiser: str, 
    settings: dict[str, Any] | None = None, 
    trim: tuple[int, int] | None = None
) -> str:    
    
    safe_path = str(source_path).replace("\\", "/")
    
    index_path = source_path.with_suffix(source_path.suffix + ".lwi")
    safe_index = str(index_path).replace("\\", "/")
    
    # defaults
    h, a, d, tr, thsad = 1.2, 2, 2, 2, 200
    
    # CHANGE: Direct dictionary lookup instead of string parsing
    if settings:
        h = settings.get("h", h)
        a = settings.get("a", a)
        d = settings.get("d", d)
        tr = settings.get("tr", tr)
        thsad = settings.get("thsad", thsad)

    # 2. Build the specific denoiser logic block
    denoise_logic = ""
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

    # 3. Inject into the main template
    # .strip() removes the first newline for a cleaner file start
    script_content = template.format(
        source_path=safe_path,
        cache_path=safe_index,
        denoiser_name=denoiser,
        denoise_logic=denoise_logic
    ).strip()
    
    if trim:
        start, end = trim
        # VapourSynth slicing is [start:end]
        script_content += f"\nclip = clip[{start}:{end}]"
        
    script_content += "\nclip.set_output()"

    return script_content