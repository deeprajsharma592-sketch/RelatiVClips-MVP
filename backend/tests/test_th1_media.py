import json
import shutil
import subprocess

import pytest

from backend.pipeline.th1.scripts.select_media import select
from backend.services.th1_media import index, prepare, _best


def job():
    return {
        "owner": "demo",
        "catalog": [{"owner": "demo", "origin": "vault", "path": "test.mp4",
                     "type": "video", "id": "A", "uses": ["proof"], "evidence": "toggle",
                     "tags": ["save"], "approved": True, "seconds": 3, "provenance": "fixture"}],
        "requests": [{"at": 0, "until": 2, "seconds": 0.75, "tags": ["save"], "motion": True,
                      "purpose": "proof", "evidence": "toggle"}],
    }


def test_approval_before_open(tmp_path):
    data = job()
    item = data["catalog"][0]
    data["catalog"] = [dict(item, owner="other"), dict(item, approved=False),
                       dict(item, provenance="")]
    assert index(data, "demo", tmp_path)["shots"] == {}
    with pytest.raises(ValueError, match="Owner"):
        index(data, "wrong", tmp_path)


def test_no_symlink_escape_or_remote_source(tmp_path):
    root = tmp_path / "private"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.touch()
    (root / "test.mp4").symlink_to(outside)
    data = job()
    for path in ("test.mp4", "../outside", "https://example.org/movie"):
        data["catalog"][0]["path"] = path
        with pytest.raises(ValueError):
            index(data, "demo", root)


def test_rank_quality_and_enforce_exact_evidence():
    data = job()
    item = data["catalog"][0]
    sources = {"a": (None, item), "b": (None, dict(item, evidence="different")),
               "c": (None, dict(item, origin="licensed"))}
    shot = {"contrast": 140, "motion": 10, "start": 0.0, "end": 1.0}
    measurements = {"shots": {"a": [dict(shot, motion=0), dict(shot, contrast=20, start=1, end=2),
                                       dict(shot, contrast=40, start=2, end=3)], "b": [shot], "c": [shot]}}
    request = data["requests"][0]
    assert _best(request, sources, measurements)[2:] == ("a", 2)
    assert _best(dict(request, seconds=2), sources, measurements) is None
    assert _best(dict(request, tags=["wrong"]), sources, measurements) is None
    assert _best(dict(request, purpose="mechanism"), sources, measurements) is None


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires ffmpeg")
def test_index_prepare_and_revoke(tmp_path):
    data = job()
    item = data["catalog"][0]
    item["action_at"] = 2.1
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=320x180:d=1:r=30",
        "-f", "lavfi", "-i", "testsrc2=s=320x180:d=2:r=30", "-f", "lavfi", "-i",
        "sine=frequency=330:d=3", "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-map", "2:a", "-c:v", "libx264", str(tmp_path / "test.mp4")
    ], check=True)
    measurements = index(data, "demo", tmp_path)
    assert next(iter(measurements["shots"].values()))[0]["start"] >= 1
    out = tmp_path / "prepared"
    result = prepare(data, "demo", tmp_path, measurements, out)
    media, = result["catalog"]
    assert select(result)[0]["asset"] == media["id"]
    assert media["source_start"] <= 2.1 < media["source_start"] + media["seconds"]
    assert result["requests"][0]["tags"] == media["tags"]
    streams = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-of", "json", "-show_streams", str(out / media["id"])]
    ))["streams"]
    video, = streams
    assert video["codec_type"] == "video"
    assert float(video["duration"]) == pytest.approx(.75, abs=.05)
    item["approved"] = False
    assert prepare(data, "demo", tmp_path, measurements, out)["catalog"] == []
    item["approved"] = True
    (tmp_path / "test.mp4").write_bytes(b"changed")
    assert prepare(data, "demo", tmp_path, measurements, out)["catalog"] == []
