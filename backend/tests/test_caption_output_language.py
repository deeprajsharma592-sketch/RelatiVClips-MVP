import json

import pytest

from backend.captioning.output_language import (
    CaptionLanguageError,
    _retime,
    contains_urdu_script,
    localize_clip,
    needs_localization,
)
from backend.captioning.sync import sync_clip_captions_to_audio
from backend.pipeline.captions import generate_viral_ass_subtitles
from backend.pipeline.edit_payload import build_edit_engine_payload
from backend.routers.local_router import LocalProcessRequest
from backend.routers.youtube_router import _cacheable_render_settings
from backend.utils.task_store import TaskStore


def source():
    return dict(start=40, end=46, viral_title="آج رات", caption="پارٹی", clip_id="test",
                transcript={"segments": [
                    dict(start=40, end=42, text="آج رات", speaker="guest"),
                    dict(start=43, end=46, text="ایک پارٹی ہے"),
                ]})


@pytest.mark.parametrize("target,lines,title", [
    ("en", ["Tonight", "there is a party"], "The Party Tonight"),
    ("hi", ["आज रात", "एक पार्टी है"], "आज रात की पार्टी"),
    ("hinglish", ["Aaj raat", "ek party hai"], "Aaj Raat Ki Party"),
])
def test_localized_words_reach_editor_subtitles_and_vault(target, lines, title, tmp_path):
    clip = source()
    clip["style"] = {"preset": "impact", "overrides": {"language": target}}

    def generate(prompt):
        assert "آج رات" in prompt
        return json.dumps(dict(phrases=lines, title=title, description=" ".join(lines)))

    localize_clip(clip, target, tmp_path / "missing", "job", 1, generate=generate)
    assert clip["words"][0]["start"] == 0
    assert clip["words"][-1]["end"] == pytest.approx(6)
    assert clip["transcript"]["segments"][0]["words"][0]["speaker"] == "guest"
    assert sync_clip_captions_to_audio(clip, tmp_path, "job", 1) == "localized"
    payload = build_edit_engine_payload(clip, {}, "job", 1)
    assert [w["word"] for w in payload["transcript"]["words"]] == " ".join(lines).split()
    ass = tmp_path / "test.ass"
    assert generate_viral_ass_subtitles(clip, ass)
    assert lines[0].split()[0].upper() in ass.read_text().upper()
    if target == "hi":
        assert "Noto Sans Devanagari" in ass.read_text()
    row, = TaskStore._build_clip_rows("job", [clip])
    assert row["viral_title"] == title
    assert row["description"] == row["caption"] == " ".join(lines)
    assert "آج" not in json.dumps(row, ensure_ascii=False)


@pytest.mark.parametrize("bad", [
    dict(title="ایک پارٹی"), dict(description="آج"), dict(phrases=["آج", "party"]),
    dict(phrases=["one line missing"]), dict(hashtags=["#رات"]), dict(phrases=["", "party"]),
])
def test_incomplete_or_wrong_script_never_reaches_render(tmp_path, bad):
    clip = source()
    response = dict(phrases=["Tonight", "there is a party"], title="Party Tonight", description="A party.")
    with pytest.raises(CaptionLanguageError):
        localize_clip(clip, "en", tmp_path / "missing", "job", 1,
                      generate=lambda _: json.dumps({**response, **bad}))
    assert clip == source()


def test_unsupported_language_and_unavailable_translation_fail_closed(tmp_path):
    with pytest.raises(ValueError):
        LocalProcessRequest(file_path="a", caption_language="ur")
    with pytest.raises(CaptionLanguageError):
        localize_clip(source(), "hi", tmp_path / "missing", "job", 1, generate=lambda _: None)


def test_needs_localization_skips_clean_english_and_catches_urdu_and_other_targets():
    english_clip = dict(
        start=0,
        end=4,
        viral_title="Founder shares the real metric",
        title="Founder shares the real metric",
        description="A crisp explanation in plain English.",
        caption="A crisp explanation in plain English.",
        hashtags="#Founders #Metrics",
        language="en",
        transcript={"language": "en", "segments": [dict(start=0, end=4, text="Revenue follows retention.")]},
    )
    assert not needs_localization(english_clip, "en", source_language="en")
    assert needs_localization(english_clip, "hi", source_language="en")
    assert needs_localization(english_clip, "hinglish", source_language="en")

    # Even if language claims English, any Urdu or Devanagari text must trigger localization.
    contaminated = {**english_clip, "viral_title": "آج رات", "caption": "Revenue"}
    assert contains_urdu_script(contaminated)
    assert needs_localization(contaminated, "en", source_language="en")

    # Unknown or non-English detected speech must localize when targeting English.
    assert needs_localization({**english_clip, "language": "ur", "transcript": {"language": "ur", "segments": []}}, "en")
    assert needs_localization({**english_clip, "language": "", "transcript": {"segments": []}}, "en")


def test_retries_fenced_json_and_zero_span_retime_stays_monotonic(tmp_path):
    clip = source()
    attempts = []

    def flaky_generate(prompt):
        attempts.append(prompt)
        if len(attempts) == 1:
            return 'Sure: ```json\n{"phrases":["only one phrase"],"title":"Bad"}\n```'
        return (
            'Here you go:\n```json\n'
            '{"phrases":["Tonight","there is a party"],"title":"Party Tonight",'
            '"description":"Are you coming tonight?","hashtags":["#Party","#Night"]}\n```'
        )

    localize_clip(clip, "en", tmp_path / "missing", "job", 1, generate=flaky_generate)
    assert len(attempts) == 2
    assert "IMPORTANT RETRY" in attempts[1]
    assert clip["viral_title"] == "Party Tonight"
    assert clip["hashtags"] == "#Party #Night"

    retimed = _retime([dict(w="آج", start=1.5, end=1.5)], "Tonight we go")
    assert [w["w"] for w in retimed] == ["Tonight", "we", "go"]
    assert all(w["end"] > w["start"] for w in retimed)


def test_cache_allows_default_english_but_blocks_hindi_hinglish_and_stale_urdu():
    assert _cacheable_render_settings(
        "impact",
        {"preset": "impact", "overrides": {"language": "en", "colorway": "yellow", "position_mode": "auto"}},
        is_remake=False,
        tail_buffer_seconds=5.0,
        thumbnail_outro_seconds=4.0,
    )
    assert not _cacheable_render_settings(
        "impact",
        {"preset": "impact", "overrides": {"language": "hi"}},
        is_remake=False,
        tail_buffer_seconds=5.0,
        thumbnail_outro_seconds=4.0,
    )
    assert not _cacheable_render_settings(
        "impact",
        {"preset": "impact", "overrides": {"language": "hinglish"}},
        is_remake=False,
        tail_buffer_seconds=5.0,
        thumbnail_outro_seconds=4.0,
    )
    stale_urdu_clip = source()
    assert contains_urdu_script(stale_urdu_clip)
    assert needs_localization(stale_urdu_clip, "en", source_language="en")


def test_indexed_retry_restores_order_and_validates_tags(tmp_path):
    clip = source()
    replies = iter(["{}", json.dumps(dict(phrases={"2": "A party", "1": "Tonight"},
        title="Tonight", description="A party", hashtags="#Party #Tonight"))])
    localize_clip(clip, "en", tmp_path, "job", 1, generate=lambda _: next(replies))
    assert [seg["text"] for seg in clip["transcript"]["segments"]] == ["Tonight", "A party"]
    assert clip["hashtags"] == "#Party #Tonight"


def test_partial_local_translation_failure_is_isolated(tmp_path, monkeypatch):
    from backend.pipeline.orchestrator import _prepare_render_languages

    def translate(clip, *args):
        if clip["bad"]:
            raise CaptionLanguageError()
        clip["translated"] = True

    monkeypatch.setattr("backend.captioning.output_language.localize_clip", translate)
    bad, good = dict(bad=True), dict(bad=False)
    assert _prepare_render_languages([bad, good], "hi", tmp_path, "job") == [good]
    assert good["translated"]
    with pytest.raises(CaptionLanguageError):
        _prepare_render_languages([bad], "hi", tmp_path, "job")
