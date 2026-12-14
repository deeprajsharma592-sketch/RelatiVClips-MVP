from io import BytesIO
import shutil
import subprocess

from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers
import pytest

from backend.pipeline import library_media as media


def test_rejects_paths_and_other_accounts(monkeypatch, tmp_path):
    monkeypatch.setattr(media, "TEMP_DIR", tmp_path)
    token = "a" * 32 + ".image"
    name = media._name("owner", token)
    (tmp_path / name).touch()
    assert media.resolve_assets("owner", [token, token]) == [name]
    for owner, value in [("other", token), ("owner", "../file"), ("owner", name)]:
        with pytest.raises(HTTPException):
            media.resolve_assets(owner, [value])


def ff(*args):
    return subprocess.check_output([media.FFMPEG_PATH, "-v", "error", *map(str, args)])


@pytest.mark.skipif(not shutil.which(media.FFMPEG_PATH) or not shutil.which(media.FFPROBE_PATH),
                    reason="Needs FFmpeg and FFprobe")
@pytest.mark.asyncio
async def test_selected_files_reach_export(monkeypatch, tmp_path):
    monkeypatch.setattr(media, "TEMP_DIR", tmp_path)
    base = tmp_path / "clip.mp4"
    ff("-f", "lavfi", "-i", "color=black:s=180x320:r=24:d=4",
       "-f", "lavfi", "-i", "anullsrc", "-t", "4", "-c:v", "libx264", "-c:a", "aac", base)
    files = [("red.png", "image/png", "color=red:s=100x100:d=0.1"),
             ("blue.mp4", "video/mp4", "color=blue:s=100x100:d=2"),
             ("sound.wav", "audio/wav", "sine=frequency=440:duration=4")]
    ids = []
    for filename, mime, source in files:
        path = tmp_path / filename
        ff("-f", "lavfi", "-i", source, *(["-frames:v", "1"] if mime == "image/png" else []), path)
        upload = UploadFile(BytesIO(path.read_bytes()), headers=Headers({"content-type": mime}))
        ids.append(await media.stage_asset(upload, "owner"))
    media.apply_assets(base, media.resolve_assets("owner", ids), 4)

    def pixel(t):
        return ff("-ss", t, "-i", base, "-vf", "crop=2:2:90:64,format=rgb24",
                  "-frames:v", 1, "-f", "rawvideo", "-")[:3]

    assert pixel(1)[0] > 180
    assert pixel(3)[2] > 180
    audio = ff("-i", base, "-map", "0:a", "-f", "s16le", "-")
    assert any(audio)
