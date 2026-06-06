import vapoursynth as vs

core = vs.core

try:
    import havsfunc as haf
except ImportError:
    haf = None

{source_logic}

{video_pipeline_logic}

{aspect_logic}

clip.set_output()
