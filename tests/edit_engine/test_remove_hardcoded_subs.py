"""VSR integration boundary: local runner, areas, cache, and missing-tool path."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REMOVER = ROOT / "scripts" / "remove_hardcoded_subs.py"

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="ffmpeg/ffprobe are needed to build and validate the fixture",
)

FAKE_VSR = """import argparse
import json
import os
import shutil
import sys

parser = argparse.ArgumentParser()
parser.add_argument("-i", "--input", dest="input", required=True)
parser.add_argument("-o", "--output", dest="output", required=True)
parser.add_argument("--inpaint-mode", default="sttn-auto")
parser.add_argument("-c", "--subtitle-area-coords", dest="areas", nargs=4, type=int, action="append", default=[])
args = parser.parse_args()
record = os.environ.get("FAKE_VSR_RECORD")
if record:
    with open(record, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": sys.argv[1:], "areas": args.areas}) + "\\n")
shutil.copy2(args.input, args.output)
"""


@pytest.fixture
def fake_vsr(tmp_path: Path) -> Path:
    home = tmp_path / "vsr"
    (home / "backend").mkdir(parents=True)
    (home / "backend" / "main.py").write_text(FAKE_VSR)
    return home


@pytest.fixture
def source_video(tmp_path: Path) -> Path:
    target = tmp_path / "source.mp4"
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=360x640:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return target


def _run(args: list[str], *, record: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = None
    if record is not None:
        import os

        env = dict(os.environ)
        env["FAKE_VSR_RECORD"] = str(record)
    return subprocess.run(
        [sys.executable, str(REMOVER), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def test_check_reports_a_backend(fake_vsr):
    result = _run(["--check", "--vsr-home", str(fake_vsr), "--vsr-python", sys.executable, "--json"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["backend"] == "local"
    assert payload["vsr_home"] == str(fake_vsr)


def test_local_removal_converts_area_percentages_and_caches(tmp_path, fake_vsr, source_video):
    out = tmp_path / "clean" / "source.nosubs.mp4"
    record = tmp_path / "calls.jsonl"
    args = [
        str(source_video),
        "--vsr-home",
        str(fake_vsr),
        "--vsr-python",
        sys.executable,
        "--out",
        str(out),
        "--area-pct",
        "70",
        "92",
        "5",
        "95",
        "--json",
    ]
    first = _run(args, record=record)
    assert first.returncode == 0, first.stdout + first.stderr
    payload = json.loads(first.stdout)
    assert payload["ok"] is True
    assert payload["cached"] is False
    assert payload["area"] == [[448, 589, 18, 342]]
    assert out.is_file() and out.stat().st_size > 1024

    calls = [json.loads(line) for line in record.read_text().splitlines()]
    assert len(calls) == 1
    assert calls[0]["areas"] == [[448, 589, 18, 342]]

    second = _run(args, record=record)
    assert second.returncode == 0, second.stdout + second.stderr
    cached = json.loads(second.stdout)
    assert cached["cached"] is True
    assert len(record.read_text().splitlines()) == 1


def test_dry_run_prints_the_exact_vsr_command(tmp_path, fake_vsr, source_video):
    result = _run(
        [
            str(source_video),
            "--vsr-home",
            str(fake_vsr),
            "--vsr-python",
            sys.executable,
            "--dry-run",
            "--area",
            "10",
            "20",
            "30",
            "40",
            "--json",
        ]
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["backend"] == "local"
    command = payload["command"]
    assert "-c" in command
    index = command.index("-c")
    assert command[index + 1 : index + 5] == ["10", "20", "30", "40"]


def test_docker_command_mounts_input_and_output(tmp_path):
    from scripts.remove_hardcoded_subs import Backend, _docker_command

    source = tmp_path / "in" / "source.mp4"
    source.parent.mkdir()
    source.write_bytes(b"not read by this test")
    output = tmp_path / "out" / "clean.mp4"
    output.parent.mkdir()
    command = _docker_command(
        Backend("docker", image="example/vsr:cpu"),
        source,
        output,
        [[10, 20, 30, 40]],
        "lama",
        gpus="all",
    )
    assert command[:4] == ["docker", "run", "--rm", "-v"]
    assert f"{source.parent.resolve()}:/data/in:ro" in command
    assert f"{output.parent.resolve()}:/data/out" in command
    assert "--gpus" in command and "all" in command
    assert "/data/in/source.mp4" in command
    assert "/data/out/clean.mp4" in command
    assert command[-5:] == ["-c", "10", "20", "30", "40"]


def test_missing_backend_is_a_clean_usage_error(tmp_path, source_video):
    result = _run(
        [
            str(source_video),
            "--vsr-home",
            str(tmp_path / "does-not-exist"),
            "--no-docker",
        ]
    )
    assert result.returncode == 2
    assert "does not look like a checkout" in result.stderr
    assert not (tmp_path / "does-not-exist").exists()
