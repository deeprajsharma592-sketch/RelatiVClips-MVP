"""CTA outro join: geometry, audio and cross-device replacement regressions.

Production failures these pin down:
  * ``code: -22 (Invalid argument)`` from a filtergraph that assumed ``[0:a]``
    existed when the rendered clip had no audio stream.
  * ``rc=234`` when the joined clip replaced the source clip and the caller's
    audio was 44.1 kHz mono while the CTA was 48 kHz stereo.
  * ``os.replace`` raising ``EXDEV`` when TEMP_DIR and OUTPUTS_DIR live on
    different mounts (docker volume / tmpfs).
"""
import errno
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.pipeline import renderer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(
    not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not available"
)


def test_cta_join_accepts_matching_stream_durations(monkeypatch):
    monkeypatch.setattr(
        renderer,
        "_media_profile",
        lambda _path: {"duration": 36.6, "video_duration": 36.6, "audio_duration": 36.62},
    )
    assert renderer._cta_join_matches("joined.mp4", 36.6)


def test_cta_join_rejects_frozen_video_gap(monkeypatch):
    # Observed on a real 32.6s clip + 4s CTA: the concat copy kept video at
    # 58.16s while audio stopped at 36.62s, freezing the final frame in the gap.
    monkeypatch.setattr(
        renderer,
        "_media_profile",
        lambda _path: {"duration": 58.16, "video_duration": 58.16, "audio_duration": 36.62},
    )
    assert not renderer._cta_join_matches("joined.mp4", 36.6)


def test_build_ffmpeg_command_pins_output_duration(monkeypatch):
    import cv2

    class _Capture:
        def get(self, prop):
            return 25.0 if prop == cv2.CAP_PROP_FPS else 0

        def release(self):
            return None

    monkeypatch.setattr("cv2.VideoCapture", lambda _path: _Capture())
    cmd = renderer.build_ffmpeg_command("input.mp4", "output.mp4", 10.0, 42.6, 0)
    assert "-t" in cmd
    assert cmd[cmd.index("-t") + 1] == "32.600"
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=25" in vf


# --------------------------------------------------------------------------
# CTA join helpers
# --------------------------------------------------------------------------

def test_cta_visual_filter_uses_the_rendered_clip_geometry():
    graph = renderer._thumbnail_cta_visual_filter(1.0, "/tmp/font.ttf", width=720, height=1280)
    # The CTA is composited on the clip's raster, not the global 1080x1920.
    assert "scale=720:1280:force_original_aspect_ratio=increase" in graph
    assert "crop=720:1280" in graph
    assert "setsar=1,format=yuv420p" in graph
    # Defaults keep the historical 1080x1920 composition.
    default_graph = renderer._thumbnail_cta_visual_filter(1.0, "/tmp/font.ttf")
    assert (
        f"scale={renderer.CROP_WIDTH}:{renderer.CROP_HEIGHT}:"
        "force_original_aspect_ratio=increase" in default_graph
    )


@needs_ffmpeg
def test_media_profile_reports_geometry_and_missing_audio(tmp_path):
    clip = tmp_path / "clip.mp4"
    _make_video(clip, width=1080, height=1920, fps=30, pix_fmt="yuv420p", audio=None)

    silent = renderer._media_profile(clip)
    assert silent["probe_ok"] is True
    assert (silent["width"], silent["height"]) == (1080, 1920)
    assert silent["has_audio"] is False
    assert silent["sar"] == "1:1"
    assert silent["pix_fmt"] == "yuv420p"

    with_audio = tmp_path / "with_audio.mp4"
    _make_video(with_audio, width=1440, height=1080, fps=24, pix_fmt="yuv444p",
                sar="4:3", audio=(44100, 1))
    profiled = renderer._media_profile(with_audio)
    assert profiled["has_audio"] is True
    assert (profiled["width"], profiled["height"]) == (1440, 1080)
    assert profiled["audio_rate"] == 44100
    assert profiled["channels"] == 1
    assert profiled["sar"] == "4:3"
    assert profiled["pix_fmt"] == "yuv444p"
    assert profiled["fps"] == pytest.approx(24.0)


@needs_ffmpeg
def test_cta_join_synthesises_audio_when_the_clip_has_none(monkeypatch, tmp_path):
    output = tmp_path / "outputs" / "clip.mp4"
    source = tmp_path / "source.mp4"
    output.parent.mkdir()
    # ``yuv444p`` also forces the normalising re-encode, so the no-audio branch
    # of the fallback graph is the one under test.
    _make_video(output, width=1080, height=1920, fps=30, pix_fmt="yuv444p", audio=None)
    _make_video(source, width=640, height=360, fps=30, audio=(44100, 1))
    _install_cta_stubs(monkeypatch, tmp_path)

    assert renderer._append_thumbnail_cta(
        output_path=output,
        source_path=source,
        source_audio_start_s=0.0,
        video_id="vid",
        task_id="noaudio",
        clip_index=1,
        duration_s=1.0,
    )

    joined = _probe(output)
    assert joined["has_audio"] is True
    assert joined["audio_rate"] == "48000"
    assert joined["channels"] == 2
    assert (joined["width"], joined["height"]) == (1080, 1920)
    assert joined["sar"] == "1:1"
    assert joined["pix_fmt"] in {"yuv420p", "yuvj420p"}
    assert joined["duration"] == pytest.approx(3.0, abs=0.2)


@needs_ffmpeg
def test_cta_join_normalises_sar_pixel_format_and_fps(monkeypatch, tmp_path):
    output = tmp_path / "outputs" / "clip.mp4"
    source = tmp_path / "source.mp4"
    output.parent.mkdir()
    _make_video(output, width=1440, height=1080, fps=24, pix_fmt="yuv444p",
                sar="4:3", audio=(48000, 2))
    _make_video(source, width=1280, height=720, fps=24, audio=(48000, 2))
    _install_cta_stubs(monkeypatch, tmp_path)

    assert renderer._append_thumbnail_cta(
        output_path=output,
        source_path=source,
        source_audio_start_s=0.0,
        video_id="vid",
        task_id="mismatched",
        clip_index=2,
        duration_s=1.0,
    )

    joined = _probe(output)
    assert joined["sar"] == "1:1"
    assert joined["pix_fmt"] in {"yuv420p", "yuvj420p"}
    assert (joined["width"], joined["height"]) == (1440, 1080)
    assert joined["fps"] == pytest.approx(24.0, abs=0.5)
    assert joined["has_audio"] is True
    assert joined["duration"] == pytest.approx(3.0, abs=0.2)


@needs_ffmpeg
def test_cta_join_normalises_44100_mono_audio_to_48k_stereo(monkeypatch, tmp_path):
    output = tmp_path / "outputs" / "clip.mp4"
    source = tmp_path / "source.mp4"
    output.parent.mkdir()
    _make_video(output, width=1080, height=1920, fps=30, pix_fmt="yuv420p",
                audio=(44100, 1))
    _make_video(source, width=640, height=360, fps=30, audio=(44100, 1))
    _install_cta_stubs(monkeypatch, tmp_path)

    assert renderer._append_thumbnail_cta(
        output_path=output,
        source_path=source,
        source_audio_start_s=0.0,
        video_id="vid",
        task_id="rate",
        clip_index=3,
        duration_s=1.0,
    )

    joined = _probe(output)
    assert joined["audio_rate"] == "48000"
    assert joined["channels"] == 2
    assert (joined["width"], joined["height"]) == (1080, 1920)
    assert joined["sar"] == "1:1"
    assert joined["duration"] == pytest.approx(3.0, abs=0.2)


# --------------------------------------------------------------------------
# Cross-device replacement
# --------------------------------------------------------------------------

def test_replace_file_falls_back_to_sibling_copy_on_exdev(monkeypatch, tmp_path):
    temp_dir = tmp_path / "temp"
    outputs_dir = tmp_path / "outputs"
    temp_dir.mkdir()
    outputs_dir.mkdir()
    src = temp_dir / "joined.mp4"
    src.write_bytes(b"joined" * 2048)
    dst = outputs_dir / "clip.mp4"
    dst.write_bytes(b"old")

    real_replace = os.replace
    calls = []

    def _fake_replace(first, second):
        first, second = Path(first), Path(second)
        calls.append((first, second))
        if len(calls) == 1:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_replace(first, second)

    monkeypatch.setattr(
        renderer, "os", SimpleNamespace(replace=_fake_replace, getpid=os.getpid)
    )

    renderer._replace_file(src, dst)

    assert len(calls) == 2
    # The staged copy lives beside the destination, so the retry is atomic.
    staged = calls[1][0]
    assert staged.parent == dst.parent
    assert staged.name.startswith(f".{dst.name}.")
    assert dst.read_bytes() == b"joined" * 2048
    assert not src.exists()
    assert not staged.exists()


def test_replace_file_reraises_other_os_errors(monkeypatch, tmp_path):
    src = tmp_path / "joined.mp4"
    src.write_bytes(b"payload")
    dst = tmp_path / "clip.mp4"

    def _denied(_first, _second):
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(
        renderer, "os", SimpleNamespace(replace=_denied, getpid=os.getpid)
    )

    with pytest.raises(OSError):
        renderer._replace_file(src, dst)
    assert src.exists()
    assert not dst.exists()


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

def _make_video(
    path: Path,
    *,
    width: int,
    height: int,
    fps: int = 30,
    pix_fmt: str = "yuv420p",
    sar: str = "1:1",
    audio: tuple[int, int] | None = None,
    duration: float = 2.0,
) -> None:
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=navy:s={width}x{height}:r={fps}:d={duration}",
    ]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}:sample_rate={audio[0]}"]
    cmd += [
        "-map", "0:v:0",
        "-vf", f"setsar={sar.replace(':', '/')}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt,
    ]
    if audio:
        cmd += [
            "-map", "1:a:0",
            "-c:a", "aac", "-ar", str(audio[0]), "-ac", str(audio[1]),
        ]
    cmd += [str(path)]
    subprocess.run(cmd, check=True)


def _install_cta_stubs(monkeypatch, tmp_path: Path) -> Path:
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(renderer, "TEMP_DIR", temp_dir)

    # Local ffmpeg builds without libfreetype have no ``drawtext``; keep the
    # graph contract (a ``[0:v]...->[v]`` chain on the target raster) and leave
    # the real composition to ``test_thumbnail_cta``.
    def _text_free_cta_filter(
        duration_s: float,
        escaped_font: str,
        width: int = renderer.CROP_WIDTH,
        height: int = renderer.CROP_HEIGHT,
    ) -> str:
        return (
            f"[0:v]scale={int(width)}:{int(height)}:force_original_aspect_ratio=increase,"
            f"crop={int(width)}:{int(height)},setsar=1,"
            f"fade=t=in:st=0:d=0.2,format=yuv420p[v]"
        )

    monkeypatch.setattr(renderer, "_thumbnail_cta_visual_filter", _text_free_cta_filter)

    thumbnail = tmp_path / "thumbnail.jpg"
    subprocess.run(
        [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=orange:s=1280x720:d=1",
            "-frames:v", "1", str(thumbnail),
        ],
        check=True,
    )
    monkeypatch.setattr(
        renderer, "_fetch_youtube_thumbnail", lambda _video_id, _task_id: str(thumbnail)
    )
    return thumbnail


def _probe(path: Path) -> dict:
    result = subprocess.run(
        [
            FFPROBE, "-v", "error",
            "-show_entries",
            (
                "format=duration:stream=codec_type,width,height,avg_frame_rate,"
                "sample_aspect_ratio,pix_fmt,sample_rate,channels"
            ),
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    import json

    payload = json.loads(result.stdout)
    streams = payload["streams"]
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    numerator, denominator = str(video.get("avg_frame_rate") or "0/1").split("/", 1)
    return {
        "has_audio": bool(audio),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "sar": str(video.get("sample_aspect_ratio") or ""),
        "pix_fmt": str(video.get("pix_fmt") or ""),
        "fps": float(numerator) / max(float(denominator), 1.0),
        "audio_rate": str(audio.get("sample_rate") or ""),
        "channels": int(audio.get("channels") or 0),
        "duration": float(payload["format"]["duration"]),
    }
