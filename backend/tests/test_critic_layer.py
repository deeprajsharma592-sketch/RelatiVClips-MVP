import pytest
from backend.pipeline.critic import CriticDecision, critique_clip, run_critic_loop
from judge.frames import critic_timestamps


def test_six_keyframes_without_effects():
    points = critic_timestamps({}, 30)
    assert len(points) == 6
    assert points[0][0] == .5 and points[-1][0] == 29.5


@pytest.mark.parametrize('qa', [dict(twin_panel_detected=True), dict(panel_similarity_ssim=.99), dict(face_clipped_pct=12)])
def test_hard_qa_precedes_llm(qa):
    decision = critique_clip({'framing_qa': qa}, client=object())
    assert decision.action == 'reframe'
    assert decision.reframe_params['drop_secondary_track']
    assert decision.reframe_params['layout_mode'] == 'portrait'


@pytest.mark.parametrize('action', ['reframe', 're_edit', 're_cut'])
def test_routes_and_rechecks(action):
    calls = []
    def render(**kwargs):
        calls.append(dict(kwargs['clip']))
        return {'file_path': 'missing.mp4', 'framed_video_path': 'framed.mp4'}
    decisions = iter([CriticDecision(action, re_cut_params={'start': 12, 'end': 28},
                     re_edit_params={'refine_context': 'Remove late popup'}), CriticDecision(score=82)])
    clip = dict(start=10, end=30, video_source_start=5, video_source_end=35,
                transcript={'segments': [{'start': 11, 'end': 13}, {'start': 29, 'end': 30}]})
    result = run_critic_loop('source', clip, 1, 'v', 't', render_fn=render,
                             critique_fn=lambda *_: next(decisions), max_loops=2, enabled=True)
    assert len(calls) == 2 and result['critic_report']['score'] == 82
    if action == 're_edit':
        assert calls[1]['framed_video_path'] == 'framed.mp4'
        assert calls[1]['force_reframe'] is False
    else:
        assert 'framed_video_path' not in calls[1]
        assert calls[1]['force_reframe'] is True
    if action == 're_cut':
        assert result['start'] == 12
        assert calls[1]['video_source_start'] == 5  # immutable media origin
        assert len(calls[1]['transcript']['segments']) == 1


def test_exhausted_safety_fixes_reject():
    assert run_critic_loop('x', {'start': 0, 'end': 20}, 1, 'v', 't',
        render_fn=lambda **_: {'framing_qa': {'twin_panel_detected': True}},
        enabled=True, max_loops=0) is None


def test_api_failure_fails_open():
    class Broken:
        def chat(self, *_):
            raise RuntimeError('offline')
    result = critique_clip({'start': 0, 'end': 20}, client=Broken())
    assert result.action == 'approve' and result.warnings


def test_vision_retries_without_reasoning():
    from engine_config import LLMConfig
    from judge.llm_vision import VisionClient
    calls = []
    class Response:
        status_code = 200
        def json(self):
            return {'choices': [{'message': {'content': '{}'}}]}
    def post(*args, **kwargs):
        calls.append(kwargs['json'])
        response = Response()
        response.status_code = 400 if len(calls) == 1 else 200
        return response
    client = VisionClient(LLMConfig('critic', 'https://example.test/v1', 'test', 'vision'), transport=post)
    assert client.chat([]).text == '{}'
    assert calls[0]['reasoning_effort'] == 'low'
    assert 'reasoning_effort' not in calls[1]


def test_disabled_critic_does_not_call_model():
    def unexpected(*_):
        raise AssertionError('critic called while disabled')
    result = run_critic_loop('x', {'start': 0, 'end': 20}, 1, 'v', 't',
                            render_fn=lambda **_: {'file_path': 'x'},
                            critique_fn=unexpected, enabled=False)
    assert result == {'file_path': 'x'}


def test_out_of_source_recut_is_rejected():
    result = run_critic_loop('x', {'start': 0, 'end': 20}, 1, 'v', 't',
        render_fn=lambda **_: {'file_path': 'x'}, enabled=True,
        critique_fn=lambda *_: CriticDecision('re_cut', re_cut_params={'start': -1, 'end': 10}))
    assert result is None


def test_critic_config_falls_back_to_edit_judge_and_recut_clears_stale_plan(monkeypatch):
    import engine_config
    for key in ('CRITIC_LLM_BASE_URL', 'CRITIC_LLM_API_KEY', 'CRITIC_LLM_MODEL', 'CRITIC_LLM_REASONING_EFFORT'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('EDIT_JUDGE_BASE_URL', 'https://judge.example/v1')
    monkeypatch.setenv('EDIT_JUDGE_API_KEY', 'judge-key')
    monkeypatch.setenv('EDIT_JUDGE_MODEL', 'deepseek-v4.1-flash-1017')
    monkeypatch.setenv('EDIT_JUDGE_REASONING_EFFORT', 'minimal')
    cfg = engine_config.llm_config('critic')
    assert cfg.base_url == 'https://judge.example/v1'
    assert cfg.api_key == 'judge-key'
    assert engine_config.reasoning_effort('critic') == 'minimal'

    calls = []
    def render(**kwargs):
        calls.append(dict(kwargs['clip']))
        return {
            'file_path': 'missing.mp4',
            'framed_video_path': 'framed.mp4',
            'story_plan': {'clip_id': 'c1', 'duration_s': 20, 'segments': []},
        }
    decisions = iter([CriticDecision('re_cut', re_cut_params={'start': 12, 'end': 28}), CriticDecision('approve', score=88)])
    clip = {
        'start': 10, 'end': 30, 'video_source_start': 5, 'video_source_end': 35,
        'story_notes': {'payoff': 'Punchline'},
        'caption_words_relative': True,
        'words': [{'w': 'old', 'start': 0.1, 'end': 0.5}],
        'edit_engine': {'story_plan': {'clip_id': 'c1', 'duration_s': 20, 'segments': []}},
    }
    res = run_critic_loop('src', clip, 1, 'v', 't', render_fn=render, critique_fn=lambda *_: next(decisions))
    assert res['critic_report']['score'] == 88
    assert 'edit_engine' not in calls[1]
    assert 'story_plan' not in calls[1]
    assert 'caption_words_relative' not in calls[1]
    assert calls[1]['story_notes'] == {'payoff': 'Punchline'}


def test_advisory_vision_reframe_after_integrity_and_qa_is_not_dropped():
    renders = []

    def render(**_kwargs):
        renders.append(1)
        return {'file_path': f'r{len(renders)}.mp4', 'framing_qa': {'status': 'pass', 'fallback_pct': 0.0}}

    res = run_critic_loop(
        'src', {'start': 0, 'end': 20}, 1, 'v', 't',
        render_fn=render,
        integrity_fn=lambda _: __import__('backend.pipeline.render_integrity', fromlist=['RenderIntegrity']).RenderIntegrity(True),
        critique_fn=lambda *_: CriticDecision('re_edit', score=65, reasons=['tighten captions']),
        enabled=True,
        max_loops=1,
    )
    assert res is not None and res['file_path'] == 'r2.mp4'
    assert len(renders) == 2

    # Identical layout suggestion skips redundant re-render
    renders.clear()
    res2 = run_critic_loop(
        'src', {'start': 0, 'end': 20}, 1, 'v', 't',
        render_fn=lambda **_: renders.append(1) or {
            'file_path': 'r1.mp4',
            'framing_qa': {'status': 'pass', 'fallback_pct': 0.0, 'layout_decision': {'mode': 'conversation'}},
        },
        integrity_fn=lambda _: __import__('backend.pipeline.render_integrity', fromlist=['RenderIntegrity']).RenderIntegrity(True),
        critique_fn=lambda *_: CriticDecision('reframe', score=70, reframe_params={'layout_mode': 'conversation'}),
        enabled=True,
        max_loops=2,
    )
    assert res2 is not None and len(renders) == 1


def test_identical_advisory_edit_only_applied_once():
    renders = iter(["first", "edited"])
    result = run_critic_loop("src", dict(start=0, end=20), 1, "v", "t",
        render_fn=lambda **kw: {"file_path": next(renders)},
        critique_fn=lambda *_: CriticDecision("re_edit", score=60, re_edit_params={"refine_context": "tighten"}),
        enabled=True, max_loops=2)
    assert result["file_path"] == "edited"
