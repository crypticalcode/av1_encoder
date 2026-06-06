import json
from pathlib import Path

from scenedetect import ContentDetector, SceneManager, open_video

from .logging_utils import get_logger

logger = get_logger(__name__)


def detect_scenes(video_path: Path, output_json: Path, threshold: float, show_progress: bool):
    logger.info("scene_detect status=analyze input=%s threshold=%s", video_path.name, threshold)
    
    # 1. Open Video
    # scenedetect.open_video returns a VideoAdapter with duration info
    video = open_video(str(video_path))
    
    # 2. Setup Manager & Detector
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=threshold))
    
    # 3. Detect
    # We suppress the internal progress bar to keep your terminal clean
    scene_manager.detect_scenes(video, show_progress=show_progress)
    
    # 4. Get Scenes (List of tuples: [(start_time, end_time), ...])
    scene_list = scene_manager.get_scene_list()
    
    # 5. Format for AV1an (The Fix)
    # Av1an (JSON mode) expects a LIST OF SEQUENCES: [[start, end], [start, end]]
    formatted_scenes = []

    if not scene_list:
        # Fallback: One big scene from 0 to end
        total_frames = video.duration.get_frames()
        formatted_scenes = [[0, total_frames]]
    else:
        # Convert Timecodes to Frame Integers
        formatted_scenes = [
            [start.get_frames(), end.get_frames()] 
            for start, end in scene_list
        ]

    # 6. Write JSON
    # indent=None creates a smaller file (optional, but cleaner for massive lists)
    with open(output_json, "w") as f:
        json.dump(formatted_scenes, f)

    logger.info("scene_detect status=ok scenes=%s output=%s", len(formatted_scenes), output_json.name)
