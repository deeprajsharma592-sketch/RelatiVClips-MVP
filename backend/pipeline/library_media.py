"""Temporary, owner-bound Asset Library uploads and clip composition."""
import asyncio
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import uuid

from fastapi import HTTPException, UploadFile

from ..utils.config import FFMPEG_PATH, FFPROBE_PATH, TEMP_DIR

MAX_BYTES = 100 * 1024 * 1024
# Only standalone media. Reject playlists and other indirect inputs.
FORMATS = "mov,matroska,webm,avi,flv,mpeg,mpegts,ogg,mp3,wav,aac,flac,aiff,opus,png_pipe,jpeg_pipe,webp_pipe,gif,bmp_pipe,apng,tiff_pipe"
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]


def _streams(path: Path):
    result = subprocess.run(
        [FFPROBE_PATH, "-v", "error", *INPUT, "-show_entries",
         "stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=15,
    )
    return json.loads(result.stdout)["streams"]


def _name(owner: str, token: str) -> str:
    prefix = hashlib.sha256(str(owner).encode()).hexdigest()
    return f"library_{prefix}_{token}"


async def stage_asset(file: UploadFile, owner: str) -> str:
    kind = (file.content_type or "").partition("/")[0]
    if kind not in {"audio", "image", "video"}:
        raise HTTPException(422, "Select an image, video or audio file.")
    token = f"{uuid.uuid4().hex}.{kind}"
    path = TEMP_DIR / _name(owner, token)
    # Partial uploads are never available to the renderer.
    with TemporaryDirectory(dir=TEMP_DIR) as folder:
        partial = Path(folder) / "asset"
        with partial.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                if target.tell() + len(chunk) > MAX_BYTES:
                    raise HTTPException(413, "Assets must be no larger than 100 MB.")
                target.write(chunk)
        try:
            streams = await asyncio.to_thread(_streams, partial)
        except (ValueError, KeyError, subprocess.SubprocessError):
            raise HTTPException(422, "Unsupported or unreadable media file.") from None
        expected = "audio" if kind == "audio" else "video"
        if not any(s.get("codec_type") == expected for s in streams):
            raise HTTPException(422, f"No usable {kind} stream.")
        partial.replace(path)
    return token


ASSET_TOKEN = re.compile(r"[0-9a-f]{32}\.(audio|image|video)")


def asset_path(owner: str, token: str) -> Path | None:
    """Owner-checked absolute path for a staged asset token.

    ``None`` means "not yours or not staged", never a different user's file.
    """
    if not isinstance(token, str) or not ASSET_TOKEN.fullmatch(token):
        return None
    path = TEMP_DIR / _name(owner, token)
    return path if path.is_file() else None


def resolve_brief_assets(owner: str, brief: dict | None) -> tuple[dict, dict[str, str]]:
    """Drop b-roll entries this owner cannot resolve; return their local paths.

    Client-supplied paths and URLs never reach the renderer: the sanitized brief
    only carries ``asset_id`` tokens, and this is the single place that turns a
    token into a server-generated file path after an ownership check.
    """
    if not isinstance(brief, dict):
        return {}, {}
    entries = brief.get("broll")
    if not isinstance(entries, list):
        return brief, {}
    kept: list[dict] = []
    paths: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        token = entry.get("asset_id")
        path = asset_path(owner, str(token or ""))
        if path is None:
            continue
        kept.append(dict(entry))
        paths[str(token)] = str(path)
    clean = dict(brief)
    if kept:
        clean["broll"] = kept
    else:
        clean.pop("broll", None)
    return clean, paths


def resolve_assets(owner: str, tokens: list[str]) -> list[str]:
    if not isinstance(tokens, list):
        raise HTTPException(422, "Invalid asset selection.")
    names = []
    for token in tokens:
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}\.(audio|image|video)", token):
            raise HTTPException(422, "Invalid asset selection.")
        name = _name(owner, token)
        if not (TEMP_DIR / name).is_file():
            raise HTTPException(422, "Asset unavailable. Select your files again.")
        if name not in names:
            names.append(name)
    return names


def apply_assets(path: Path, names: list[str], duration: float) -> None:
    """Place each visual once, and sequence audio under the original soundtrack."""
    if not names:
        return
    streams = _streams(path)
    video = next(s for s in streams if s["codec_type"] == "video")
    width, height = video["width"], video["height"]
    has_audio = any(s["codec_type"] == "audio" for s in streams)
    command = [FFMPEG_PATH, "-nostdin", "-v", "error", "-xerror", "-i", str(path)]
    visuals, sounds = [], []
    for i, name in enumerate(names, 1):
        if not re.fullmatch(r"library_[0-9a-f]{64}_[0-9a-f]{32}\.(image|video|audio)", name):
            raise ValueError("Invalid staged media name")
        command.extend([*INPUT, "-i", str(TEMP_DIR / name)])
        (sounds if name.endswith(".audio") else visuals).append(i)

    graph = []
    previous = "0:v"
    for number, i in enumerate(visuals):
        slot = duration / len(visuals)
        length = min(4.0, slot * 0.85)
        start = (number + 0.5) * slot - length / 2
        graph.append(
            f"[{i}:v]setpts=PTS-STARTPTS,scale={int(width * .76)}:{int(height * .32)}:"
            f"force_original_aspect_ratio=decrease,setsar=1,format=rgba,"
            f"tpad=stop_mode=clone:stop_duration={length:.4f},trim=duration={length:.4f},"
            f"setpts=PTS+{start:.4f}/TB[insert{i}]"
        )
        graph.append(
            f"[{previous}][insert{i}]overlay=(W-w)/2:H*0.09:"
            f"enable='between(t,{start:.4f},{start+length:.4f})':eof_action=pass[v{i}]"
        )
        previous = f"v{i}"

    if sounds:
        if not has_audio:
            graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={duration:.4f}[silent]")
        tracks = "[0:a]" if has_audio else "[silent]"
        for number, i in enumerate(sounds):
            slot = duration / len(sounds)
            graph.append(
                f"[{i}:a]atrim=duration={slot:.4f},asetpts=PTS-STARTPTS,volume=0.22,"
                f"adelay={int(number * slot * 1000)}:all=1[a{i}]"
            )
            tracks += f"[a{i}]"
        graph.append(f"{tracks}amix=inputs={len(sounds)+1}:duration=first:normalize=0[mix]")

    command.extend(["-filter_complex_threads", "2", "-filter_complex", ";".join(graph)])
    if visuals:
        command.extend(["-map", f"[{previous}]", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "17", "-threads", "3", "-pix_fmt", "yuv420p"])
    else:
        command.extend(["-map", "0:v", "-c:v", "copy"])
    if sounds:
        command.extend(["-map", "[mix]", "-c:a", "aac", "-b:a", "192k"])
    else:
        command.extend(["-map", "0:a?", "-c:a", "copy"])
    with TemporaryDirectory(dir=path.parent) as folder:
        target = Path(folder) / "mixed.mp4"
        result = subprocess.run(command + ["-movflags", "+faststart", str(target)],
                                capture_output=True, text=True, timeout=600)
        if result.returncode or not target.exists() or not target.stat().st_size:
            raise RuntimeError("Could not apply the selected assets. Check the files and retry.")
        target.replace(path)
