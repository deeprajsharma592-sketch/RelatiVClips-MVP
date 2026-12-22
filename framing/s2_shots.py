"""
RelatiV Dynamic Framing: Stage S2 - Shot Boundary Detection.
Uses PySceneDetect ContentDetector to detect shot boundaries.
Outputs shots.json to workdir.
"""

from pathlib import Path
from typing import List, Dict, Any
import json
import numpy as np

try:
    import scenedetect
    from scenedetect import open_video, SceneManager, ContentDetector
    SCENEDETECT_AVAILABLE = True
except ImportError:
    SCENEDETECT_AVAILABLE = False

from .config import compute_config_hash, get_library_versions


def _opening_wipe(samples, fps, min_frames):
    """Find a vertical wipe into a slide that evades adjacent-frame cut scores.

    A moving, full-width flat band must replace an initially textured image
    and settle on a light slide. Ignore letterboxing, fades and single flashes.
    """
    if not samples or fps < 10:
        return None
    gray = np.stack(samples).astype(np.float32)
    flat = gray.std(axis=2) < 5
    if np.median(flat[:min_frames].mean(axis=1)) > .15:
        return None
    slide = (flat.mean(axis=1) >= .90) & (gray.mean(axis=(1, 2)) >= 150)
    hold = max(3, round(fps * .20))
    for rows in (flat, flat[:, ::-1]):
        # A moving seam or a small bullet can interrupt a few rows.
        # Count flat rows up to the fourth textured row from this edge.
        coverage = (rows & (np.cumsum(~rows, axis=1) <= 3)).mean(axis=1)
        for i in range(max(min_frames, round(.8 * fps)), len(rows) - hold):
            if not .15 <= coverage[i] <= .45:
                continue
            if coverage[i-1] >= .15 or flat[i].mean() > coverage[i] + .15:
                continue
            # Require a partial wipe on multiple frames before the slide.
            stop = min(len(rows) - hold + 1, i + round(.6 * fps) + 1)
            for j in range(i + 2, stop):
                if coverage[j] < .80:
                    continue
                if (np.all(np.diff(coverage[i:j+1]) >= -.05)
                        and np.any((coverage[i+1:j] >= .45) & (coverage[i+1:j] < .80))
                        and slide[j:j+hold].all()):
                    # Keep the outgoing subject framed until the wipe covers
                    # most of the image, before the slide content appears.
                    return next(k for k in range(i, j + 1) if coverage[k] >= .80)
                if coverage[j] > .95:
                    break
    return None


def _split_opening_wipe(shots, samples, fps, min_frames):
    if not shots or not samples:
        return shots
    cut = _opening_wipe(samples, fps, min_frames)
    if cut is None or shots[0]["end_frame"] - cut < min_frames:
        return shots
    boundary = round(cut / float(fps), 4)
    first = dict(shots[0], end_frame=cut, end_s=boundary)
    following = dict(shots[0], start_frame=cut, start_s=boundary)
    return [dict(shot, shot_id=i) for i, shot in enumerate([first, following, *shots[1:]])]


def detect_shots(
    norm_video_path: Path,
    workdir: Path,
    config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Detects scene/shot boundaries using PySceneDetect ContentDetector.
    Writes shots.json to workdir and returns the list of shots.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    shots_cfg = config.get("shots", {})
    threshold = float(shots_cfg.get("threshold", 27.0))
    min_scene_len_s = float(shots_cfg.get("min_scene_len_s", 0.5))

    import cv2

    shots_data = []
    samples = []
    probe_seconds = float(config.get("layout", {}).get("min_hold_s", 2)) + .8

    def sample(frame):
        small = cv2.resize(frame, (80, 48), interpolation=cv2.INTER_LINEAR)
        samples.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))

    if not SCENEDETECT_AVAILABLE:
        cap = cv2.VideoCapture(str(norm_video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        total_seconds = total_frames / fps if fps > 0 else 0.0
        # The slim GPU image has OpenCV only. Bound the extra decode to
        # the opening instead of scanning the whole clip for transitions.
        try:
            for _ in range(min(240, round(probe_seconds * fps))):
                ok, frame = cap.read()
                if not ok:
                    break
                sample(frame)
        finally:
            cap.release()
        shots_data.append({
            "shot_id": 0,
            "start_s": 0.0,
            "end_s": round(total_seconds, 4),
            "start_frame": 0,
            "end_frame": total_frames
        })
    else:
        video = open_video(str(norm_video_path))
        fps = video.frame_rate
        total_frames = video.duration.get_frames()
        total_seconds = float(video.duration.get_seconds())

        min_scene_frames = max(1, int(round(min_scene_len_s * fps)))

        # Reuse PySceneDetect's existing decode. Only the opening needs the
        # extra check because a short hook can be absorbed into a long slide.
        max_samples = min(240, round(probe_seconds * fps))

        class OpeningDetector(ContentDetector):
            def process_frame(self, *args, **kwargs):
                # 0.6 passes frame_num, 0.7 passes a FrameTimecode.
                frame_img = args[1] if len(args) > 1 else kwargs.get("frame_img")
                if frame_img is not None and len(samples) < max_samples:
                    sample(frame_img)
                return super().process_frame(*args, **kwargs)

        scene_manager = SceneManager()
        scene_manager.add_detector(
            OpeningDetector(threshold=threshold, min_scene_len=min_scene_frames)
        )

        scene_manager.detect_scenes(video=video)
        scene_list = scene_manager.get_scene_list()

        if not scene_list:
            shots_data.append({
                "shot_id": 0,
                "start_s": 0.0,
                "end_s": round(total_seconds, 4),
                "start_frame": 0,
                "end_frame": total_frames
            })
        else:
            for idx, (start_time, end_time) in enumerate(scene_list):
                shots_data.append({
                    "shot_id": idx,
                    "start_s": round(float(start_time.get_seconds()), 4),
                    "end_s": round(float(end_time.get_seconds()), 4),
                    "start_frame": start_time.get_frames(),
                    "end_frame": end_time.get_frames()
                })

    shots_data = _split_opening_wipe(shots_data, samples, fps, max(1, round(min_scene_len_s * fps)))

    output_payload = {
        "_meta": {
            "config_hash": compute_config_hash(config),
            "versions": get_library_versions(),
        },
        "shots": shots_data
    }

    out_file = workdir / "shots.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output_payload, f, indent=2)

    return shots_data
