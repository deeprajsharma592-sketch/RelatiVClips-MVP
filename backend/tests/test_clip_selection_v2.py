import json

import pytest

from backend.taste.icl import transcript_windows, build_relativsauce_prompt, _parse_v2_clips
from backend.taste.selector import scout_transcript, story_metadata
from backend.segmentation.length_policy import apply_length_policy


def segments(n=1001):
    return [dict(start=i*3, end=i*3+3, text=f'Speaker tells complete story {i}.', speaker='B') for i in range(n)]


def test_all_segments_reach_scout():
    seen = set()
    def generate(prompt):
        window = json.loads(prompt.split('\n', 1)[1])
        seen.update(s['start'] for s in window)
        return '{"clips": []}'
    scout_transcript(segments(), generate)
    assert seen == {s['start'] for s in segments()}


def test_windows_overlap_and_late_lines_parse():
    windows = list(transcript_windows(segments()))
    assert windows[0][-1] in windows[1]
    prompt = build_relativsauce_prompt(segments(), [], {})
    assert 'L1000|3000.000|B|' in prompt
    clips = _parse_v2_clips([{'start_line': 'L0994', 'end_line': 'L1000', 'niche': 'science',
                             'content_type': 'explanation', 'story_plan': {'payoff': 'answer'}}], segments())
    assert clips[0]['end'] == 3003
    assert clips[0]['niche'] == 'science'
    assert clips[0]['story_plan']['payoff'] == 'answer'


def test_clip_length_enforces_30s_hard_min():
    rejected, error = apply_length_policy({'start': 50, 'end': 70})
    assert rejected is None and error is not None
    clip, error = apply_length_policy({'start': 50, 'end': 84})
    assert error is None and clip['duration_s'] == 34


def test_offline_scout_and_metadata():
    result = scout_transcript(segments(20), lambda _: '')
    assert result and result[-1]['end'] == 60
    assert set(story_metadata({})['story_plan']) == {'hook', 'arc', 'payoff', 'speaker_focus', 'visual_style'}


def test_staged_scout_uses_relativsauce_contract_and_returns_edit_handoff():
    from backend.taste.icl import SCOUT_PROMPT_MARKER
    from backend.taste.staged_selection import scout_candidates

    seen = []
    response = {'clips': [{
        'start': 0, 'end': 36, 'score': 78,
        'hook': 'I nearly lost the company.',
        'payoff': 'That failure saved the next launch.',
        'reason': 'A complete reversal with a clear lesson.',
        'content_type': 'confession', 'niche': 'founders',
        'story_plan': {'hook': 'failure', 'arc': 'rebuild', 'payoff': 'lesson'},
        'edit_context': {
            'cold_open': 'I nearly lost the company.',
            'must_keep': ['the failed launch'],
            'removable_context': ['the greeting'],
            'emotional_curve': ['failure', 'recovery', 'lesson'],
            'visual_opportunities': ['show the launch timeline'],
            'caption_anchors': ['lost the company'],
            'pacing': 'building', 'audio_notes': [], 'risk_flags': [],
        },
    }]}

    def generate(prompt):
        seen.append(prompt)
        return json.dumps(response)

    result = scout_candidates(
        segments(12), requested_count=1, generate=generate,
        video_meta={'title': 'Founder story', 'duration_s': 36, 'niche': 'business'},
    )
    assert SCOUT_PROMPT_MARKER in seen[0]
    assert '"request_context"' in seen[0] and 'Founder story' in seen[0]
    assert '"edit_context"' in seen[0]
    assert result[0]['edit_context']['must_keep'] == ['the failed launch']


def test_staged_scout_survives_malformed_or_failed_windows():
    from backend.taste.staged_selection import scout_candidates

    reports = []
    result = scout_candidates(
        segments(12), requested_count=1,
        generate=lambda _prompt: '{"clips": [{"start": 0,',
        report=reports.append,
    )
    assert result == []
    assert any("Scout request 1 unavailable (JSONDecodeError)" in r for r in reports)

    def timeout(_prompt):
        raise TimeoutError("gateway timeout")

    result = scout_candidates(segments(12), requested_count=1, generate=timeout)
    assert result == []
    assert scout_candidates(
        segments(12), requested_count=1, generate=lambda _prompt: "[]"
    ) == []


def test_staged_scout_strips_code_fences():
    from backend.taste.staged_selection import scout_candidates

    fenced = '```json\n{"clips": [{"start": 0, "end": 30, "score": 70}]}\n```'
    result = scout_candidates(
        segments(12), requested_count=1, generate=lambda _prompt: fenced
    )
    assert len(result) == 1 and result[0]["score"] == 70


def test_story_metadata_preserves_edit_context():
    metadata = story_metadata({
        'hook': 'Exact opening',
        'edit_context': {'must_keep': ['proof'], 'caption_anchors': ['exact phrase'], 'pacing': 'building'},
    })
    assert metadata['edit_context']['cold_open'] == 'Exact opening'
    assert metadata['edit_context']['must_keep'] == ['proof']
    assert metadata['edit_context']['caption_anchors'] == ['exact phrase']
    assert metadata['edit_context']['pacing'] == 'building'


def test_scout_uses_configured_editor_endpoint(monkeypatch):
    import engine_config
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.setenv('EDIT_LLM_API_KEY', 'test')
    monkeypatch.setenv('EDIT_LLM_BASE_URL', 'https://example.test/v1')
    monkeypatch.setenv('EDIT_LLM_MODEL', 'test-model')
    config = engine_config.llm_config('scout')
    assert config.model == 'test-model' and config.base_url == 'https://example.test/v1'
    assert engine_config.llm_config('critic').model == 'deepseek-v4.1-flash-1017'


def test_picks_preserve_score_and_story_plan():
    from backend.taste.icl import parse_moment_response
    result = parse_moment_response(json.dumps({'picks': [{'moment_index': 1, 'start': 10, 'end': 30,
        'score': 32, 'niche': 'founders', 'content_type': 'confession',
        'hook_quote': 'I lost everything', 'payoff_quote': 'I rebuilt it',
        'story_plan': {'arc': 'loss then recovery'}}]}))
    assert result[0]['score'] == 32
    assert result[0]['story_plan']['arc'] == 'loss then recovery'
    assert result[0]['payoff_text'] == 'I rebuilt it'


def test_check_pass_calls_model_and_falls_back_on_failure():
    from backend.segmentation.check_pass import run_clip_check_pass
    candidate = {'start': 0, 'end': 35, 'snippet': 'Building this company taught me how to handle failure and finally make a product customers love.'}
    seen = []
    def verify(prompt):
        seen.append(prompt)
        return '{"verdict":"pass","issues":[]}'
    passed, _ = run_clip_check_pass(dict(candidate), [], verify)
    assert passed and len(seen) == 1
    def broken(prompt):
        raise OSError('offline')
    passed, _ = run_clip_check_pass(dict(candidate), [], broken)
    assert passed


def test_exact_payoff_trims_post_punch_spillover():
    from backend.segmentation.refinement import refine_clip_candidate
    from backend.segmentation.units import NarrativeUnit
    units = [NarrativeUnit(0, 0, 10, 'I made a huge bet on this business.'),
             NarrativeUnit(1, 10, 20, 'The company finally made a million dollars.'),
             NarrativeUnit(2, 20, 28, 'Anyway let us talk about the weather.')]
    result, error = refine_clip_candidate({'start': 0, 'end': 28,
        'payoff_text': 'The company finally made a million dollars.'}, units)
    assert error is None and result['end'] == 20


@pytest.mark.parametrize("failure", ["truncated", "timeout", "empty", "empty_list", "no_reserves"])
def test_moment_pipeline_checks_reserves_on_director_failure(monkeypatch, tmp_path, failure):
    from backend.pipeline.moment_detector import Moment
    from backend.routers import youtube_router
    import backend.signals as signals_mod
    import backend.taste.selector as selector_mod
    import backend.taste.staged_selection as staged_mod
    import backend.pipeline.cache as cache_mod
    import backend.pipeline.critic as critic_mod

    fake_video = tmp_path / "clip.mp4"
    fake_video.write_bytes(b"mp4data")

    monkeypatch.setattr(signals_mod, "fetch_youtube_replay_signal", lambda _url: None)
    monkeypatch.setattr(selector_mod, "scout_transcript", lambda segs, **kw: [])
    monkeypatch.setattr(staged_mod, "scout_generate", lambda _prompt: '{"clips": []}')
    calls = []

    def director(prompt, provider_override=None):
        calls.append(prompt)
        if failure == "empty_list":
            return '{"status":"ok","clips":[]}', "mock"
        if failure == "timeout":
            raise TimeoutError("private provider details")
        return ("" if failure == "empty" else '{"status":"ok","clips":[{"start_line":', "mock")

    monkeypatch.setattr(staged_mod, "director_generate", director)
    monkeypatch.setattr(cache_mod, "get_cached_segment", lambda *_a, **_kw: fake_video)
    monkeypatch.setattr(
        critic_mod,
        "run_critic_loop",
        lambda **kw: {
            "file_path": str(fake_video),
            "duration_s": 25.0,
            "start": kw["clip"]["start"],
            "end": kw["clip"]["end"],
        },
    )

    moments = [
        Moment(index=1, start=10.0, end=35.0, signal_type="density", score=0.82, snippet="First moment in the talk with plenty of words."),
        Moment(index=2, start=60.0, end=88.0, signal_type="density", score=0.79, snippet="Second distinct moment later in the video."),
    ]
    info = {
        "duration_s": 120.0,
        "source": "captions",
        "transcript": {
            "video_id": "vid123",
            "title": "Test talk",
            "language": "en",
            "segments": [
                {"start": 10.0, "end": 35.0, "text": "First moment in the talk with plenty of words."},
                {"start": 60.0, "end": 88.0, "text": "Second distinct moment later in the video."},
            ],
        },
    }

    kwargs = dict(
        url="https://youtu.be/test123",
        task_id="task-fallback-test",
        moments=moments,
        top_for_surgery=moments,
        prompt="unused",
        video_meta={"title": "Test talk", "duration_s": 120.0},
        video_duration_s=120.0,
        callback=lambda *a, **kw: None,
        info=info,
        target_clip_count=2,
    )
    if failure == "no_reserves":
        import backend.segmentation.recovery as recovery
        monkeypatch.setattr(recovery, "transcript_reserves", lambda candidates: [])
        with pytest.raises(RuntimeError, match="NO_COMPLETE_STORIES"):
            youtube_router._run_moment_pipeline(**kwargs)
        assert len(calls) == 1
        return

    result = youtube_router._run_moment_pipeline(**kwargs)
    assert len(calls) == 1
    assert result["llm_provider"] == "fallback"
    assert result["clips"]
    assert result["best_effort_count"] == len(result["clips"])


def test_parse_moment_response_recovers_complete_picks_from_truncated_json():
    from backend.taste.icl import parse_moment_response

    truncated = (
        '{"status": "ok", "prompt_version": "selection-v3", "picks": ['
        '{"moment_index": 1, "start": 10.0, "end": 42.0, "score": 78, '
        '"hook_quote": "Jennifer Lopez told me", "payoff_quote": "I am a real New Yorker"}, '
        '{"moment_index": 2, "start": 80.0, "reason": "cut off mid token'
    )
    picks = parse_moment_response(truncated)
    assert len(picks) == 1
    assert picks[0]["moment_index"] == 1
    assert picks[0]["start"] == 10.0
    assert picks[0]["end"] == 42.0
    assert picks[0]["payoff_text"] == "I am a real New Yorker"


def test_task_repository_update_clamps_long_current_step():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from backend.database.repository import TaskRepository

    fake_task = MagicMock(current_step=None, step_name=None, status=None)
    session = AsyncMock()
    session.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=fake_task))

    asyncio.run(
        TaskRepository.update(
            session,
            "t-clamp",
            current_step="x" * 280,
            step_name="y" * 150,
            status="z" * 40,
        )
    )
    assert len(fake_task.current_step) == 200
    assert len(fake_task.step_name) == 100
    assert len(fake_task.status) == 20


def test_bounded_recovery_only_checks_omitted_candidates():
    from backend.taste.staged_selection import recover_omitted_candidates
    from backend.taste.icl import parse_moment_response
    calls = []
    def generate(prompt):
        calls.append(prompt)
        return json.dumps({'picks': [{'moment_index': 3, 'chosen': True}, {'moment_index': 1}]}), 'test'
    picks = parse_moment_response(json.dumps({'picks': [
        {'moment_index': 1, 'chosen': True}, {'moment_index': 2, 'chosen': False}]}))
    result = recover_omitted_candidates(picks, [{}, {}, {}], 3, generate, parse_moment_response, 'prompt')
    assert len(calls) == 1 and 'indices [3]' in calls[0]
    assert [p['moment_index'] for p in result] == [1, 2, 3]
    assert result[1]['chosen'] is False
    assert recover_omitted_candidates(result, [{}, {}, {}], 3, generate, parse_moment_response, 'prompt') == result
    assert len(calls) == 1


def test_recovery_failure_keeps_original_and_never_retries():
    from backend.taste.staged_selection import recover_omitted_candidates
    calls = []
    def fail(prompt):
        calls.append(prompt)
        raise RuntimeError('provider unavailable')
    picks = [{'moment_index': 1}]
    assert recover_omitted_candidates(picks, [{}, {}], 2, fail, lambda _: [], '') == picks
    assert len(calls) == 1


def test_recover_complete_setup_and_payoff_without_filler():
    from backend.segmentation.recovery import recover_story_boundaries
    from backend.segmentation.units import NarrativeUnit
    from backend.segmentation.refinement import refine_clip_candidate

    units = [
        NarrativeUnit(0, 0, 6, "The school hired a new coach last year."),
        NarrativeUnit(1, 6, 38, "He was determined to improve the whole team's results because"),
        NarrativeUnit(2, 38, 45, "winning the district finals meant keeping their funding."),
        NarrativeUnit(3, 45, 50, "A different story follows."),
    ]
    pick = dict(start=6, end=38, chosen=False, confidence=.2, moment_index=1)
    assert refine_clip_candidate(pick, units)[0] is None
    result = recover_story_boundaries([pick, pick], units, duration=50)
    assert len(result) == 1
    assert (result[0]["start"], result[0]["end"]) == (0, 45)
    assert result[0]["check_pass"]["verdict"] == "pass"
    assert result[0]["chosen"] is False
    assert pick["start"] == 6
    assert not recover_story_boundaries([pick], units, window=(6, 50))
    assert not recover_story_boundaries([pick], units, duration=38)
    assert not recover_story_boundaries([pick], units, max_duration=40)
    assert not recover_story_boundaries([dict(pick, chosen=True)], units)
    assert not recover_story_boundaries([], units)
    assert not recover_story_boundaries([pick], [])
    units[0].end = 2
    assert not recover_story_boundaries([pick], units)


def test_recovery_keeps_exact_payoff_and_checks_word_density():
    from backend.segmentation.recovery import recover_story_boundaries
    from backend.segmentation.units import NarrativeUnit
    units = [
        NarrativeUnit(0, 3000, 3009, "The race started at dawn on the edge of the city."),
        NarrativeUnit(1, 3009, 3033, "A local runner broke the world record."),
        NarrativeUnit(2, 3033, 3041, "Next we turn to a different race."),
    ]
    pick = dict(start=3009, end=3033, payoff_text="broke the world record", confidence=.9)
    result = recover_story_boundaries([pick], units, window=(3000, 3041))
    assert [(p["start"], p["end"]) for p in result] == [(3000, 3033)]
    units[0].text = "Okay."
    assert not recover_story_boundaries([pick], units)


def test_compact_rejection_is_not_verified_or_used_as_a_headline():
    from backend.taste.icl import parse_moment_response

    reason = "Fails R2 and R3: Opens on an unresolved question"
    pick, = parse_moment_response(json.dumps({"picks": [
        dict(moment_index=1, score=34, chosen=False, reason=reason)
    ]}))
    assert pick["reason"] == reason
    assert "Fails" not in pick["viral_title"]
    assert not pick["verified"]


@pytest.fixture
def select_youtube(monkeypatch):
    """Exercise the real director parser and checks up to the first media request."""
    from backend import segmentation, signals
    from backend.pipeline import cache
    from backend.routers import youtube_router
    from backend.taste import prefilter, staged_selection
    from backend.utils import social_copy
    from backend.segmentation.units import NarrativeUnit

    units = [
        NarrativeUnit(0, 0, 35, "The first runner trained for six months and took home the national title in her first race."),
        NarrativeUnit(1, 50, 56, "The school hired a new coach last year."),
        NarrativeUnit(2, 56, 88, "He was determined to improve the whole team's results because"),
        NarrativeUnit(3, 88, 95, "winning the district finals meant keeping their funding."),
    ]
    monkeypatch.setenv("SCOUT_DOWNLOAD_AUDIO", "false")
    monkeypatch.setattr(signals, "fetch_youtube_replay_signal", lambda url: None)
    monkeypatch.setattr(segmentation, "build_narrative_units", lambda transcript: units)
    monkeypatch.setattr(youtube_router.task_store, "update_task", lambda *a, **kw: None)
    monkeypatch.setattr(prefilter, "prefilter_candidates", lambda candidates, **kw: candidates)
    monkeypatch.setattr(staged_selection, "scout_candidates", lambda *a, **kw: [
        dict(start=0, end=35, snippet=units[0].text),
        dict(start=56, end=88, snippet=units[2].text),
    ])

    class StopBeforeDownload(Exception):
        pass

    def stop(*args):
        raise StopBeforeDownload

    monkeypatch.setattr(cache, "get_cached_segment", stop)
    captured = []

    def capture(clips, **kwargs):
        captured.extend(clips)
        return clips

    monkeypatch.setattr(social_copy, "ensure_clips_social_copy", capture)

    def select(picks, count=2, window=(0, 95), extra_units=()):
        captured.clear()
        units.extend(extra_units)
        monkeypatch.setattr(staged_selection, "director_generate",
                            lambda *a, **kw: (json.dumps({"picks": picks}), "fixture"))
        with pytest.raises(StopBeforeDownload):
            youtube_router._run_moment_pipeline(
                "https://example.invalid", "fixture", [], [], "", {}, units[-1].end, lambda *a, **kw: None,
                {"transcript": {"segments": [dict(start=u.start, end=u.end, text=u.text) for u in units]}},
                target_clip_count=count, creative_options={"source_window": window},
            )
        return [c for c in captured if not c.get("backfill_reserve")]
    return select


def test_partial_recovery_keeps_first_pick_and_repairs_second(select_youtube):
    picks = [dict(moment_index=1, chosen=True, score=74), dict(moment_index=2, chosen=True, score=81)]
    clips = select_youtube(picks)
    assert [(c["start"], c["end"]) for c in clips] == [(0, 35), (50, 95)]
    assert [c["score"] for c in clips] == [74, 81]
    # When the window stops at 88s, the second chosen story cannot expand past 88s
    # but still fills the requested count cleanly inside the selected window.
    windowed = select_youtube(picks, window=(0, 88))
    assert [(c["start"], c["end"]) for c in windowed] == [(0, 35), (56, 88)]
    assert len(select_youtube(picks, window=(0, 40))) == 1
    assert len(select_youtube(picks, count=1)) == 1


def test_weak_reserves_do_not_fill_extra_slots(select_youtube):
    picks = [dict(moment_index=1, chosen=False, score=34),
             dict(moment_index=2, chosen=True, score=78)]
    clips = select_youtube(picks)
    assert [(c["start"], c["end"]) for c in clips] == [(50, 95)]
    picks[1].update(chosen=False, score=34)
    # A total miss keeps one deterministic best-effort span instead of failing
    # a paid job; weak reserves still never fill a second requested slot.
    clips = select_youtube(picks)
    assert len(clips) == 1 and clips[0]["best_effort"]


def test_usable_reserve_cannot_displace_chosen_story_or_expose_reason(select_youtube):
    picks = [dict(moment_index=1, chosen=True, score=74),
             dict(moment_index=2, start=50, end=95, chosen=False, score=76,
                  reason="Fails R2 and R3: Opens on a question")]
    clips = select_youtube(picks)
    assert [c["score"] for c in clips] == [74, 76]
    assert clips[1]["best_effort"]
    assert "School" in clips[1]["viral_title"]
    assert "Fails" not in clips[1]["caption"]
    # Scores below 40 are still rejected; usable scores (45-64) fulfill the requested count.
    picks[1]["score"] = 39
    assert len(select_youtube(picks)) == 1
    picks[1]["score"] = 45
    assert len(select_youtube(picks)) == 2
    picks[1]["score"] = 64
    assert len(select_youtube(picks)) == 2
    picks[1].update(start=0, end=35, score=85)
    only, = select_youtube(picks)
    assert only["score"] == 74 and not only["best_effort"]


def test_two_director_picks_recover_four_from_unused_source(select_youtube):
    from backend.segmentation.units import NarrativeUnit

    picks = [dict(moment_index=i, chosen=True, score=80) for i in (1, 2)]
    extra = [
        NarrativeUnit(4, 100, 110, "A local club needed a new place to train."),
        NarrativeUnit(5, 110, 135, "Volunteers built a track and opened it to everyone."),
        NarrativeUnit(6, 140, 175, "A student raised enough money for a wheelchair race and won the first medal for her school."),
        NarrativeUnit(7, 180, 215, "A team from the next town finished first after switching to a new coach last winter."),
    ]
    clips = select_youtube(picks, count=4, window=(0, 215), extra_units=extra)
    assert [(c["start"], c["end"]) for c in clips] == [(0, 35), (50, 95), (100, 135), (140, 175)]
    assert all(c["best_effort"] and not c["verified"] for c in clips[2:])


def test_transcript_recovery_respects_rights_window_and_incomplete_speech():
    from backend.segmentation.recovery import unused_transcript_stories
    from backend.segmentation.units import NarrativeUnit

    text = "The club finally paid off all its debts after winning the national title for the first time."
    units = [NarrativeUnit(0, 0, 20, text), NarrativeUnit(1, 25, 68, text),
             NarrativeUnit(2, 70, 90, text[:-1] + " because"),
             NarrativeUnit(3, 100, 135, text), NarrativeUnit(4, 140, 175, text)]
    found = unused_transcript_stories(
        units, [], missing=4, window=(10, 180), duration=180, max_duration=36,
    )
    assert [(p["start"], p["end"]) for p in found] == [(100, 135)]


def test_final_format_loss_recovers_unused_story_without_reserves(monkeypatch, select_youtube):
    from backend import segmentation
    from backend.segmentation.units import NarrativeUnit

    original = segmentation.deduplicate_preserving_order

    def drop_after_format(clips, **kw):
        checked = original(clips, **kw)
        return checked[:1] if checked and checked[0].get("_platform_adjustment") else checked

    monkeypatch.setattr(segmentation, "deduplicate_preserving_order", drop_after_format)
    monkeypatch.setenv("RENDER_BACKFILL_ENABLED", "false")
    extra = [NarrativeUnit(4, 100, 135, "A local club finally opened its new track after volunteers spent all summer building it together.")]
    picks = [dict(moment_index=i, chosen=True, score=80) for i in (1, 2)]
    clips = select_youtube(picks, window=(0, 135), extra_units=extra)
    assert [(c["start"], c["end"]) for c in clips] == [(0, 35), (100, 135)]
