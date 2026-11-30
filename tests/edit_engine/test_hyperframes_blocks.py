import json
import subprocess
from pathlib import Path

import pytest
from blocks.registry import RenderContext, render_block


def test_caption_motion_variants_fit_short_groups():
    # Mirror blocks.registry.load_anim(): the shared preset registry ships with
    # the caption block, so the test exercises the same runtime as a render.
    script = (
        Path('blocks/animation/presets.js').read_text()
        + '\n'
        + Path('blocks/caption_style/anim.js').read_text()
    )
    js = 'global.window = {};\n' + script + '''
    const calls = [];
    const tl = Object.fromEntries(['set', 'to', 'fromTo'].map(k => [k, (...args) => calls.push({k,args})]));
    window.HF_BLOCKS.caption_style(tl, 'caption', {}, {groups:
      Array.from({length:6}, (_,i)=>({id:'g'+i,start:i,duration:.2,words:[]}))});
    const entries=calls.filter(c=>c.k==='fromTo');
    if(new Set(entries.map(c=>JSON.stringify(c.args[1]))).size!==6) throw Error('missing motion variant');
    for(const c of calls) {
      if(c.k==='set') continue;
      const vars=c.args[c.args.length-2], t=c.args[c.args.length-1];
      if(t+vars.duration > Math.floor(t)+.20001) throw Error('animation overruns caption');
    }
    '''
    subprocess.run(['node', '-e', js], check=True, capture_output=True)


@pytest.mark.parametrize('kind', ['zoom', 'shake', 'popup', 'sfx', 'caption_style'])
def test_every_block_has_finite_duration(kind):
    result = render_block({'id': 'test', 'type': kind, 'start': 1, 'end': 1.7,
                           'params': {}}, RenderContext('source.mp4', 5, resolve_asset=lambda *_: 'asset'))
    assert result.meta['duration'] == 0.7
    if kind in ('zoom', 'shake'):
        assert result.meta['source'] == f'#a-roll-{kind}'


def test_animation_calls_remain_finite_without_duration():
    scripts = '\n'.join(Path(f'blocks/{kind}/anim.js').read_text() for kind in ('zoom', 'shake', 'popup'))
    js = '''global.window = {};\n''' + scripts + '''
    const calls = [];
    const tl = Object.fromEntries(['set', 'to', 'fromTo'].map(k => [k, (...args) => calls.push(args)]));
    for (const f of Object.values(window.HF_BLOCKS)) f(tl, 'test', {}, {source:'#target',start:2});
    function check(x) {
      if (typeof x === 'number' && !Number.isFinite(x)) throw Error('nonfinite tween');
      if (x && typeof x === 'object') Object.values(x).forEach(check);
    }
    check(calls);
    if(calls.some(c => c[c.length-1] < 2)) throw Error('early initialization');
    '''
    subprocess.run(['node', '-e', js], check=True, capture_output=True)
