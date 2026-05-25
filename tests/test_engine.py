from pathlib import Path

from encoder import engine, filters


def test_vapoursynth_script_generation():
    script = filters.generate_vapoursynth_script(Path("video.mkv"), "knlmeans")
    assert "import vapoursynth" in script
    assert "core.knlm.KNLMeansCL" in script
    assert 'source="video.mkv"' in script


def test_vapoursynth_script_aspect_correction_block():
    script = filters.generate_vapoursynth_script(
        Path("video.mkv"),
        "none",
        aspect_correction={"needs_resize": True, "width": 1440, "height": 1080},
    )

    assert "core.resize.Spline36(clip, width=1440, height=1080)" in script
    assert 'prop="_SARNum", intval=1' in script
    assert 'prop="_SARDen", intval=1' in script

# Update this test function
def test_av1an_command_structure(tmp_path):
    # 1. Create a real temporary file so .exists() returns True
    scene_file = tmp_path / "scenes.json"
    scene_file.touch() 
    
    fake_cfg = {
        "general": {"output_mode": "web"},
        "audio": {"languages": ["eng"]},
    }
    fake_hdr = {"color-primaries": "bt2020"}
    
    cmd = engine.build_av1an_command(
        Path("in.mkv"), 
        Path("out.webm"), 
        scene_file,  # Pass the temp file path
        fake_cfg, 
        fake_hdr
    )
    
    cmd_str = " ".join(cmd)
    
    # Assert specific flags exist
    assert "--color-primaries bt2020" in cmd_str
    assert "-c:a libopus" in cmd_str 
    # Check for the dynamic temp path
    assert f"--scenes {str(scene_file)}" in cmd_str