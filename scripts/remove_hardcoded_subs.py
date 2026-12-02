#!/usr/bin/env python3
"""Remove burned-in subtitles with YaoFANGUK/video-subtitle-remover.

The remover (VSR) is intentionally *not* vendored or imported into this
environment: it needs PaddleOCR, Torch and the inpainting models, none of which
belong in ``.venv_edit``. This tool is the integration boundary. It can drive:

* a local checkout: ``VSR_HOME=/path/to/video-subtitle-remover`` (best for GPU)
* the official CPU Docker image: ``eritpchy/video-subtitle-remover:1.4.0-cpu``
  (a good local fallback when Torch/Paddle are not installed)

Run it on the **source** before the edit engine trims/composes, otherwise the
old burned captions remain under the new exclusive captions.

Examples::

    # Is a backend usable?
    .venv_edit/bin/python scripts/remove_hardcoded_subs.py --check

    # Restrict removal to the bottom subtitle band (percentages of the frame).
    .venv_edit/bin/python scripts/remove_hardcoded_subs.py source.mp4 \\
        --area-pct 70 92 4 96 --out cache/source.nosubs.mp4

    # Exact pixel area, local checkout, STTN inpainting.
    VSR_HOME=../video-subtitle-remover \\
    .venv_edit/bin/python scripts/remove_hardcoded_subs.py source.mp4 \\
        --area 1300 1700 40 1040 --inpaint-mode sttn-det

    # Docker fallback with the CPU image.
    .venv_edit/bin/python scripts/remove_hardcoded_subs.py source.mp4 \\
        --docker-image eritpchy/video-subtitle-remover:1.4.0-cpu \\
        --area-pct 70 92 4 96 --out cache/source.nosubs.mp4

The output is cached by source bytes + area + mode + backend. The CLI exits 0 on
success, 1 when VSR ran but produced an unusable file, and 2 when no backend is
available or the request is invalid.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCKER_IMAGE = "eritpchy/video-subtitle-remover:1.4.0-cpu"
INPAINT_MODES = ("sttn-auto", "sttn-det", "lama", "propainter", "opencv")


@dataclass(frozen=True)
class Backend:
    kind: str  # "local" | "docker"
    home: Path | None = None
    python: str | None = None
    image: str | None = None
    docker_server: str | None = None


class BackendMissing(RuntimeError):
    pass


def _run(cmd: Sequence[str], *, timeout: int = 3600, cwd: Path | None = None, verbose: bool = False) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(cmd),
            cwd=str(cwd) if cwd else None,
            capture_output=not verbose,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise BackendMissing(f"executable not found: {cmd[0]}") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"VSR timed out after {timeout}s") from error


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media_info(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"ffprobe cannot read {path}: {result.stderr.strip()[:300]}")
    payload = json.loads(result.stdout)
    streams = payload.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if not video:
        raise RuntimeError(f"no video stream in {path}")
    duration = 0.0
    try:
        duration = float((payload.get("format") or {}).get("duration") or video.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    return {
        "path": str(path.resolve()),
        "duration_s": duration,
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "video_codec": video.get("codec_name"),
        "audio_codec": (audio or {}).get("codec_name"),
        "has_audio": audio is not None,
    }


def _local_python(home: Path, explicit: str | None) -> str | None:
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.extend(
        [
            str(home / ".venv" / "bin" / "python"),
            str(home / "videoEnv" / "bin" / "python"),
            str(home / "venv" / "bin" / "python"),
        ]
    )
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
        found = shutil.which(candidate) if os.sep not in candidate else None
        if found:
            return found
    return shutil.which("python3") or shutil.which("python")


def _local_home(explicit: str | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env = os.environ.get("VSR_HOME", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    candidates.extend(
        [
            ROOT / "temp" / "oss_survey" / "video-subtitle-remover",
            ROOT / "tools" / "video-subtitle-remover",
            ROOT / "vendor" / "video-subtitle-remover",
        ]
    )
    for candidate in candidates:
        if (candidate / "backend" / "main.py").is_file():
            return candidate
    return None


def _docker_status() -> tuple[bool, str]:
    if not shutil.which("docker"):
        return False, "docker is not on PATH"
    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"docker daemon not reachable: {error}"
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        return False, "docker daemon not reachable" + (f": {detail[-1]}" if detail else "")
    return True, (result.stdout or "").strip()


def _docker_image_present(image: str) -> bool:
    result = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return result.returncode == 0


def resolve_backend(args: argparse.Namespace) -> Backend:
    if args.vsr_home:
        home = Path(args.vsr_home).expanduser()
        if not (home / "backend" / "main.py").is_file():
            raise BackendMissing(
                f"VSR_HOME does not look like a checkout: {home} "
                "(expected backend/main.py)"
            )
        python = _local_python(home, args.vsr_python)
        if not python:
            raise BackendMissing("no Python interpreter found for the VSR checkout")
        return Backend("local", home=home, python=python)

    if args.docker_image:
        ready, detail = _docker_status()
        if not ready:
            raise BackendMissing(
                f"--docker-image was requested but {detail}. Start Docker Desktop "
                "(or the daemon) and retry."
            )
        return Backend("docker", image=args.docker_image, docker_server=detail)

    env_home = os.environ.get("VSR_HOME", "").strip()
    if env_home:
        home = Path(env_home).expanduser()
        if (home / "backend" / "main.py").is_file():
            python = _local_python(home, args.vsr_python)
            if python:
                return Backend("local", home=home, python=python)

    discovered = _local_home(None)
    if discovered is not None:
        python = _local_python(discovered, args.vsr_python)
        if python:
            return Backend("local", home=discovered, python=python)

    if not args.no_docker:
        ready, detail = _docker_status()
        if ready:
            image = os.environ.get("VSR_DOCKER_IMAGE", "").strip() or DEFAULT_DOCKER_IMAGE
            return Backend("docker", image=image, docker_server=detail)
        docker_hint = f" Docker is present but {detail}."
    else:
        docker_hint = " Docker fallback was disabled."

    raise BackendMissing(
        "Video Subtitle Remover is not available. Set VSR_HOME to a checkout of "
        "https://github.com/YaoFANGUK/video-subtitle-remover, or install/start Docker "
        f"and use --docker-image {DEFAULT_DOCKER_IMAGE}.{docker_hint}"
    )


def _parse_areas(args: argparse.Namespace, info: dict[str, Any] | None) -> list[list[int]]:
    areas: list[list[int]] = []
    for index, values in enumerate(args.area or []):
        if len(values) != 4:
            raise ValueError(f"--area #{index} needs four integers: ymin ymax xmin xmax")
        ymin, ymax, xmin, xmax = (int(value) for value in values)
        if not (0 <= ymin < ymax and 0 <= xmin < xmax):
            raise ValueError(f"--area #{index} must satisfy ymin<ymax and xmin<xmax")
        areas.append([ymin, ymax, xmin, xmax])
    for index, values in enumerate(args.area_pct or []):
        if len(values) != 4:
            raise ValueError(f"--area-pct #{index} needs four numbers: top bottom left right")
        top, bottom, left, right = (float(value) for value in values)
        if not (0 <= top < bottom <= 100 and 0 <= left < right <= 100):
            raise ValueError(f"--area-pct #{index} must be 0..100 with top<bottom and left<right")
        if info is None:
            raise ValueError("--area-pct needs a readable input video for frame dimensions")
        width, height = info["width"], info["height"]
        areas.append(
            [
                int(round(height * top / 100.0)),
                int(round(height * bottom / 100.0)),
                int(round(width * left / 100.0)),
                int(round(width * right / 100.0)),
            ]
        )
    return areas


def _cache_key(source_sha: str, areas: Sequence[Sequence[int]], mode: str, backend: Backend) -> str:
    payload = {
        "source_sha256": source_sha,
        "areas": [list(area) for area in areas],
        "mode": mode,
        "backend": backend.kind,
        "image": backend.image,
        "home": str(backend.home.resolve()) if backend.home else None,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _local_command(
    backend: Backend,
    source: Path,
    output: Path,
    areas: Sequence[Sequence[int]],
    mode: str,
) -> list[str]:
    assert backend.python and backend.home
    command = [
        backend.python,
        str(backend.home / "backend" / "main.py"),
        "-i",
        str(source),
        "-o",
        str(output),
        "--inpaint-mode",
        mode,
    ]
    for ymin, ymax, xmin, xmax in areas:
        command.extend(["-c", str(ymin), str(ymax), str(xmin), str(xmax)])
    return command


def _docker_command(
    backend: Backend,
    source: Path,
    output: Path,
    areas: Sequence[Sequence[int]],
    mode: str,
    *,
    gpus: str | None,
) -> list[str]:
    assert backend.image
    in_dir = source.parent.resolve()
    out_dir = output.parent.resolve()
    command = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{in_dir}:/data/in:ro",
        "-v",
        f"{out_dir}:/data/out",
    ]
    if gpus:
        command.extend(["--gpus", gpus])
    command.extend(
        [
            backend.image,
            "python",
            "backend/main.py",
            "-i",
            f"/data/in/{source.name}",
            "-o",
            f"/data/out/{output.name}",
            "--inpaint-mode",
            mode,
        ]
    )
    for ymin, ymax, xmin, xmax in areas:
        command.extend(["-c", str(ymin), str(ymax), str(xmin), str(xmax)])
    return command


def _command_for(
    backend: Backend,
    source: Path,
    output: Path,
    areas: Sequence[Sequence[int]],
    mode: str,
    *,
    gpus: str | None,
) -> list[str]:
    if backend.kind == "local":
        return _local_command(backend, source, output, areas, mode)
    return _docker_command(backend, source, output, areas, mode, gpus=gpus)


def _print_backend(backend: Backend, *, json_output: bool) -> None:
    image_present = _docker_image_present(backend.image) if backend.kind == "docker" and backend.image else None
    if json_output:
        print(
            json.dumps(
                {
                    "ok": True,
                    "backend": backend.kind,
                    "vsr_home": str(backend.home) if backend.home else None,
                    "python": backend.python,
                    "docker_image": backend.image,
                    "docker_server": backend.docker_server,
                    "image_present": image_present,
                    "note": "the image is pulled on first run" if image_present is False else None,
                },
                indent=2,
            )
        )
        return
    if backend.kind == "local":
        print(f"backend: local  home={backend.home}  python={backend.python}")
    else:
        state = "present" if image_present else "will pull on first run"
        print(f"backend: docker  image={backend.image} ({state})  server={backend.docker_server}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Remove burned-in subtitles with video-subtitle-remover.",
    )
    parser.add_argument("input", nargs="?", help="source video (omit with --check)")
    parser.add_argument("--out", help="output MP4 (default: cache/subtitle_removal/<name>.nosubs.mp4)")
    parser.add_argument("--vsr-home", help="local video-subtitle-remover checkout")
    parser.add_argument("--vsr-python", help="Python interpreter for the VSR checkout")
    parser.add_argument("--docker-image", help="VSR Docker image (implies --docker)")
    parser.add_argument("--docker-gpus", help='passed as --gpus (e.g. "all")')
    parser.add_argument("--no-docker", action="store_true", help="never fall back to Docker")
    parser.add_argument("--inpaint-mode", choices=INPAINT_MODES, default="sttn-auto")
    parser.add_argument(
        "--area",
        nargs=4,
        type=int,
        action="append",
        metavar=("YMIN", "YMAX", "XMIN", "XMAX"),
        help="pixel subtitle area; repeat for multiple boxes",
    )
    parser.add_argument(
        "--area-pct",
        nargs=4,
        type=float,
        action="append",
        metavar=("TOP", "BOTTOM", "LEFT", "RIGHT"),
        help="subtitle area as percentages of the frame; repeat for multiple boxes",
    )
    parser.add_argument("--cache-dir", default=str(ROOT / "cache" / "subtitle_removal"))
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--allow-missing-audio", action="store_true")
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--check", action="store_true", help="report the selected backend and exit")
    parser.add_argument("--dry-run", action="store_true", help="print the VSR command without running it")
    parser.add_argument("--verbose", action="store_true", help="stream VSR output")
    parser.add_argument("--json", action="store_true", help="print a machine-readable result")
    args = parser.parse_args(argv)

    try:
        backend = resolve_backend(args)
    except BackendMissing as error:
        print(f"error: {error}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(error)}, indent=2))
        return 2

    if args.check:
        _print_backend(backend, json_output=args.json)
        return 0

    if not args.input:
        print("error: input video is required (omit only with --check)", file=sys.stderr)
        return 2
    source = Path(args.input).expanduser()
    if not source.is_file():
        print(f"error: input not found: {source}", file=sys.stderr)
        return 2
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            print(f"error: {tool} is required on PATH", file=sys.stderr)
            return 2

    try:
        info = media_info(source)
        areas = _parse_areas(args, info)
    except (RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    cache_dir = Path(args.cache_dir).expanduser()
    cache_dir.mkdir(parents=True, exist_ok=True)
    output = (
        Path(args.out).expanduser()
        if args.out
        else cache_dir / f"{source.stem}.nosubs.mp4"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.resolve() == source.resolve():
        print("error: refusing to overwrite the source; choose another --out", file=sys.stderr)
        return 2

    source_sha = _sha256(source)
    key = _cache_key(source_sha, areas, args.inpaint_mode, backend)
    cache_path = cache_dir / "objects" / f"{key}.mp4"

    def _valid(path: Path) -> bool:
        try:
            return path.is_file() and path.stat().st_size > 1024 and media_info(path)["duration_s"] > 0
        except (RuntimeError, OSError, json.JSONDecodeError):
            return False

    if not args.no_cache and _valid(cache_path):
        if output.resolve() != cache_path.resolve():
            shutil.copy2(cache_path, output)
        payload = {
            "ok": True,
            "cached": True,
            "source": str(source.resolve()),
            "output": str(output.resolve()),
            "backend": backend.kind,
            "area": areas,
            "inpaint_mode": args.inpaint_mode,
        }
        print(json.dumps(payload, indent=2) if args.json else f"cached: {output}")
        return 0

    temp_dir = Path(tempfile.mkdtemp(prefix="vsr_", dir=str(output.parent)))
    temp_output = temp_dir / output.name
    command = _command_for(
        backend,
        source.resolve(),
        temp_output.resolve(),
        areas,
        args.inpaint_mode,
        gpus=args.docker_gpus,
    )
    if args.dry_run:
        print(json.dumps({"backend": backend.kind, "command": command}, indent=2) if args.json else " ".join(command))
        shutil.rmtree(temp_dir, ignore_errors=True)
        return 0

    print(
        f"removing hardcoded subtitles via {backend.kind} "
        f"({args.inpaint_mode}, {len(areas) or 'auto'} area(s))...",
        file=sys.stderr,
    )
    try:
        result = _run(
            command,
            timeout=args.timeout,
            cwd=backend.home if backend.kind == "local" else None,
            verbose=args.verbose,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "")[-2500:]
            raise RuntimeError(f"VSR exited {result.returncode}: {detail}")
        if not _valid(temp_output):
            raise RuntimeError("VSR produced no usable MP4")
        cleaned = media_info(temp_output)
        if info["has_audio"] and not cleaned["has_audio"] and not args.allow_missing_audio:
            raise RuntimeError(
                "VSR output lost the audio stream; pass --allow-missing-audio only if "
                "you will re-mux audio deliberately"
            )
    except (RuntimeError, BackendMissing) as error:
        shutil.rmtree(temp_dir, ignore_errors=True)
        print(f"error: {error}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(error)}, indent=2))
        return 1

    if args.no_cache:
        shutil.move(str(temp_output), str(output))
    else:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(temp_output), str(cache_path))
        if output.resolve() != cache_path.resolve():
            shutil.copy2(cache_path, output)
        (cache_path.with_suffix(".json")).write_text(
            json.dumps(
                {
                    "source": str(source.resolve()),
                    "source_sha256": source_sha,
                    "areas": areas,
                    "inpaint_mode": args.inpaint_mode,
                    "backend": backend.kind,
                    "image": backend.image,
                    "duration_s": cleaned["duration_s"],
                },
                indent=2,
            )
            + "\n"
        )
    shutil.rmtree(temp_dir, ignore_errors=True)

    payload = {
        "ok": True,
        "cached": False,
        "source": str(source.resolve()),
        "output": str(output.resolve()),
        "backend": backend.kind,
        "area": areas,
        "inpaint_mode": args.inpaint_mode,
        "duration_s": cleaned["duration_s"],
        "has_audio": cleaned["has_audio"],
    }
    print(json.dumps(payload, indent=2) if args.json else f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
