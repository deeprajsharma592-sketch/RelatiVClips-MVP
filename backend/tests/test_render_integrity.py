from pathlib import Path

import pytest

from backend.pipeline import render_integrity
from backend.pipeline.render_integrity import RenderIntegrity, check_render


def _runner(returncode=0, stderr="", stdout="out_time_us=16000000\nout_time_us=40000000\n"):
    calls = []

    def run(cmd, timeout):
        calls.append(list(cmd))
        return returncode, stdout, stderr

    return run, calls


def _clip(tmp_path, size=1024) -> Path:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x" * size)
    return path


def test_clean_render_passes(tmp_path):
    run, calls = _runner(stderr="frame=  100 fps=0.0\n")
    report = check_render(str(_clip(tmp_path)), runner=run, ffmpeg="ffmpeg")
    assert report.ok, report.issues
    assert report.checked
    # black/freeze detection must be part of the single decode
    assert any("blackdetect" in part for part in calls[0])


def test_decode_error_reports_the_timestamp(tmp_path):
    stderr = "[h264 @ 0x1] error while decoding MB 12 3, bytestream -7\n"
    run, _ = _runner(returncode=1, stderr=stderr, stdout="out_time_us=32000000\n")
    report = check_render(str(_clip(tmp_path)), runner=run, ffmpeg="ffmpeg")
    assert not report.ok
    assert report.broken_at_s == pytest.approx(32.0, abs=0.05)
    assert "damaged frame" in report.summary()
    assert "32.0s" in report.summary()


def test_black_gap_is_flagged(tmp_path):
    stderr = "[blackdetect @ 0x1] black_start:12.0 black_end:15.5 black_duration:3.5\n"
    run, _ = _runner(stderr=stderr)
    report = check_render(str(_clip(tmp_path)), runner=run, ffmpeg="ffmpeg")
    assert not report.ok
    assert report.broken_at_s == pytest.approx(12.0)
    assert "black gap" in report.issues[0]


def test_short_black_fade_is_tolerated(tmp_path):
    stderr = "[blackdetect @ 0x1] black_start:0.4 black_end:0.9 black_duration:0.5\n"
    run, _ = _runner(stderr=stderr)
    assert check_render(str(_clip(tmp_path)), runner=run, ffmpeg="ffmpeg").ok


def test_frozen_frame_is_flagged(tmp_path):
    stderr = "[freezedetect @ 0x1] freeze_start: 29.8\n"
    run, _ = _runner(stderr=stderr)
    report = check_render(str(_clip(tmp_path)), runner=run, ffmpeg="ffmpeg")
    assert not report.ok
    assert report.broken_at_s == pytest.approx(29.8)
    assert "frozen frame" in report.issues[0]


def test_empty_file_is_broken(tmp_path):
    run, _ = _runner()
    report = check_render(str(_clip(tmp_path, size=0)), runner=run, ffmpeg="ffmpeg")
    assert not report.ok
    assert "empty file" in report.issues[0]


def test_missing_file_is_unchecked_not_broken(tmp_path):
    run, _ = _runner()
    report = check_render(str(tmp_path / "nope.mp4"), runner=run, ffmpeg="ffmpeg")
    assert report.ok and report.checked is False


def test_probe_fails_open_without_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setattr(render_integrity.shutil, "which", lambda _name: None)
    report = check_render(str(_clip(tmp_path)))
    assert report.ok and report.checked is False


def test_timeout_is_a_failure(tmp_path):
    def slow(cmd, timeout):
        raise render_integrity.subprocess.TimeoutExpired(cmd, timeout)

    report = check_render(str(_clip(tmp_path)), runner=slow, ffmpeg="ffmpeg")
    assert not report.ok
    assert "timeout" in report.issues[0]


def test_report_serializes_for_the_status_payload():
    payload = RenderIntegrity(False, ["frozen frame at 3.0s"], 3.0, 0).to_dict()
    assert payload["ok"] is False
    assert payload["broken_at_s"] == 3.0
    assert payload["issues"] == ["frozen frame at 3.0s"]
