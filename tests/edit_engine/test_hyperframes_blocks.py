import json
import subprocess
from pathlib import Path

import pytest
from blocks.registry import RenderContext, render_block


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
