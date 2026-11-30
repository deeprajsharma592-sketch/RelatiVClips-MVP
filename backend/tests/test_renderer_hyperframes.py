from types import SimpleNamespace
from pathlib import Path
import importlib

import pytest
from backend.pipeline import renderer


def test_framed_helper_mock_edl_and_single_worker(tmp_path, monkeypatch):
    import composer
    render_module = importlib.import_module('composer.render')
    seen = {}
    def compose(edl, video, transcript, **kwargs):
        seen.update(video=video, transcript=transcript)
        return SimpleNamespace(ok=True, project_dir=str(tmp_path), edl=edl)
    def render(project, output, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(ok=True)
    monkeypatch.setattr(composer, 'compose', compose)
    monkeypatch.setattr(render_module, 'render', render)
    clip = {'start': 100, 'end': 105, 'use_mock': True,
            'caption_words': [{'word': 'hello', 'start': 100.2, 'end': 100.8}]}
    renderer._render_framed_hyperframes(clip, 'demo', 5, 'framed.mp4', 'out.mp4', tmp_path)
    assert clip['hyperframes_rendered']
    assert clip['edl'] and clip['story_plan']
    assert seen['video'] == 'framed.mp4'
    assert seen['workers'] == 1
    assert seen['transcript']['words'][0]['start'] == pytest.approx(.2)


@pytest.mark.parametrize('enabled,fail', [('true', False), ('true', True), ('false', False)])
def test_cached_framing_reused_and_hyperframes_failure_falls_back(tmp_path, monkeypatch, enabled, fail):
    frame = tmp_path / 'framed.mp4'
    frame.write_bytes(b'x' * 50000)
    monkeypatch.setattr(renderer, 'OUTPUTS_DIR', tmp_path)
    monkeypatch.setattr(renderer, 'TEMP_DIR', tmp_path)
    monkeypatch.setattr(renderer, 'CTA_OUTRO_ENABLED', False)
    monkeypatch.setattr(renderer, '_is_audio_only', lambda _: False)
    monkeypatch.setattr(renderer, '_hyperframes_cli_problem', lambda: None)
    monkeypatch.setenv('HYPERFRAMES_ENABLED', enabled)
    import backend.captioning.sync as sync
    monkeypatch.setattr(sync, 'sync_clip_captions_to_audio', lambda *a, **kw: 'original')
    monkeypatch.setattr(renderer, 'generate_viral_ass_subtitles', lambda *a: None)
    calls = []
    def hf(clip, clip_id, duration, framed, output, project):
        calls.append(framed)
        if fail:
            raise RuntimeError('test render failure')
        output.write_bytes(b'y' * 50000)
        clip['hyperframes_rendered'] = True
    monkeypatch.setattr(renderer, '_render_framed_hyperframes', hf)
    clip = {'start': 0, 'end': 5, 'framed_video_path': str(frame)}
    result = renderer.render_clip(str(frame), clip, 1, 'local', 'test')
    assert result['framed_video_path'] == str(frame)
    assert result['hyperframes_rendered'] == (enabled == 'true' and not fail)
    assert len(calls) == (enabled == 'true')
    if fail or enabled == 'false':
        assert Path(result['file_path']).read_bytes() == frame.read_bytes()


def test_framed_helper_preserves_narrative_story_notes_and_builds_schema_plan(tmp_path, monkeypatch):
    import composer
    render_module = importlib.import_module('composer.render')
    seen = {}

    def compose(edl, video, transcript, **kwargs):
        return SimpleNamespace(ok=True, project_dir=str(tmp_path), edl=edl)

    def render(project, output, **kwargs):
        seen['rendered'] = True
        return SimpleNamespace(ok=True)

    monkeypatch.setattr(composer, 'compose', compose)
    monkeypatch.setattr(render_module, 'render', render)
    clip = {
        'start': 0,
        'end': 5,
        'use_mock': True,
        'story_plan': {'hook': 'Crazy reveal', 'arc': 'tension', 'payoff': 'Big twist'},
        'caption_words': [{'word': 'hello', 'start': 0.2, 'end': 0.8}],
    }
    renderer._render_framed_hyperframes(clip, 'demo', 5, 'framed.mp4', 'out.mp4', tmp_path)
    assert seen['rendered'] is True
    assert clip['story_notes']['payoff'] == 'Big twist'
    assert {'clip_id', 'duration_s', 'segments', 'schema_version'}.issubset(clip['story_plan'])
