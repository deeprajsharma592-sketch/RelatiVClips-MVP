"""Unit & FFmpeg integration tests for Phase 2.5 narrative_cut + take_edit source mapping."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from backend.pipeline import take_edit
from backend.pipeline.narrative_cut import (
    AudioCueSummary,
    CutSpan,
    SourceCutMap,
    TakeInput,
    VisualCueSummary,
    WordToken,
    _detect_take_stumbles,
    assemble_narrative_cut,
    build_narrative_cut,
    detect_single_take_drop_indices,
    load_whisper_words,
    plan_single_take_cut,
    score_and_select_multi_takes,
)


def _words(text: str, *, start: float = 0.2, step: float = 0.28, gap_after: dict[int, float] | None = None, source_id: str = "t1") -> tuple[WordToken, ...]:
    gap_after = gap_after or {}
    out = []
    t = start
    for idx, raw in enumerate(text.split()):
        norm = "".join(ch for ch in raw.casefold() if ch.isalnum())
        out.append(WordToken(word=raw, norm=norm, start=round(t, 3), end=round(t + step * 0.85, 3), source_id=source_id))
        t += step + gap_after.get(idx, 0.0)
    return tuple(out)


def test_load_whisper_words_supports_whispercpp_and_segments(tmp_path: Path):
    wcpp = {
        "transcription": [
            {"offsets": {"from": 0, "to": 350}, "text": "[BLANK_AUDIO]"},
            {"offsets": {"from": 400, "to": 900}, "text": " You have"},
            {"offsets": {"from": 920, "to": 1200}, "text": " a"},
            {"offsets": {"from": 1200, "to": 1600}, "text": " great idea."},
        ]
    }
    p = tmp_path / "wcpp.json"
    p.write_text(json.dumps(wcpp), encoding="utf-8")
    toks = load_whisper_words(p, source_id="s1")
    assert [t.word for t in toks] == ["You", "have", "a", "great", "idea."]
    assert toks[0].start == pytest.approx(0.4, abs=1e-3)
    assert toks[-1].end == pytest.approx(1.6, abs=1e-3)
    assert all(t.source_id == "s1" for t in toks)

    fw = {
        "segments": [
            {
                "start": 0.0,
                "end": 1.0,
                "text": "Hello world",
                "words": [
                    {"word": "Hello", "start": 0.1, "end": 0.4},
                    {"word": "world", "start": 0.45, "end": 0.9},
                ],
            }
        ]
    }
    toks2 = load_whisper_words(fw, source_id="s2")
    assert [t.norm for t in toks2] == ["hello", "world"]


def test_stumble_detection_catches_real_mistakes_without_transposition_false_positive():
    # Peer takes use "distribution just isn't about" vs "distribution isn't just about"
    clean_a = TakeInput("t1", "/tmp/1.mp4", _words("That's where distribution comes in. Distribution just isn't about selling or ads."), 5.0, 0)
    clean_b = TakeInput("t2", "/tmp/2.mp4", _words("That's where distribution comes in. Distribution just isn't about selling or ads."), 5.0, 1)
    transposed = TakeInput("t3", "/tmp/3.mp4", _words("That's where distribution comes in. Distribution isn't just about selling or ads."), 5.0, 2)
    dropped_in = TakeInput("t4", "/tmp/4.mp4", _words("That's where distribution comes distribution isn't just about selling or ads."), 5.0, 3)

    cluster = [clean_a, clean_b, transposed, dropped_in]
    # Transposition "isn't just" vs "just isn't" must NOT flag dropped_word
    assert not any(s.startswith("dropped_word") for s in _detect_take_stumbles(transposed.words, cluster))
    # Genuine dropped "in" between "comes" and "distribution" MUST be caught
    st_dropped = _detect_take_stumbles(dropped_in.words, cluster)
    assert "dropped_word_between:comes_distribution" in st_dropped

    # Spoken stumble bigrams
    stumbled = _words("So don't just build it because product without and distribution is just an hobby.")
    st = _detect_take_stumbles(stumbled, [TakeInput("t9", "/tmp/9.mp4", stumbled, 5.0, 0)])
    assert "stumble:without_and" in st
    assert "stumble:an_hobby" in st


def test_multi_take_selection_picks_best_takes_orders_story_and_drops_orphan():
    t_hook = TakeInput(
        "take_2", "/tmp/2.mp4",
        _words("You have a great business idea, but if nobody ever sees it, does it even exist?", start=0.35, source_id="take_2"),
        duration=5.3, order_index=1,
        visual_cues=VisualCueSummary(sharpness_mean=360.0, gesture_activity=6.0, camera_shake=6.0, duration=5.3),
        audio_cues=AudioCueSummary(snr_db=22.0, speech_start_sec=0.35, speech_end_sec=4.40, dead_tail_sec=0.90, silent_spans=((1.65, 2.10), (4.40, 5.20))),
    )
    t_body_abandoned = TakeInput(
        "take_4", "/tmp/4.mp4",
        _words("That's where the distribution comes in. Distribution just isn't about selling or ads.", source_id="take_4"),
        duration=7.1, order_index=3,
    )
    t_body_stumble = TakeInput(
        "take_7", "/tmp/7.mp4",
        _words("that's where the distribution comes distribution isn't just about selling or ads it's the entire system of how your product get from a brain to customer's hand", source_id="take_7"),
        duration=11.5, order_index=6,
    )
    t_body_best = TakeInput(
        "take_8", "/tmp/8.mp4",
        _words("that's where the distribution comes in distribution just isn't about selling or ads is the entire system of how your product get from your brain to customers hand", start=0.05, source_id="take_8"),
        duration=10.98, order_index=7,
        visual_cues=VisualCueSummary(sharpness_mean=420.0, gesture_activity=10.9, camera_shake=11.8, duration=10.98),
        audio_cues=AudioCueSummary(snr_db=20.4, speech_start_sec=0.15, speech_end_sec=9.90, dead_tail_sec=1.08, silent_spans=((1.30, 1.65), (8.95, 9.75))),
    )
    t_orphan = TakeInput(
        "take_5", "/tmp/5.mp4",
        _words("Thank you.", source_id="take_5"),
        duration=4.3, order_index=4,
    )
    t_close_stumble = TakeInput(
        "take_9", "/tmp/9.mp4",
        _words("So don't just build it, distribute it because product without and distribution is just an hobby.", source_id="take_9"),
        duration=7.0, order_index=8,
    )
    t_close_best = TakeInput(
        "take_10", "/tmp/10.mp4",
        _words("So don't just build it, because a product without distribution is just a hobby. Thanks for watching.", start=0.18, source_id="take_10"),
        duration=5.32, order_index=9,
        visual_cues=VisualCueSummary(sharpness_mean=330.0, gesture_activity=8.6, camera_shake=11.1, duration=5.32),
        audio_cues=AudioCueSummary(snr_db=18.0, speech_start_sec=0.20, speech_end_sec=4.30, dead_tail_sec=1.02, silent_spans=((0.90, 1.40), (4.30, 5.20))),
    )
    t_close_an_hobby = TakeInput(
        "take_11", "/tmp/11.mp4",
        _words("So don't just build it because a product without distribution is just an hobby. Thank you for watching.", source_id="take_11"),
        duration=6.21, order_index=10,
        visual_cues=VisualCueSummary(sharpness_mean=290.0, gesture_activity=8.5, camera_shake=12.1, tail_lean_in_start_sec=5.35, duration=6.21),
    )

    # Deliberately feed out of narrative order (body first, hook second)
    cut_map, scores = score_and_select_multi_takes([
        t_body_abandoned, t_hook, t_orphan, t_body_stumble, t_body_best, t_close_stumble, t_close_best, t_close_an_hobby
    ])

    selected_ids = [sp.source_id for sp in cut_map.spans]
    assert selected_ids == ["take_2", "take_8", "take_10"]

    # Orphan and inferior takes must be explicitly logged in rejected_takes
    rej_ids = {r["source_id"] for r in cut_map.rejected_takes}
    assert {"take_4", "take_5", "take_7", "take_9", "take_11"} <= rej_ids

    # Meaningful pause inside take_2 (1.65..2.10s) must be preserved
    assert any(0.40 <= p["duration"] <= 0.50 for p in cut_map.spans[0].kept_pauses)

    # Post-speech silence + click at 9.80s on take_8 must be trimmed (source_end < 9.5s)
    assert cut_map.spans[1].source_end < 9.5

    # Bidirectional source_map round-trip
    mid_cut_t = (cut_map.spans[1].cut_start + cut_map.spans[1].cut_end) / 2.0
    mapped = cut_map.cut_to_source(mid_cut_t)
    assert mapped is not None
    src_id, src_t = mapped
    assert src_id == "take_8"
    back_t = cut_map.source_to_cut(src_id, src_t)
    assert back_t == pytest.approx(mid_cut_t, abs=1e-3)
    # Rejected take returns None
    assert cut_map.source_to_cut("take_5", 1.0) is None

    # Transcript dict exposes source_map + per-word source timestamps
    tr = cut_map.to_transcript_dict()
    assert tr["source_map"]["spans"][0]["source_id"] == "take_2"
    assert all("source_start" in w and "source_end" in w for seg in tr["segments"] for w in seg["words"])


def test_single_take_removes_fuzzy_abandoned_restarts_and_preserves_meaningful_pauses():
    # Speaker starts, stumbles after 5 words, pauses 0.5s, then delivers full clean sentence
    ws = _words(
        "mic check one two so this is paper uh so this is paper boat zero dark roast let's go",
        start=0.2,
        step=0.25,
        gap_after={3: 0.45, 8: 0.50, 16: 0.42},
    )
    drop, notes = detect_single_take_drop_indices(ws)
    kept_words = [ws[i].word for i in range(len(ws)) if i not in drop]
    assert kept_words == ["so", "this", "is", "paper", "boat", "zero", "dark", "roast", "let's", "go"]
    assert any("mic_check" in n for n in notes)
    assert any("abandoned_restart" in n for n in notes)

    # Also verify longer full-sentence stumbled retake (16 words -> 17 clean words) inside a single take
    ws_long = _words(
        "So don't just build it distribute it because product without and distribution is just an hobby "
        "So don't just build it because a product without distribution is just a hobby thanks for watching",
        start=0.2,
        step=0.25,
        gap_after={15: 0.70},
    )
    drop_long, notes_long = detect_single_take_drop_indices(ws_long)
    kept_long = [ws_long[i].word for i in range(len(ws_long)) if i not in drop_long]
    assert kept_long == "So don't just build it because a product without distribution is just a hobby thanks for watching".split()
    assert any("abandoned_restart" in n for n in notes_long)

    # Verify plan_single_take_cut actually advances source_start past dropped opening words!
    cm_long = plan_single_take_cut(TakeInput("rough", "/tmp/rough.mp4", ws_long, duration=12.0))
    assert len(cm_long.spans) == 1
    assert cm_long.spans[0].source_start > 4.0  # first 16 words (~4.7s) were dropped!

    # Also verify take_edit.plan() inherits fuzzy abandoned-restart removal + timeline() keeps source_start/end
    w_dicts = [{"word": w.word, "start": w.start, "end": w.end} for w in ws]
    keep = take_edit.plan(w_dicts, {}, lambda *_: [])
    assert [w_dicts[i]["word"] for i in keep] == kept_words
    ranges, segments, dur = take_edit.timeline(w_dicts, keep, 0.0, 10.0)
    assert len(ranges) == 1
    assert segments[0]["source_start"] == pytest.approx(ranges[0][0], abs=1e-4)
    assert all("source_start" in w and "source_end" in w for w in segments[0]["words"])


def test_single_take_restraint_and_dead_air_compression():
    # 1) Clean single take with natural 0.40s pauses and NO mistakes -> kept in ONE span, no micro-jumps
    clean_words = _words(
        "I am here with Chirag Maru and he won the olympiad and will win this year",
        start=0.05, step=0.30, gap_after={5: 0.35, 11: 0.40},
    )
    clean_take = TakeInput(
        "clip_12", "/tmp/12.mp4", clean_words, duration=6.0,
        audio_cues=AudioCueSummary(
            snr_db=27.0, speech_start_sec=0.0, speech_end_sec=5.95,
            silent_spans=((1.85, 2.20), (3.95, 4.35)),
        ),
    )
    cm_clean = plan_single_take_cut(clean_take)
    assert len(cm_clean.spans) == 1
    assert len(cm_clean.spans[0].kept_pauses) == 2

    # 2) Single take with genuine 2.2s dead air gap -> splits into 2 spans and removes ~1.9s of dead air
    gapped_words = _words(
        "First sentence ends right here. Second sentence starts after dead air.",
        start=0.2, step=0.28, gap_after={4: 2.20},
    )
    gapped_take = TakeInput(
        "clip_gap", "/tmp/gap.mp4", gapped_words, duration=6.5,
        audio_cues=AudioCueSummary(
            snr_db=24.0, speech_start_sec=0.2, speech_end_sec=5.6,
            silent_spans=((1.60, 3.80),),
        ),
    )
    cm_gap = plan_single_take_cut(gapped_take)
    assert len(cm_gap.spans) == 2
    assert cm_gap.cut_duration < cm_gap.total_raw_duration - 1.5


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_build_narrative_cut_end_to_end_ffmpeg_assembly(tmp_path: Path):
    def _make_clip(name: str, dur: float, freq: int, color: str) -> Path:
        p = tmp_path / name
        subprocess.run(
            [
                "ffmpeg", "-nostdin", "-v", "error", "-y",
                "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={dur}",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", str(p),
            ],
            check=True,
            timeout=30,
        )
        return p

    v_bad = _make_clip("bad.mp4", 2.0, 300, "red")
    v_good = _make_clip("good.mp4", 3.0, 440, "blue")
    v_close = _make_clip("close.mp4", 2.5, 520, "green")

    t_bad = {"segments": [{"words": [{"word": w, "start": 0.2 + i * 0.25, "end": 0.4 + i * 0.25} for i, w in enumerate("You have a great".split())]}]}
    t_good = {"segments": [{"words": [{"word": w, "start": 0.2 + i * 0.25, "end": 0.4 + i * 0.25} for i, w in enumerate("You have a great business idea today".split())]}]}
    t_close = {"segments": [{"words": [{"word": w, "start": 0.2 + i * 0.25, "end": 0.4 + i * 0.25} for i, w in enumerate("So don't just build it thanks for watching".split())]}]}

    out_mp4 = tmp_path / "assembled.mp4"
    out_map = tmp_path / "decisions.json"
    report = build_narrative_cut(
        [
            {"source_id": "take_bad", "video": str(v_bad), "transcript": t_bad},
            {"source_id": "take_good", "video": str(v_good), "transcript": t_good},
            {"source_id": "take_close", "video": str(v_close), "transcript": t_close},
        ],
        out_mp4,
        output_map_json=out_map,
        analyze_media=True,
    )

    assert report["ok"] is True
    assert out_mp4.exists() and out_mp4.stat().st_size > 2000
    assert out_map.exists()
    assert [sp["source_id"] for sp in report["source_map"]["spans"]] == ["take_good", "take_close"]
    assert report["render"]["av_sync_delta_ms"] <= 65.0
    assert any(r["source_id"] == "take_bad" for r in report["source_map"]["rejected_takes"])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_cut_preserves_delayed_audio_start_and_trims_inside_the_delay(tmp_path: Path):
    import numpy as np

    raw = tmp_path / "offset.mov"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=160x90:rate=30:duration=2",
        "-itsoffset", "0.160", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.8",
        "-c:v", "libx264", "-c:a", "pcm_s16le", str(raw),
    ], check=True)
    starts = (0.0, 0.10, 0.30)
    spans = tuple(CutSpan(str(i), "camera", str(raw), start, start + .5, i * .5, (i + 1) * .5)
                  for i, start in enumerate(starts))
    out = tmp_path / "cut.mp4"
    info = assemble_narrative_cut(SourceCutMap(cut_duration=1.5, spans=spans), out, normalize_audio=False)
    assert info["ok"]
    pcm = np.frombuffer(subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "48000", "-f", "f32le", "-",
    ]), dtype="<f4")
    for i, start in enumerate(starts):
        span = pcm[i * 24000:(i + 1) * 24000]
        onset = np.flatnonzero(np.abs(span) > .025)[0] / 48000
        assert onset == pytest.approx(max(0, .160 - start), abs=.020)
