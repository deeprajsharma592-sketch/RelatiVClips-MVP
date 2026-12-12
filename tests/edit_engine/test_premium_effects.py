import copy
import json
import subprocess
from pathlib import Path
import pytest
from schemas.premium_effects import normalize_plan, empty_plan, sanitize_document_effects
from composer.premium_effects import compile_effects
from composer.safe_text import safe_text_top

ROOT = Path(__file__).resolve().parents[2]
WORDS = [{'t0': t} for t in (0., 2., 6., 10.)]


def plan():
    return {'opening': {'type': 'zoom_out', 'reason': 'Reveal'}, 'color_layers': [
        {'t': 2.1, 'color': 'green', 'reason': 'Win'},
        {'t': 6., 'color': 'red', 'reason': 'Loss'}]}


def test_snap_and_gate():
    got, errors = normalize_plan(plan(), duration=12, words=WORDS)
    assert not errors and got['color_layers'][0]['t'] == 2
    assert normalize_plan(plan(), duration=12, words=WORDS, enabled=False)[0] == empty_plan()


@pytest.mark.parametrize('raw', [None, [], '', '{bad', {'opening': None},
    {'opening': {'type': 'unknown', 'reason': ''}, 'color_layers': []},
    {**plan(), 'duration': .75},
    {**plan(), 'color_layers': [{**plan()['color_layers'][0], 'duration': .75}]},
    {**plan(), 'color_layers': [plan()['color_layers'][0]]*4},
    {**plan(), 'color_layers': [{**plan()['color_layers'][0], 't': float('nan')}]},
    {**plan(), 'color_layers': [{**plan()['color_layers'][0], 't': '2'}]},
    {**plan(), 'color_layers': [{**plan()['color_layers'][0], 't': 0}]},
    {**plan(), 'color_layers': [{**plan()['color_layers'][0], 't': 12.5}]},
    {**plan(), 'color_layers': [plan()['color_layers'][0]]*2}])
def test_invalid_plan_is_closed(raw):
    got, errors = normalize_plan(raw, duration=12, words=WORDS)
    assert got == empty_plan() and errors


@pytest.mark.parametrize('duration,fps', [('bad',30),(12,0),(float('inf'),30),(12,None)])
def test_invalid_clock_never_raises(duration, fps):
    result = sanitize_document_effects({**plan(), 'duration':duration,'fps':fps})
    assert result['opening']['type'] == 'none'


def test_clip_edges_after_word_and_frame_snap():
    raw = plan(); raw['color_layers'] = [{'t':10.9,'color':'red','reason':'loss'}]
    assert normalize_plan(raw,duration=12,words=[{'t0':10.9}])[1]
    raw['color_layers'][0]['t'] = 1.51
    assert normalize_plan(raw,duration=12,words=[{'t0':1.49}])[0]['color_layers'][0]['t'] == 1.49


def test_components_and_missing_sfx(tmp_path, monkeypatch):
    import composer.premium_effects as compiler
    edit = {**plan(), 'captions':[{'words':WORDS}]}
    result = compile_effects(edit,tmp_path,12,30,True)
    assert result['moments'][0]['frames'] == 23
    assert result['moments'][0]['duration'] == 23/30
    assert len(json.loads((tmp_path/'premium-audio.json').read_text())['cues']) == 3
    monkeypatch.setitem(compiler.REGISTRY['opening']['zoom_out'],'sfx','open/missing.wav')
    result = compile_effects(edit,tmp_path,12,30,True)
    assert 'opening-flash' in result['html'] and 'Missing premium SFX' in result['warnings'][0]
    off = compile_effects(edit,tmp_path,12,30,False)
    assert not off['html'] and not off['js'] and not off['moments']
    assert not json.loads((tmp_path/'premium-audio.json').read_text())['cues']


def test_face_safe_text_requires_full_coverage():
    track = [{'t':i/5,'face_box':[300,600,780,1100]} for i in range(21)]
    assert safe_text_top(track,0,4,'GOOD NEWS','',64,44) == 280
    assert safe_text_top([],0,4,'NEWS','',64,44) is None
    assert safe_text_top(track[:5],0,4,'NEWS','',64,44) is None
    for sample in track:
        sample['face_boxes'] = [[300,0,780,1920]]
    assert safe_text_top(track,0,4,'NEWS','',64,44) is None


def test_shared_animation_seek_and_values():
    script = r'''
    const assert=require('assert');
    const opening=require('./blocks/opening/anim.js'),color=require('./blocks/color_layer/anim.js');
    const gsap=require('./frontend-next/node_modules/gsap/dist/gsap.js').gsap;
    assert.equal(opening.sample('zoom_out',0).scale,1.25);
    assert.equal(opening.sample('zoom_out',.5).scale,1);
    assert.equal(opening.sample('zoom_in',.4).scale,1.15);
    assert.equal(opening.sample('flash_fast',.04).opacity,.96);
    assert.equal(opening.sample('flash_slow',.1).opacity,.96);
    assert.equal(color.frames(30),23);
    const node={style:{}},camera={style:{}},flash={style:{}};
    const tl=gsap.timeline({paused:true});
    color.animate(tl,node,{start:2,fps:30});
    opening.animate(tl,camera,flash,{start:0,type:'zoom_out'});
    tl.to({}, {duration:12},0);
    for(const t of [0,2.2,6,2.2,0,12,2.5]){
      tl.seek(t,false);
      assert(Math.abs(Number(node.style.opacity)-color.sample(t-2,30))<1e-5);
      assert.equal(camera.style.transform,`scale(${opening.sample('zoom_out',Math.min(t,.5)).scale})`);
    }
    gsap.ticker.sleep();
    '''
    subprocess.run(['node','-e',script],cwd=ROOT,check=True,capture_output=True,text=True)


def test_audio_mix_preserves_video_and_duration(tmp_path):
    from composer.premium_audio import mix_premium_audio
    import shutil
    if not shutil.which('ffmpeg'):
        pytest.skip('ffmpeg needed')
    video = tmp_path/'sample.mp4'
    subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=c=gray:s=160x240:r=30:d=8',
        '-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=8','-c:v','libx264','-c:a','aac','-shortest',str(video)],check=True)
    def hashes():
        return subprocess.check_output(['ffmpeg','-v','error','-i',str(video),'-map','0:v','-f','framemd5','-'])
    before=hashes()
    compile_effects({**plan(),'captions':[{'words':WORDS}]},tmp_path,8,30,True)
    assert not mix_premium_audio(tmp_path,video)
    assert hashes() == before
    probe=json.loads(subprocess.check_output(['ffprobe','-v','quiet','-show_streams','-of','json',str(video)]))
    assert abs(float(probe['streams'][1]['duration'])-8)<.03


def test_missing_sfx_warning_and_gate_and_opening_conflict(tmp_path):
    from composer.edit_document import build_edit_project
    from composer.premium_audio import mix_premium_audio
    import shutil

    # 1. Missing SFX in premium-audio.json logs a warning and leaves video intact.
    if shutil.which('ffmpeg'):
        video = tmp_path / 'sample.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=160x240:r=30:d=4',
            '-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000:duration=4', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(video)], check=True)
        mix_dir = tmp_path / 'mix'
        mix_dir.mkdir()
        (mix_dir / 'premium-audio.json').write_text(json.dumps({
            'duration': 4,
            'cues': [{'t': 0, 'duration': 0.4, 'file': 'assets/sfx/open/does_not_exist.wav', 'duck': False}],
        }))
        mix_warnings = mix_premium_audio(mix_dir, video)
        assert any('Missing premium SFX' in w for w in mix_warnings)

    # 2. build_edit_project gating + opening="none" preserves early legacy shake while opening="zoom_in" replaces it.
    base_edit = {
        'clip_id': 'c1',
        'fps': 30,
        'duration': 8.0,
        'source': {'path': 'missing.mp4'},
        'layout_segments': [{'t0': 0.0, 't1': 8.0, 'type': 'single_face', 'crops': [{'track_id': 0, 'keyframes': [{'t': 0.0, 'x': 0.25, 'y': 0.0, 'w': 0.5, 'h': 1.0}, {'t': 8.0, 'x': 0.25, 'y': 0.0, 'w': 0.5, 'h': 1.0}]}]}],
        'captions': [{'t0': 1.8, 't1': 6.8, 'words': [{'w': 'Win', 't0': 2.0, 't1': 2.5}, {'w': 'Loss', 't0': 6.0, 't1': 6.5}]}],
        'fx': [{'t': 0.1, 'dur': 0.3, 'type': 'shake', 'intensity': 0.3, 'seed': 1}],
        **plan(),
    }
    gated_off = build_edit_project(base_edit, 'hormozi', out_dir=tmp_path / 'gated_off', premium_enabled=False)
    assert gated_off.ok
    gated_html = Path(gated_off.html_path).read_text()
    assert 'id="opening-flash"' not in gated_html
    assert 'id="color-0"' not in gated_html
    assert 'RelativColorLayer.animate' not in gated_html
    assert json.loads((tmp_path / 'gated_off' / 'premium-audio.json').read_text())['cues'] == []

    opening_none_edit = {**base_edit, 'opening': {'type': 'none', 'reason': 'Strong hook'}, 'color_layers': []}
    none_res = build_edit_project(opening_none_edit, 'hormozi', out_dir=tmp_path / 'open_none', premium_enabled=True)
    assert none_res.ok and 'fx-0-shake' in Path(none_res.html_path).read_text()

    active_res = build_edit_project(base_edit, 'hormozi', out_dir=tmp_path / 'open_active', premium_enabled=True)
    assert active_res.ok
    active_html = Path(active_res.html_path).read_text()
    assert 'id="opening-flash"' in active_html and 'id="color-0"' in active_html and 'fx-0-shake' not in active_html
