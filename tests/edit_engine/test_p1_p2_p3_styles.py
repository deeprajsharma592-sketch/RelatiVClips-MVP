"""Curated selection, segmentation gating, overrides and deterministic rendering."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_llm import select_clip_style
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from blocks.editorial import editorial_callouts
from composer.edit_document import build_edit_project
from composer.presets import punch_times
from composer.style import load_style
from schemas.edit import parse_edit_document, validate_edit_document


def layout(kind="single_face", duration=5.):
    return [{"t0": 0., "t1": duration, "type": kind, "crops": [] if kind == "blur_fit" else [{"track_id": 1, "keyframes": [{"t": 0., "x": .2, "y": 0., "w": .5, "h": 1.}]}]}]


def transcript(text="Build your future"):
    return {"words": [{"word": word, "start": 1+i*.3, "end": 1.3+i*.3} for i, word in enumerate(text.split())]}


def document(style):
    return {"style": style, "clip_id": "curated", "duration": 5., "source": {"path": "missing.mp4", "sha256": "a"*64}, "layout_segments": layout(), "captions": [{"t0": 1., "t1": 2.4, "anim": "pop", "emphasis": [0], "words": [{"w": "42%", "t0": 1., "t1": 1.5}, {"w": "growth", "t0": 1.5, "t1": 2.4}]}]}


@pytest.mark.parametrize("style", ["p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"])
def test_additive_schema_and_legacy_styles(style):
    doc = document(style)
    doc["meta"] = {"niche": "finance", "style_reason": "Spoken data", "style_overrides": {"grade": {"contrast": 1.1}}}
    assert validate_edit_document(doc) == []
    assert parse_edit_document(doc).model_dump()["style"] == style
    doc.pop("style")
    doc.pop("meta")
    parsed = parse_edit_document(doc).model_dump()
    assert "style" not in parsed and "niche" not in parsed["meta"]


def test_auto_heuristic_and_llm_contract():
    offline = lambda _: None
    assert select_clip_style(transcript(), layout("blur_fit"), request_fn=offline)["style"] == "p1"
    assert select_clip_style(transcript(), layout(), request_fn=offline)["style"] == "p2"
    assert select_clip_style(transcript("API revenue grew 42%"), layout(), request_fn=offline)["style"] == "p3"
    seen = []
    def llm(prompt):
        seen.append(prompt)
        return json.dumps({"style": "p1", "niche": "business", "style_reason": "Fast hook."})
    assert select_clip_style(transcript(), layout(), request_fn=llm)["niche"] == "business"
    assert "layout_segments" in seen[0] and "Build your future" in seen[0]
    assert select_clip_style(transcript(), layout("blur_fit"), request_fn=lambda _: json.dumps({"style": "p2", "niche": "opinion", "style_reason": "Depth"}))["style"] == "p1"
    for response in ('[]', '{"style":"invented"}', 'offline'):
        assert select_clip_style(transcript(), layout(), request_fn=lambda _: response)["style"] == "p2"


@pytest.mark.parametrize("style", ["p1", "p3", "hormozi", "clean", "karaoke"])
def test_non_depth_never_submits_matte(tmp_path, monkeypatch, style):
    import backend.pipeline.edit_stages as stages
    source = tmp_path / "source.mp4"
    source.write_bytes(b"mock video; no media work in unit test")
    def forbidden(*args, **kwargs):
        pytest.fail("non-depth style must not submit segmentation")
    monkeypatch.setattr(stages.concurrent.futures, "ThreadPoolExecutor", forbidden)
    monkeypatch.setattr(stages, "build_matte_ranges", forbidden)
    clip = ClipWindow("skip", str(source), end=5., transcript=transcript(), proxy_path=str(source))
    result = run_edit_stages(clip, style=style, providers=Providers(layout=lambda *args: layout()), cache=EditCache(tmp_path / "cache"), emit=False)
    assert result.ok, result.errors
    assert result.document["style"] == style
    assert result.document["matte_ranges"] == [] and result.document["hero_text"] == []


def test_auto_resolves_before_worker_and_caches_choice(tmp_path, monkeypatch):
    import backend.pipeline.edit_stages as stages
    source = tmp_path / "source.mp4"
    source.write_bytes(b"mock")
    calls = []
    def choice(*args):
        calls.append("select")
        return {"style": "p3", "niche": "finance", "style_reason": "Numbers"}
    def forbidden(*args, **kwargs):
        pytest.fail("auto p3 must not start matte worker")
    monkeypatch.setattr(stages, "build_matte_ranges", forbidden)
    clip = ClipWindow("auto", str(source), end=5., transcript=transcript("42 percent"), proxy_path=str(source))
    providers = Providers(layout=lambda *args: layout(), style_selection=choice)
    cache = EditCache(tmp_path / "cache")
    first = run_edit_stages(clip, providers=providers, cache=cache, emit=False)
    second = run_edit_stages(clip, providers=providers, cache=cache, emit=False)
    assert first.ok and second.ok
    assert calls == ["select"]
    assert first.document == second.document
    assert first.document["meta"]["style_reason"] == "Numbers"


@pytest.mark.parametrize("style", ["p2", "text-behind"])
def test_depth_worker_failure_is_closed(tmp_path, monkeypatch, style):
    import backend.pipeline.edit_stages as stages
    source = tmp_path / "source.mp4"
    source.write_bytes(b"mock")
    calls = []
    def matte(*args, **kwargs):
        calls.append(args[1])
        raise RuntimeError("optional model unavailable")
    monkeypatch.setattr(stages, "build_matte_ranges", matte)
    clip = ClipWindow("depth", str(source), end=5., transcript=transcript(), proxy_path=str(source))
    hero = lambda *args: [{"t0": 1., "t1": 2., "word": "BUILD", "anim": "slam_scale", "color_idx": 0}]
    result = run_edit_stages(clip, style=style, providers=Providers(layout=lambda *args: layout(), hero_text=hero), cache=EditCache(tmp_path / "cache"), emit=False)
    assert result.ok, result.errors
    assert calls
    assert not result.document["hero_text"][0]["enabled"]
    assert not result.document["matte_ranges"][0]["enabled"]
    if style == "p2":
        assert any(f["type"] == "punch_zoom" and f["t"] == 1 for f in result.document["fx"])


@pytest.mark.parametrize("style", ["p1", "p2", "p3"])
def test_composer_presets_are_deterministic_and_apply_grade(tmp_path, style):
    doc = document(style)
    doc["meta"] = {"style_overrides": {"grade": {"brightness": 1.1, "contrast": 1.2, "saturate": .8}, "zoom": {"every_sec": [2.5, 2.5], "enabled": True}}}
    first = build_edit_project(doc, out_dir=tmp_path / "a")
    second = build_edit_project(doc, out_dir=tmp_path / "b")
    assert first.ok and second.ok
    assert first.style_name == style
    html = Path(first.html_path).read_text()
    assert html == Path(second.html_path).read_text()
    assert "--grade-brightness:1.1000" in html
    assert "--grade-contrast:1.2000" in html and "--grade-saturate:0.8000" in html
    assert "brightness(var(--grade-brightness))" in html
    assert "paused: true" in html and "window.__timelines" in html
    assert "Math.random(" not in html and "Date.now(" not in html
    if style == "p1":
        assert "back.out(1.9)" in html and '"out_dur": 0.1' in html
    if style == "p3":
        assert 'id="editorial-0"' in html and 'font-size:156px' in html
        assert "background:#E7B84B" in html


def test_editorial_callouts_never_overlap_and_use_spoken_content():
    captions = [document("p3")["captions"][0]] * 3
    html, js = editorial_callouts(captions, load_style("p3"), 5.)
    assert html.count('class="clip editorial-callout"') == 1
    assert "42%" in html and len(js) == 2

    lowercase_caps = [
        {"t0": 0.2, "t1": 1.6, "words": [{"w": "talking", "t0": 0.2, "t1": 0.6}, {"w": "ai,", "t0": 0.6, "t1": 1.0}]},
        {"t0": 4.2, "t1": 5.5, "words": [{"w": "climate", "t0": 4.2, "t1": 4.8}, {"w": "change", "t0": 4.8, "t1": 5.4}]},
    ]
    lc_html, _ = editorial_callouts(lowercase_caps, load_style("p3"), 6.0)
    assert ">AI<" in lc_html and ">CLIMATE<" in lc_html


def test_cadence_override_is_additive_and_seeded():
    original = load_style("p1")
    changed = load_style("p1", {"cadence": {"punch_every_sec": [3., 3.]}, "grade": {"contrast": 1.2}})
    assert changed["font"] == original["font"]
    assert punch_times(12., changed, "clip") == [3., 6., 9.]
    assert load_style("p1")["zoom"]["every_sec"] == [2.5, 4.]
    assert punch_times(20, original, "clip") == punch_times(20, original, "clip")


def test_deepseek_preferred_and_shared_chain_fallback(monkeypatch):
    from backend.llm import chain
    from backend.pipeline.edit_llm import _request_style_selection
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("RELATIV_EDIT_OFFLINE", raising=False)
    monkeypatch.setattr(chain, "available_providers", lambda: [chain.JARVISLABS_PROVIDER])
    monkeypatch.setattr(chain, "_is_breaker_open", lambda _: False)
    calls = []
    monkeypatch.setattr(chain, "_record_success", lambda name: calls.append(name))
    monkeypatch.setattr(chain, "_record_failure", lambda *args: calls.append("failed"))
    monkeypatch.setattr(chain, "_build_jarvislabs_callable", lambda: lambda _: "deepseek-json")
    monkeypatch.setattr(chain, "call_with_fallback", lambda _: ("fallback-json", "fallback"))
    assert _request_style_selection("Return STRICT JSON") == "deepseek-json"
    assert calls == [chain.JARVISLABS_PROVIDER]
    def fail(_):
        raise RuntimeError("offline")
    monkeypatch.setattr(chain, "_build_jarvislabs_callable", lambda: fail)
    assert _request_style_selection("Return STRICT JSON") == "fallback-json"
    assert calls[-1] == "failed"
    monkeypatch.setattr(chain, "available_providers", lambda: [])
    assert _request_style_selection("Return STRICT JSON") is None


def test_p2_focus_requires_accepted_matte_and_safe_occlusion(tmp_path):
    cutout = tmp_path / "alpha.webm"
    cutout.write_bytes(b"test-alpha")
    doc = document("p2")
    doc["hero_text"] = [{"t0": 1., "t1": 2., "word": "BUILD", "anim": "slam_scale", "color_idx": 0, "occlusion": .2}]
    doc["matte_ranges"] = [{"t0": 1., "t1": 2., "enabled": True, "cutout_path": str(cutout), "qc": {"accepted": True}}]
    built = build_edit_project(doc, out_dir=tmp_path / "ok")
    html = Path(built.html_path).read_text()
    assert 'id="hero-0-cutout"' in html
    assert "blur(3.0px) brightness(0.72)" in html
    assert "scale:0.86, borderRadius:'28px'" in html
    doc["hero_text"][0]["occlusion"] = .6
    built = build_edit_project(doc, out_dir=tmp_path / "rejected")
    html = Path(built.html_path).read_text()
    assert 'id="hero-0-cutout"' not in html
    assert 'fx-0-punch_zoom' in html


@pytest.mark.parametrize("style", ["p1", "p2", "p3"])
def test_start_shake_enabled_across_curated_presets(tmp_path, style):
    from backend.pipeline.edit_stages import default_fx_provider
    source = tmp_path / "src.mp4"
    source.write_bytes(b"mock")
    clip = ClipWindow("shake_check", str(source), end=35.0, transcript=transcript(), proxy_path=str(source))
    fx_payload = default_fx_provider(clip, {"duration": 35.0}, [], style)
    shakes = [f for f in fx_payload["fx"] if f["type"] == "shake"]
    assert shakes and shakes[0]["t"] == 0.04 and shakes[0]["dur"] >= 0.35


def test_stacked_captions_sit_in_the_seam_with_a_premium_band(tmp_path):
    doc = document("p3")
    doc["layout_segments"] = [{
        "t0": 0., "t1": 5., "type": "stack_2",
        "crops": [
            {"track_id": 1, "keyframes": [{"t": 0., "x": .2, "y": 0., "w": .5, "h": .5}]},
            {"track_id": 2, "keyframes": [{"t": 0., "x": .2, "y": .5, "w": .5, "h": .5}]},
        ],
    }]
    built = build_edit_project(doc, out_dir=tmp_path / "seam")
    assert built.ok, built.errors
    html = Path(built.html_path).read_text()
    assert "top:960px" in html
    assert "rgba(7,9,13,.62)" in html
    assert "border-radius:16px" in html
