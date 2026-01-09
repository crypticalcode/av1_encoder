from pathlib import Path

from encoder import engine, filters


def test_vapoursynth_script_generation():
    script = filters.generate_vapoursynth_script(Path("video.mkv"), "knlmeans")
    assert "import vapoursynth" in script
    assert "core.knlm.KNLMeansCL" in script
    assert 'source="video.mkv"' in script

# Update this test function
def test_av1an_command_structure(tmp_path):
    # 1. Create a real temporary file so .exists() returns True
    scene_file = tmp_path / "scenes.json"
    scene_file.touch() 
    
    fake_cfg = {
        "output_mode": "web", 
        "audio_languages": "eng"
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