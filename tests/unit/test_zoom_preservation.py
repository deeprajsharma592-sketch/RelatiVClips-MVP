"""Quality and timing checks for enlarged single-speaker shots."""
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from framing.s1_normalize import _can_copy_video, normalize_media
from framing.s9_render import enhance_portrait, warp_crop_affine


def test_detail_is_bounded_and_preserves_flat_regions_and_chroma():
    flat = np.full((220, 160, 3), (87, 110, 135), np.uint8)
    frame = flat.copy()
    frame[:, 80:] += 40
    frame = cv2.GaussianBlur(frame, (17, 17), 3)
    assert np.array_equal(enhance_portrait(frame.copy(), 1.0), frame)
    assert np.array_equal(enhance_portrait(flat.copy(), 2.0), flat)
    out = enhance_portrait(frame.copy(), 2.0)
    delta = out.astype(int) - frame
    assert 0 < np.abs(delta).max() <= 8
    assert np.all(delta[:, :, :1] == delta)
    assert int(out[90, 82, 0]) - int(out[90, 77, 0]) > int(frame[90, 82, 0]) - int(frame[90, 77, 0])
    assert np.array_equal(warp_crop_affine(frame, 0, 0, 160, 220, 160, 220, portrait=True), frame)


def test_copy_guard_rejects_hidden_variable_cadence_and_rotation(monkeypatch):
    stream = dict(nb_frames="4", codec_name="h264", pix_fmt="yuv420p", width=1920,
                  height=1080, duration="0.16", start_time="0", field_order="progressive")
    times = ["0.00", "0.12", "0.04", "0.08"]
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        [], 0, stdout="\n".join(times)))
    def allowed(**changes):
        return _can_copy_video(Path("example.mp4"), {**stream, **changes}, 25, "ffprobe")
    assert allowed()  # presentation order differs from decode order
    assert not allowed(side_data_list=[{"rotation": 90}])
    assert not allowed(height=719)
    assert not allowed(start_time="0.042")
    assert not allowed(pix_fmt="yuv420p10le")
    times[2] = "0.061"
    assert not allowed()


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
def test_normalization_preserves_pixels_and_respects_fps_ceiling(tmp_path, monkeypatch):
    monkeypatch.setenv("FFMPEG_ENCODER", "libx264")
    src = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1",
                    "-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
    result = normalize_media(src, tmp_path / "copy", {})
    assert result["video_stream_copied"]
    assert Path(result["audio_wav_path"]).exists()
    def checksum(path):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-f", "md5", "-"])
    assert checksum(src) == checksum(result["normalized_video_path"])
    converted = normalize_media(src, tmp_path / "converted", {"normalize": {"target_fps_max": 24}})
    assert not converted["video_stream_copied"]
    assert converted["fps"] == 24


def test_native_4k_close_crop_preserves_contrast_without_sharpening_full_frame():
    frame = np.full((256, 512, 3), 60, np.uint8)
    frame[:, 256:] = 130
    frame = cv2.GaussianBlur(frame, (17, 17), 3)
    crop = frame[:, 192:320]
    enhanced = warp_crop_affine(frame, 192, 0, 128, 256, 128, 256, portrait=True)
    assert 0 < cv2.absdiff(enhanced, crop).max() <= 8
    assert np.array_equal(frame, warp_crop_affine(frame, 0, 0, 512, 256, 512, 256, portrait=True))
