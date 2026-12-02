"""End-to-end checks for the offline QA gate and DOM anti-slop lint.

The fixtures are synthetic 9:16 MP4s made with ffmpeg's lavfi sources. No
Pillow, no `bun`, no text filter, and no Chrome are required for the core
suite; the CDP path is optional and is covered by a static-mode assertion.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
GATE = ROOT / "scripts" / "qa_style_gate.py"
LINT = ROOT / "scripts" / "qa_dom_lint.mjs"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="ffmpeg/ffprobe are needed to build the synthetic fixtures",
)


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _ffmpeg(*args: str) -> None:
    result = _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args])
    assert result.returncode == 0, result.stderr


def _encode(source: str, target: Path, audio: str | None = None) -> None:
    cmd = ["-f", "lavfi", "-i", source]
    if audio:
        cmd += ["-f", "lavfi", "-i", audio]
    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(target)]
    _ffmpeg(*cmd)


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    directory = tmp_path_factory.mktemp("qa_media")
    valid = directory / "valid.mp4"
    black = directory / "black_silent.mp4"
    frozen = directory / "frozen.mp4"
    square = directory / "square.mp4"

    _encode(
        "testsrc2=size=360x640:rate=30:duration=2",
        valid,
        "sine=frequency=440:sample_rate=48000:duration=2",
    )
    _encode(
        "color=c=black:size=360x640:rate=30:duration=1.5",
        black,
        "anullsrc=r=48000:cl=stereo",
    )
    _encode("testsrc2=size=360x360:rate=30:duration=1.5", square)

    still = directory / "still.png"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=360x640:rate=30",
        "-frames:v",
        "1",
        str(still),
    )
    _ffmpeg(
        "-loop",
        "1",
        "-i",
        str(still),
        "-t",
        "2",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(frozen),
    )
    return {"valid": valid, "black": black, "frozen": frozen, "square": square}


def _gate(mp4: Path, out: Path, *extra: str) -> tuple[int, dict, subprocess.CompletedProcess[str]]:
    result = _run(
        [PYTHON, str(GATE), str(mp4), "--out", str(out), *extra],
        timeout=180,
    )
    report_path = out / "qa_report.json"
    assert report_path.is_file(), result.stderr
    report = json.loads(report_path.read_text())
    return result.returncode, report, result


def _failed(report: dict) -> set[str]:
    return {
        check["id"]
        for check in report.get("checks", [])
        if str(check.get("status", "")).upper() == "FAIL"
    }


def _edit(captions: list[dict], duration: float = 2.0, heroes: list[dict] | None = None) -> dict:
    return {
        "clip_id": "qa-fixture",
        "fps": 30,
        "size": [1080, 1920],
        "duration": duration,
        "style": None,
        "captions": captions,
        "hero_text": heroes or [],
        "fx": [],
        "sfx": [],
    }


def _caption(t0: float, t1: float, words: list[str], style: str = "hormozi") -> dict:
    step = (t1 - t0) / max(1, len(words))
    return {
        "t0": t0,
        "t1": t1,
        "words": [
            {"w": word, "t0": round(t0 + index * step, 3), "t1": round(t0 + (index + 1) * step, 3)}
            for index, word in enumerate(words)
        ],
        "emphasis": [0],
        "anim": "pop",
        "style": style,
    }


# --------------------------------------------------------------------------- #
# video gate
# --------------------------------------------------------------------------- #


def test_valid_portrait_clip_passes_with_contact_sheet(media, tmp_path):
    out = tmp_path / "qa"
    code, report, result = _gate(media["valid"], out)
    assert code == 0, result.stdout + result.stderr
    assert report["passed"] is True
    assert report["status"] == "PASS"
    assert report["probe"]["video"]["width"] == 360
    assert report["probe"]["video"]["height"] == 640
    assert report["frame_health"]["nonblack_ratio"] >= 0.9
    assert report["frame_health"]["frozen"] is False
    assert report["audio_levels"]["mean_db"] is not None

    sheet = out / "contact_sheet.png"
    assert sheet.is_file()
    assert sheet.stat().st_size > 1_000
    assert report["sampling"]["contact_sheet"] == str(sheet.resolve())
    # Labels are drawn by OpenCV; the local ffmpeg has no text filter.
    assert "drawtext" not in GATE.read_text()


@pytest.mark.parametrize("kind", ["black", "frozen"])
def test_black_and_frozen_renders_fail(media, tmp_path, kind):
    out = tmp_path / kind
    code, report, result = _gate(media[kind], out)
    assert code == 1, result.stdout + result.stderr
    assert report["passed"] is False
    failed = _failed(report)
    if kind == "black":
        assert "G0_content" in failed
        assert "G0_motion" in failed
        assert "G0_audio" in failed  # anullsrc is a silent track
    else:
        assert "G0_motion" in failed
    # Evidence still gets written on failure.
    assert (out / "contact_sheet.png").is_file()


def test_square_clip_fails_portrait_aspect(media, tmp_path):
    code, report, _ = _gate(media["square"], tmp_path / "square")
    assert code == 1
    assert "G1_aspect" in _failed(report)


def test_edit_json_timing_and_safe_zone(media, tmp_path):
    good = _edit(
        [
            _caption(0.2, 1.0, ["BUILD", "IT"]),
            _caption(1.1, 1.9, ["SCALE", "IT"]),
        ],
        duration=2.0,
        heroes=[
            {
                "t0": 0.3,
                "t1": 0.9,
                "word": "BUILD",
                "anim": "slam_scale",
                "color_idx": 0,
                "x_pct": 50,
                "y_pct": 35,
                "width_pct": 90,
            }
        ],
    )
    good_path = tmp_path / "good_edit.json"
    good_path.write_text(json.dumps(good))
    code, report, result = _gate(media["valid"], tmp_path / "good", "--edit-json", str(good_path))
    assert code == 0, result.stdout + result.stderr
    assert "E2" not in _failed(report)
    assert "E7" not in _failed(report)
    assert any(check["id"] == "E6" and check["status"] == "WARN" for check in report["checks"])

    bad = _edit(
        [
            _caption(0.2, 1.5, ["FIRST"]),
            _caption(1.2, 2.8, ["OVERLAP", "PAST"]),
        ],
        duration=2.0,
    )
    bad_path = tmp_path / "bad_edit.json"
    bad_path.write_text(json.dumps(bad))
    code, report, _ = _gate(media["valid"], tmp_path / "bad", "--edit-json", str(bad_path))
    assert code == 1
    assert {"E2", "E3"} <= _failed(report)


# --------------------------------------------------------------------------- #
# DOM lint
# --------------------------------------------------------------------------- #

VALID_HTML = """<!doctype html>
<html><head><style>
body { margin: 0; background: #000; }
.hf-cap { position: absolute; left: 65px; right: 65px; top: 1190px; }
.hf-cap-inner { font-size: 104px; letter-spacing: -0.01em; text-transform: uppercase; }
</style></head>
<body>
<div id="root" data-composition-id="main" data-duration="5"
     data-width="1080" data-height="1920" data-fps="30">
  <div id="stage">
    <div class="hf-cap"><div class="hf-cap-inner"><span>HELLO</span> <span>WORLD</span></div></div>
  </div>
</div>
<script src="assets/vendor/gsap.min.js"></script>
<script>window.__duration = 5;</script>
</body></html>
"""

BROKEN_HTML = """<!doctype html>
<html><head><style>
body { margin: 0; background: #000; font-family: Inter, sans-serif; }
.corner-label { position: absolute; top: 24px; left: 24px; font-size: 12px; color: #a1a1aa; }
.chapter { font-size: 14px; }
.progress-bar { position: absolute; left: 0; bottom: 30px; height: 4px; width: 40%; background: #fff; }
</style></head>
<body>
<div id="root" data-width="1080" data-height="1920">
  <div class="corner-label telemetry">LIVE &middot; 00:03</div>
  <div class="chapter">01 / INTRO</div>
  <div class="progress-bar"></div>
</div>
<script src="runtime/vendor/gsap.min.js"></script>
</body></html>
"""


def _lint(html: Path, *extra: str) -> tuple[int, dict, subprocess.CompletedProcess[str]]:
    assert NODE, "node is required for qa_dom_lint.mjs"
    result = _run([NODE, str(LINT), str(html), "--json", *extra])
    report = json.loads(result.stdout)
    return result.returncode, report, result


def test_dom_lint_passes_clean_build_and_rejects_slop(tmp_path):
    valid = tmp_path / "valid.html"
    valid.write_text(VALID_HTML)
    code, report, result = _lint(valid)
    assert code == 0, result.stdout + result.stderr
    assert report["gate"] == "PASS"
    assert report["mode"] == "static"
    assert report["failed"] == []

    broken = tmp_path / "broken.html"
    broken.write_text(BROKEN_HTML)
    code, report, result = _lint(broken)
    assert code == 1, result.stdout + result.stderr
    assert report["gate"] == "FAIL"
    # D0 composition root, C1 corner label, C3 counter, P1 progress, G5 import.
    assert {"D0", "C1", "C3", "P1", "G5"} <= set(report["failed"])


def test_style_gate_can_chain_the_dom_lint(media, tmp_path):
    build = tmp_path / "build"
    build.mkdir()
    (build / "index.html").write_text(BROKEN_HTML)
    code, report, result = _gate(media["valid"], tmp_path / "html", "--html-dir", str(build))
    assert code == 1, result.stdout + result.stderr
    assert "G5_dom" in _failed(report)
    assert report["dom_lint"]["gate"] == "FAIL"
