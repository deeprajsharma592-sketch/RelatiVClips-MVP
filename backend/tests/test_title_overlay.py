from pathlib import Path

from backend.captioning.ass_builder import build_ass
from backend.pipeline.renderer import _dedupe_ass_overlaps
from framing.run import _caption_safe_subtitle, _subject_safe_subtitle


def _dialogue_fields(ass_text: str) -> list[list[str]]:
    return [
        line.split(",", 9)
        for line in ass_text.splitlines()
        if line.startswith("Dialogue:")
    ]


def test_build_ass_adds_opening_title_overlay_from_viral_title(tmp_path: Path):
    clip = {
        "start": 0,
        "end": 10,
        "viral_title": "Geologyshi: That Shit's Hard as [ ] Bro",
        "words": [
            {"w": "Hello", "start": 0.2, "end": 0.8},
            {"w": "world", "start": 0.8, "end": 1.4},
        ],
    }
    result = build_ass(clip, tmp_path / "captions.ass", {"preset": "impact"})
    ass_text = Path(result["path"]).read_text(encoding="utf-8")

    assert "Style: Title,Montserrat ExtraBold," in ass_text
    title_events = [
        fields for fields in _dialogue_fields(ass_text) if fields[3] == "Title"
    ]
    assert len(title_events) == 1
    title = title_events[0]
    assert title[0] == "Dialogue: 1"
    assert title[1] == "0:00:00.15"
    assert title[2] == "0:00:04.50"
    assert r"\an8\pos(540,190)" in title[9]
    assert r"\fad(180,320)" in title[9]
    assert "[ ]" not in title[9]
    title_lines = title[9].split("}", 1)[1].split(r"\N")
    assert 1 <= len(title_lines) <= 2
    assert " ".join(line.strip() for line in title_lines) == "GEOLOGYSHI: THAT SHIT'S HARD AS BRO"

    caption_events = [fields for fields in _dialogue_fields(ass_text) if fields[3] == "Default"]
    assert len(caption_events) >= 2


def test_build_ass_title_overlay_can_be_disabled_or_is_omitted_when_missing(tmp_path: Path):
    words = [{"w": "Hello", "start": 0.2, "end": 0.8}]
    missing = build_ass(
        {"start": 0, "end": 5, "words": words},
        tmp_path / "missing.ass",
        {"preset": "impact"},
    )
    disabled = build_ass(
        {"start": 0, "end": 5, "viral_title": "Hidden", "title_overlay": False, "words": words},
        tmp_path / "disabled.ass",
        {"preset": "impact"},
    )
    assert "Style: Title," not in Path(missing["path"]).read_text(encoding="utf-8")
    assert "Style: Title," not in Path(disabled["path"]).read_text(encoding="utf-8")


def test_title_overlay_survives_overlap_dedupe_and_caption_placement(tmp_path: Path):
    source = tmp_path / "captions.ass"
    clip = {
        "start": 0,
        "end": 10,
        "viral_title": "Geologyshi: To See the Place",
        "words": [
            {"w": "Hello", "start": 0.2, "end": 0.8},
            {"w": "world", "start": 0.8, "end": 1.6},
        ],
    }
    build_ass(clip, source, {"preset": "impact"})
    original_title = next(
        line for line in source.read_text(encoding="utf-8").splitlines()
        if line.startswith("Dialogue:") and ",Title," in line
    )

    _dedupe_ass_overlaps(source)
    deduped = source.read_text(encoding="utf-8")
    assert original_title in deduped

    subject_safe, layout = _subject_safe_subtitle(
        source,
        tmp_path,
        [{"t": 0.6, "face_box": [100, 1000, 900, 1600]}],
        {100: ("single", 960)},
    )
    subject_text = Path(subject_safe).read_text(encoding="utf-8")
    assert original_title in subject_text
    assert all(entry["start"] >= 0.2 for entry in layout)

    context_safe = _caption_safe_subtitle(source, tmp_path, "context", "top", 608)
    context_text = Path(context_safe).read_text(encoding="utf-8")
    assert original_title in context_text
    assert r"\pos(540,608)" in context_text
