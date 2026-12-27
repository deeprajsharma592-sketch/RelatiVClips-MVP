"""Wave 0 checks fixture consistency. Pixel and ownership gates run separately."""
import hashlib
import json
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from schemas.edit import validate_edit_document

FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/relativ-edit"


def read(name):
    return json.loads((FIXTURE / name).read_text())


def test_v1_audition():
    doc = read("edit.json")
    expected = read("expected.json")
    assert validate_edit_document(doc) == []
    fps = doc["fps"]
    assert fps == 30 and expected["frame_count"] == doc["duration"] * fps == 360
    assert [s["frames"] for s in expected["scenes"]] == [
        [0, 60], [60, 180], [180, 270], [270, 360]
    ]
    anchors = expected["graphic"]["anchors"]
    assert [a["frame"] for a in anchors] == [60, 100, 150]
    assert len({a["word_id"] for a in anchors}) == 3
    for anchor in anchors:
        assert round(anchor["source_seconds"] * fps) == anchor["frame"]
    for frame in range(60, 180):
        visible = [w["w"] for c in doc["captions"] if c["t0"] <= frame / fps < c["t1"]
                   for w in c["words"]]
        assert visible == [a["text"] for a in anchors if a["frame"] <= frame]
    proof, = doc["meta"]["style_overrides"]["broll_cutaways"]
    assert [proof["t0"] * fps, proof["t1"] * fps] == [180, 270]
    assert proof["src"] == expected["asset"]["id"]
    assert expected["asset"]["owner_id"] == expected["owner_id"]


def test_cut_and_matte_vectors():
    cases = read("cases.json")
    cut = cases["cut"]
    for word in cut["words"]:
        t = word["source_ms"]
        offset = 0
        for start, end in cut["keep_ms"]:
            if start <= t < end:
                assert round((offset + t - start) * Fraction(*cut["fps"]) / 1000) == word["frame"]
                break
            offset += end - start
        else:
            assert word["frame"] is None
        if word["id"] == cut["anchor"]:
            assert word["frame"] == cut["expected_reveal"]
    for case in cases["backdrop"]["cases"]:
        covered = {f for span in case["accepted"] for f in range(*span)}
        complete = covered.issuperset(range(*cases["backdrop"]["frames"]))
        assert case["allow"] == (complete and case["faces"] == 1 and not case["hand"])


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg")
def test_local_player_inputs(tmp_path):
    output = tmp_path / "sample"
    subprocess.run([sys.executable, FIXTURE / "materialize.py", output], check=True)
    props = json.loads((output / "props.json").read_text())
    fallback = json.loads((output / "speaker.json").read_text())
    assert validate_edit_document(props["doc"]) == validate_edit_document(fallback["doc"]) == []
    assert not fallback["brollUrls"]
    assert not fallback["doc"]["meta"]["style_overrides"]["broll_cutaways"]
    assert hashlib.sha256(Path(props["sourceSrc"]).read_bytes()).hexdigest() == props["doc"]["source"]["sha256"]
    for path, count in [(props["sourceSrc"], 360), (props["brollUrls"]["proof"], 90)]:
        stream = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
            "-of", "json", path,
        ]))["streams"][0]
        assert int(stream["nb_frames"]) == count and Fraction(stream["r_frame_rate"]) == 30
