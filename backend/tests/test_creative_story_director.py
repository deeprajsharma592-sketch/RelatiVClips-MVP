"""Targeted tests for the 5 Creative Director upgrades:
  1. Whole-story StoryPlan before scenes + long-transcript ending preservation + choices affecting rendered scenes.
  2. Dynamic intensity, meaning-driven transitions (cut/crossfade/dip_dark/dip_paper), adaptive speaker presence.
  3. Optional visual callbacks vs. earned restraint + quiet/reflective SFX suppression.
  4. Time-aligned semantic VLM observations, disk caching, protected moments, honest unavailable VLM fallback,
     and strict separation of unseen reference URL/notes vs analyzed reference content.
  5. Relevance-selected lightweight editorial principles.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from backend.pipeline.unified_edit import (
    AssetRef,
    DirectorBrief,
    SemanticFrameObservation,
    SemanticVisionSummary,
    StoryPlan,
    build_story_transcript_context,
    compute_adaptive_speaker_target,
    extract_semantic_frame_observations,
    plan_unified_edit,
    run_deterministic_qa,
    select_relevant_principles,
)
from backend.pipeline.unified_edit.audio_polish import derive_audio_plan
from backend.pipeline.unified_edit.compositor import render_unified_timeline
from backend.pipeline.unified_edit.director import build_director_prompt
from backend.pipeline.unified_edit.schema import timeline_from_dict


@pytest.fixture(autouse=True)
def _isolate_offline_director_env(monkeypatch):
    """Ensure offline unit tests never accidentally hit live JarvisLabs API when local .env has keys."""
    for var in ("EDIT_GO_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(var, raising=False)


def _make_words(text: str, *, step: float = 0.28, start: float = 0.1) -> tuple[dict, dict]:
    toks = text.split()
    words = []
    t = start
    for w in toks:
        words.append({"word": w, "start": round(t, 3), "end": round(t + step * 0.85, 3), "source_id": "take_1", "source_start": round(t, 3), "source_end": round(t + step * 0.85, 3)})
        t += step
    dur = round(t + 0.2, 3)
    sm = {
        "version": "1.0",
        "total_raw_duration": dur,
        "cut_duration": dur,
        "spans": [{"span_id": "span_1", "source_id": "take_1", "source_path": "/tmp/t1.mp4", "source_start": 0.0, "source_end": dur, "cut_start": 0.0, "cut_end": dur, "kept_pauses": []}],
        "words": words,
    }
    tr = {"language": "en", "duration_s": dur, "text": text, "segments": [{"start": start, "end": dur, "words": words}], "source_map": sm}
    return tr, sm


def test_long_transcript_preserves_ending_and_story_plan_choices_drive_rendered_scenes():
    # 1) Long recording (>600 words): verify ending payoff is GUARANTEED present in prompt!
    long_text = (
        "You have a great business idea, but if nobody sees it does it exist? "
        + " ".join(f"explanation_word_{i}" for i in range(560))
        + " So remember the final twist: distribution turns quiet craft into lasting impact."
    )
    tr_long, sm_long = _make_words(long_text, step=0.25)
    ctx = build_story_transcript_context(sm_long["words"])
    assert ctx["truncated_middle"] is True
    assert "distribution turns quiet craft into lasting impact" in ctx["ending_text"]
    assert any(w["w"] == "impact." for w in ctx["tail_words"])

    prompt = build_director_prompt(
        duration=sm_long["cut_duration"],
        words=sm_long["words"],
        source_map=sm_long,
        frames_summary=None,
        brief=DirectorBrief(
            reference_url="https://example.com/reel/123",
            reference_notes="Fast opening, calm ending",
        ),
        memory=None,
        available_assets={},
        semantic_vision=None,
    )
    assert "lasting impact." in prompt
    assert "metadata_only_unseen" in prompt
    assert "Never claim to understand or copy unseen reference frames" in prompt
    assert "Semantic VLM observations are UNAVAILABLE" in prompt
    assert "NOT a rigid floor" in prompt

    # Distinct analyzed reference state when actual analyzed reference data IS provided
    prompt_analyzed = build_director_prompt(
        duration=sm_long["cut_duration"],
        words=sm_long["words"],
        source_map=sm_long,
        frames_summary=None,
        brief=DirectorBrief(
            reference_url="https://example.com/reel/123",
            reference_analysis={"pacing": "reflective_closing", "avg_shot_sec": 3.2},
        ),
        memory=None,
        available_assets={},
        semantic_vision=None,
    )
    assert '"status":"analyzed"' in prompt_analyzed
    assert "reflective_closing" in prompt_analyzed

    # 2) Changing StoryPlan choices concretely alters rendered scenes, transitions, and callbacks!
    story_text = (
        "You have a great business idea, but if nobody ever sees it, does it even exist? "
        "That is where distribution comes in. Distribution is the entire system from your brain to customer hand. "
        "So do not just build it, because a product without distribution is just a hobby. Thanks for watching."
    )
    tr, sm = _make_words(story_text, step=0.30)
    dur = sm["cut_duration"]

    # StoryPlan A: callback enabled + dip_dark shift + NO protected mid beat
    plan_a = StoryPlan(
        core_message="Distribution turns an idea into a business",
        desired_viewer_feeling="urgent clarity",
        attention_shifts=({"at_sec": round(dur * 0.65, 2), "from_phase": "body", "to_phase": "closing", "meaning": "truth", "transition_style": "dip_dark"},),
        visual_metaphor={"concept": "dark closed storefront", "motifs": ["dark closed storefront at night"], "where_used": "mid"},
        protected_moments=(),
        opening_ending_relationship={"opening_hook": "idea", "ending_payoff": "hobby", "callback_eligible": True, "callback_motif": "storefront"},
        intensity_curve=({"start": 0.0, "end": dur * 0.65, "level": "peak"}, {"start": dur * 0.65, "end": dur, "level": "reflective"}),
        target_speaker_presence=0.45,
        editorial_principles_selected=("opening_motif_callback", "pace_shift_for_reflection"),
    )
    # StoryPlan B: callback disabled + ALL middle beats protected human moments + quiet intensity
    plan_b = StoryPlan(
        core_message="Quiet personal reflection",
        desired_viewer_feeling="warm calm",
        attention_shifts=(),
        visual_metaphor=None,
        protected_moments=({"start": 0.0, "end": dur, "kind": "human_expression", "reason": "authentic face-to-camera delivery"},),
        opening_ending_relationship={"opening_hook": "idea", "ending_payoff": "hobby", "callback_eligible": False, "callback_motif": ""},
        intensity_curve=({"start": 0.0, "end": dur, "level": "quiet"},),
        target_speaker_presence=0.95,
        editorial_principles_selected=("earned_visual_restraint",),
    )

    res_a = plan_unified_edit(session_id="sa", title="A", transcript=tr, source_map=sm, story_plan_override=plan_a, allow_offline_fixture=True)
    res_b = plan_unified_edit(session_id="sb", title="B", transcript=tr, source_map=sm, story_plan_override=plan_b, allow_offline_fixture=True)

    # Plan A produces a callback scene + dip_dark transition + non-speaker beats
    assert any(sc.params.get("callback_of") == "scene_1" for sc in res_a.timeline.scenes)
    assert any(sc.params.get("transition_in") == "dip_dark" for sc in res_a.timeline.scenes)
    assert any(sc.primitive != "speaker_camera" for sc in res_a.timeline.scenes)
    assert res_a.timeline.metadata["story_plan"]["core_message"] == "Distribution turns an idea into a business"

    # Plan B protects the entire human delivery -> 100% speaker_camera, zero callbacks, quiet intensity!
    assert all(sc.primitive == "speaker_camera" for sc in res_b.timeline.scenes)
    assert not any(sc.params.get("callback_of") for sc in res_b.timeline.scenes)
    assert all(sc.params.get("intensity") == "quiet" for sc in res_b.timeline.scenes)


def test_adaptive_camera_presence_permits_full_archive_stretches_and_restraint(tmp_path: Path):
    text = (
        "Last year we started in a tiny room with three prototypes. "
        "Then we shipped our first hundred orders from our hallway floor. "
        "Then ten thousand customers wrote back telling us what changed. "
        "And this year we finally opened our own studio space."
    )
    tr, sm = _make_words(text, step=0.32)
    archive = []
    for i in range(1, 5):
        p = tmp_path / f"archive_{i}.jpg"
        p.write_bytes(b"\xff\xd8\xff" + b"\x00" * 64)
        archive.append(AssetRef(asset_id=f"arch_{i}", path=str(p), provider="creator_approved", license="creator_owned"))

    # Adaptive target drops below 55% when creator supplies real archive evidence!
    target = compute_adaptive_speaker_target(
        content_type="personal_brand", visual_density="balanced",
        protected_moments=(), duration=sm["cut_duration"], approved_asset_count=len(archive),
    )
    assert target < 0.50

    res_arch = plan_unified_edit(
        session_id="s_archive",
        title="Creator Archive Journey",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(content_type="personal_brand", approved_assets=archive),
        allow_offline_fixture=True,
    )
    assert res_arch.ok is True
    assert res_arch.qa_report.passed is True
    speaker_dur = sum(sc.end - sc.start for sc in res_arch.timeline.scenes if sc.primitive == "speaker_camera")
    # Archive stretches genuinely permitted below the old 55% hard floor!
    assert speaker_dur / res_arch.timeline.duration < 0.55
    assert "archive_scale_montage" in res_arch.story_plan.editorial_principles_selected

    # Conversely, casual personal claim WITHOUT archive stays restrained (>75% speaker) & never selects archive_scale_montage
    casual_text = "I am here with Chirag Maru and he is International Maths Olympiad winner of 2017 and I think he will win this year."
    tr_c, sm_c = _make_words(casual_text, step=0.35)
    res_casual = plan_unified_edit(
        session_id="s_casual",
        title="Casual Restraint",
        transcript=tr_c,
        source_map=sm_c,
        brief=DirectorBrief(content_type="personal_brand"),
        allow_offline_fixture=True,
    )
    assert res_casual.ok is True
    sp_c = sum(sc.end - sc.start for sc in res_casual.timeline.scenes if sc.primitive == "speaker_camera")
    assert sp_c / res_casual.timeline.duration >= 0.75
    assert "archive_scale_montage" not in res_casual.story_plan.editorial_principles_selected
    assert res_casual.story_plan.opening_ending_relationship["callback_eligible"] is False
    assert not any(sc.params.get("callback_of") for sc in res_casual.timeline.scenes)


def test_semantic_vlm_caching_product_protection_honest_unavailable_and_quiet_sfx(tmp_path: Path):
    text = "so this is paper boat zero dark roast and it has 75 mg of caffeine and it will charge you up let's go"
    tr, sm = _make_words(text, step=0.38)
    fake_vid = tmp_path / "coffee.mp4"
    # Create tiny valid synthetic video if ffmpeg available, else pass non-existent path for injected vlm
    use_real_file = False
    if shutil.which("ffmpeg"):
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=160x160:r=10:d={sm['cut_duration'] + 0.5:.1f}", str(fake_vid)],
            check=True,
            timeout=20,
        )
        use_real_file = True

    calls = {"n": 0}

    def fake_vlm(jpeg_bytes: bytes, t_cut: float, hint: str) -> dict:
        calls["n"] += 1
        return {
            "visible_product": "Paper Boat Zero dark roast coffee can" if 2.5 <= t_cut <= 7.0 else None,
            "gestures": ["pointing at coffee can"] if 2.5 <= t_cut <= 7.0 else ["smiling"],
            "expression": "excited" if t_cut > 7.0 else "focused",
            "demonstration_active": 2.5 <= t_cut <= 7.0,
            "important_action": "holding coffee can to camera",
            "framing_note": "3:4 portrait mirrored can on left",
            "protected_moment_candidate": True,
            "confidence": 0.91,
            "uncertainty_note": "",
        }

    cache_dir = tmp_path / "vlm_cache"
    sem1 = extract_semantic_frame_observations(
        fake_vid if use_real_file else tmp_path / "missing.mp4",
        duration=sm["cut_duration"],
        source_map=sm,
        words=sm["words"],
        max_frames=4,
        cache_dir=cache_dir if use_real_file else None,
        vlm_fn=fake_vlm,
    )
    assert sem1.available is True
    assert len(sem1.observations) == 4
    assert all(o.source_id == "take_1" for o in sem1.observations)
    assert any(o.visible_product and "Paper Boat" in o.visible_product for o in sem1.observations)

    # Second call with same file + cache_dir MUST be a cache hit (zero extra VLM calls!)
    if use_real_file:
        first_calls = calls["n"]
        sem2 = extract_semantic_frame_observations(
            fake_vid, duration=sm["cut_duration"], source_map=sm, words=sm["words"],
            max_frames=4, cache_dir=cache_dir, vlm_fn=fake_vlm,
        )
        assert sem2.cache_hit is True and sem2.status == "cached_vlm"
        assert calls["n"] == first_calls

    # Feed semantic observations into Phase 3: product demo beat MUST NOT be buried under full_bleed_broll!
    res = plan_unified_edit(
        session_id="s_coffee_sem",
        title="Coffee Semantic",
        transcript=tr,
        source_map=sm,
        semantic_vision=sem1,
        brief=DirectorBrief(content_type="product_showcase"),
        allow_offline_fixture=True,
    )
    assert res.ok is True
    assert not any(sc.primitive == "full_bleed_broll" for sc in res.timeline.scenes)
    assert res.timeline.metadata["semantic_vision_status"] == sem1.status
    # Numeric 75 mg during protected product demo uses non-occluding card_over_speaker split_overlay!
    assert any(sc.primitive == "split_overlay" and sc.params.get("layout") == "card_over_speaker" for sc in res.timeline.scenes)

    # Honest unavailable VLM fallback: raises ConnectionError -> returns available=False with zero fabricated obs
    def failing_vlm(_b: bytes, _t: float, _h: str) -> dict:
        raise ConnectionError("Ollama unreachable")

    sem_fail = extract_semantic_frame_observations(
        tmp_path / "missing.mp4", duration=8.0, source_map=sm, vlm_fn=failing_vlm
    )
    assert sem_fail.available is False
    assert sem_fail.status == "unavailable"
    assert sem_fail.observations == ()
    assert "Ollama unreachable" in sem_fail.unavailable_reason

    # Quiet / reflective intensity suppresses SFX cues in audio_polish.build_audio_mix_plan
    tl_quiet = timeline_from_dict({
        "title": "Quiet Check",
        "duration": 6.0,
        "scenes": [
            {"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 2.0, "params": {"intensity": "steady"}},
            {"id": "s2", "primitive": "kinetic_typo", "start": 2.0, "end": 4.0, "params": {"surface": "paper", "hero": "Pause", "intensity": "reflective"}},
            {"id": "s3", "primitive": "speaker_camera", "start": 4.0, "end": 6.0, "params": {"intensity": "quiet"}},
        ],
    })
    mix = derive_audio_plan(tl_quiet)
    assert len(mix.cues) == 0  # Reflective kinetic_typo cue suppressed!


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_meaning_driven_transitions_render_cleanly(tmp_path: Path):
    src = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=360x640:r=30:d=3.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(src),
        ],
        check=True,
        timeout=30,
    )
    tl = timeline_from_dict({
        "title": "Transition Proof",
        "width": 540,
        "height": 960,
        "fps": 30,
        "duration": 3.0,
        "scenes": [
            {"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 1.0, "params": {"transition_in": "cut", "intensity": "rising"}},
            {"id": "s2", "primitive": "kinetic_typo", "start": 1.0, "end": 2.0, "params": {"surface": "paper", "kicker": "SHIFT", "hero": "Pause", "transition_in": "dip_dark", "intensity": "reflective"}},
            {"id": "s3", "primitive": "speaker_camera", "start": 2.0, "end": 3.0, "params": {"transition_in": "dip_paper", "intensity": "quiet"}},
        ],
    })
    out = tmp_path / "trans.mp4"
    res = render_unified_timeline(tl, src, out, polish_audio=True)
    assert res.ok is True
    assert res.av_sync_delta_ms <= 50.0
    assert out.is_file() and out.stat().st_size > 3000


def test_partial_vlm_timeout_and_unavailable_vlm_protect_product_visibility(tmp_path: Path):
    text = "so this is paper boat zero dark roast and it has 75 mg of caffeine and it will charge you up let's go"
    tr, sm = _make_words(text, step=0.38)

    # 1) Partial VLM timeout: frame 0 sees product, frames 1 & 2 time out -> bails after 2 consecutive timeouts!
    calls = {"n": 0}

    def flaky_timeout_vlm(_b: bytes, t_cut: float, _h: str) -> dict:
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "visible_product": "paper boat zero",
                "gestures": ["holding"],
                "expression": "smiling",
                "demonstration_active": True,
                "protected_moment_candidate": True,
                "confidence": 0.9,
            }
        raise TimeoutError("Read timed out waiting for Ollama VLM")

    sem_partial = extract_semantic_frame_observations(
        tmp_path / "missing.mp4",
        duration=sm["cut_duration"],
        source_map=sm,
        words=sm["words"],
        max_frames=5,
        vlm_fn=flaky_timeout_vlm,
    )
    assert sem_partial.available is True
    assert sem_partial.partial is True
    assert sem_partial.timed_out_frames == 2
    assert calls["n"] == 3  # 1 success + 2 consecutive timeouts -> bailed early instead of stalling on 5!

    # Partial timeout on product clip extends conservative product protection -> non-occluding card_over_speaker!
    res_partial = plan_unified_edit(
        session_id="s_partial_prod",
        title="Partial Timeout Coffee",
        transcript=tr,
        source_map=sm,
        semantic_vision=sem_partial,
        brief=DirectorBrief(content_type="product_showcase"),
        allow_offline_fixture=True,
    )
    assert res_partial.ok is True
    assert any(pm.get("source_id") == "vlm_partial_timeout_guard" for pm in res_partial.story_plan.protected_moments)
    assert any(sc.primitive == "split_overlay" and sc.params.get("layout") == "card_over_speaker" for sc in res_partial.timeline.scenes)
    assert not any(sc.primitive == "concept_diagram" for sc in res_partial.timeline.scenes)

    # 2) Completely unavailable VLM on product_showcase clip -> STILL protects product visibility!
    sem_down = SemanticVisionSummary(available=False, status="unavailable", unavailable_reason="ollama_timeout")
    res_down = plan_unified_edit(
        session_id="s_down_prod",
        title="Unavailable VLM Coffee",
        transcript=tr,
        source_map=sm,
        semantic_vision=sem_down,
        brief=DirectorBrief(content_type="product_showcase"),
        allow_offline_fixture=True,
    )
    assert res_down.ok is True
    assert any(pm.get("source_id") == "vlm_unavailable_guard" for pm in res_down.story_plan.protected_moments)
    assert any(sc.primitive == "split_overlay" and sc.params.get("layout") == "card_over_speaker" for sc in res_down.timeline.scenes)
    assert not any(sc.primitive == "full_bleed_broll" for sc in res_down.timeline.scenes)

    prompt_down = build_director_prompt(
        duration=sm["cut_duration"],
        words=sm["words"],
        source_map=sm,
        frames_summary=None,
        brief=DirectorBrief(content_type="product_showcase"),
        memory=None,
        available_assets={},
        semantic_vision=sem_down,
    )
    assert "conservatively protect product visibility" in prompt_down


def test_live_deepseek_json_aliases_normalized_cleanly():
    """Regression test for real-world aliases emitted by live deepseek-v4.1-flash-1214."""
    tr, sm = _make_words("you have a great idea distribution is the whole system not ads", step=0.35)
    dur = sm["cut_duration"]

    def fake_live_deepseek(_prompt: str) -> str:
        return json.dumps({
            "title": "Alias Proof",
            "duration": dur,
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "art_direction": {
                "preset": "minimal_editorial",
                "palette": {"background": "#F4F1EA", "ink": "#1C1B19", "accent": "#C8553D", "muted": "#8A857C"},
                "typography": {"kicker": "uppercase prose note"},
            },
            "camera_tracks": [{"start": 0.0, "end": dur, "motion": "static", "fit_mode": "contain", "caption_y": 0.72}],
            "captions": [{"start": 0.0, "end": round(dur / 2, 2), "text": "You have a great business idea", "hero_size": "large"}],
            "scenes": [
                {
                    "id": "s1",
                    "type": "speaker_camera",
                    "start": 0.0,
                    "end": round(dur / 2, 2),
                    "intensity": "rising",
                    "transition_in": "cut",
                    "params": {"motion": "static"},
                },
                {
                    "id": "s2",
                    "type": "kinetic_typo",
                    "start": round(dur / 2, 2),
                    "end": dur,
                    "intensity": "peak",
                    "transition_in": "dip_paper",
                    "params": {
                        "surface": "white",
                        "hero_size": "large",
                        "lines": [
                            {"text": "NOT ADS", "style": "strike", "size": "medium", "y_norm": 0.44, "at_rel": 0.0},
                            {"text": "THE SYSTEM", "style": "accent", "size": "large", "y_norm": 0.58, "at_rel": 0.2},
                        ],
                    },
                },
            ],
        })

    res = plan_unified_edit(
        session_id="s_alias_norm",
        title="Alias Proof",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(prompt=""),
        request_fn=fake_live_deepseek,
        allow_offline_fixture=False,
    )
    assert res.ok is True
    assert res.timeline.camera_tracks[0].motion == "none"
    assert res.timeline.camera_tracks[0].fit_mode == "fit_width"
    assert res.timeline.scenes[0].primitive == "speaker_camera"
    assert res.timeline.scenes[0].params["motion"] == "none"
    assert res.timeline.scenes[1].primitive == "kinetic_typo"
    assert res.timeline.scenes[1].params["surface"] == "paper"
    assert isinstance(res.timeline.scenes[1].params["hero_size"], int)
    assert res.timeline.scenes[1].params["lines"][0]["stroke_kind"] == "strike"
    assert res.timeline.captions[0].lead == "You have a great"
    assert res.timeline.captions[0].hero == "business idea"
    assert isinstance(res.timeline.scenes[1].params["lines"][1]["size"], int)


