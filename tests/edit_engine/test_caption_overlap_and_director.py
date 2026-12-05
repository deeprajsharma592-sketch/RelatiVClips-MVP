"""Regression tests for non-overlapping captions, director overlays, and pretrim/edit_stages fixes."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from backend.pipeline.director_pipeline import (
    build_context_packet_from_clip,
    plan_director_overlays,
    select_director_skills_for_clip,
)
from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_stages import (
    ClipWindow,
    Providers,
    _reconcile_layout,
    _transcript_words,
    default_captions_provider,
    run_edit_stages,
)
from composer import compose
from composer.edit_document import build_edit_project
from composer.style import load_style
from schemas.edit import parse_edit_document


def _extract_cap_divs(html_text: str, *, div_prefix: str = "cap-") -> list[tuple[str, float, float]]:
    pattern = (
        rf'id="({re.escape(div_prefix)}[^"]*)"[^>]*data-start="([0-9.]+)"[^>]*data-duration="([0-9.]+)"'
    )
    rows = [(cid, float(s), float(d)) for cid, s, d in re.findall(pattern, html_text)]
    rows.sort(key=lambda item: (item[1], item[0]))
    return rows


def _make_sgn0zow_style_words() -> list[dict[str, Any]]:
    """Overlapping, sub-250ms, and out-of-order Whisper word timings matching live sgn0ZOwMkQw bugs."""
    return [
        {"word": "So", "start": 0.06, "end": 0.14},
        {"word": "I", "start": 0.14, "end": 0.22},
        {"word": "want", "start": 0.20, "end": 0.34},
        {"word": "from", "start": 0.36, "end": 0.44},
        {"word": "my", "start": 0.43, "end": 0.56},
        {"word": "product", "start": 0.58, "end": 0.72},
        {"word": "use", "start": 0.72, "end": 0.80},
        {"word": "the", "start": 0.79, "end": 0.88},
        {"word": "system.", "start": 0.90, "end": 1.32},
        {"word": "Wait", "start": 3.20, "end": 3.45},
        {"word": "you", "start": 4.04, "end": 4.18},
        {"word": "know", "start": 4.01, "end": 4.25},  # backwards t0 overlap
        {"word": "what", "start": 4.24, "end": 4.55},
        {"word": "42%", "start": 10.10, "end": 10.70},
        {"word": "revenue", "start": 10.75, "end": 11.40},
        {"word": "growth", "start": 11.45, "end": 12.10},
        {"word": "make", "start": 14.00, "end": 14.12},
        {"word": "the", "start": 14.12, "end": 14.24},
        {"word": "difference", "start": 14.24, "end": 14.95},
        {"word": "now.", "start": 15.10, "end": 15.80},
    ]


def test_compose_deoverlaps_rapid_captions_and_overlapping_words(tmp_path: Path) -> None:
    vid = tmp_path / "dummy.mp4"
    vid.write_bytes(b"fake-mp4")

    transcript = {
        "words": [
            {"w": "FROM", "t0": 0.07, "t1": 0.19},
            {"w": "MY", "t0": 0.17, "t1": 0.31},
            {"w": "PRODUCT", "t0": 0.35, "t1": 0.50},
            {"w": "USE", "t0": 0.49, "t1": 0.58},
            {"w": "THE", "t0": 0.58, "t1": 0.68},
            {"w": "MAKE", "t0": 0.90, "t1": 1.00},
            {"w": "THE", "t0": 1.00, "t1": 1.12},
        ]
    }
    edl = {
        "clip_id": "cap_overlap_check",
        "niche": "tech",
        "schema_version": "1.0.0",
        "effects": [
            {
                "id": "cap_main",
                "type": "caption_style",
                "start": 0.0,
                "end": 2.0,
                "rationale": "Primary kinetic captions for clip dialogue.",
                "params": {"style": "podcast", "max_words_per_group": 2},
            }
        ],
    }
    res = compose(edl, vid, transcript, out_dir=tmp_path / "proj", duration_s=2.0)
    assert res.ok, res.errors
    html_text = Path(res.html_path).read_text(encoding="utf-8")
    cap_divs = _extract_cap_divs(html_text, div_prefix="cap_main-g")
    assert cap_divs, "expected composed caption groups in HTML"
    for i in range(len(cap_divs) - 1):
        id_a, s_a, d_a = cap_divs[i]
        id_b, s_b, _ = cap_divs[i + 1]
        assert s_a + d_a + 0.001 < s_b, f"{id_a} [{s_a}+{d_a}] overlaps {id_b} [{s_b}]"


def test_edit_document_deoverlaps_captions_and_renders_clean_director_overlays(tmp_path: Path) -> None:
    doc = {
        "style": "p3",
        "clip_id": "ed_cap_overlap",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 10.0,
        "source": {"path": str(tmp_path / "missing.mp4"), "sha256": "a" * 64},
        "layout_segments": [{"t0": 0.0, "t1": 10.0, "type": "blur_fit", "crops": []}],
        "captions": [
            {
                "t0": 0.10,
                "t1": 0.28,
                "words": [{"w": "FROM", "t0": 0.10, "t1": 0.28}],
                "emphasis": [],
                "anim": "swipe_up",
                "style": "p3",
            },
            {
                "t0": 0.27,
                "t1": 0.44,
                "words": [{"w": "MY", "t0": 0.27, "t1": 0.44}],
                "emphasis": [],
                "anim": "swipe_up",
                "style": "p3",
            },
            {
                "t0": 0.44,
                "t1": 0.85,
                "words": [
                    {"w": "42%", "t0": 0.44, "t1": 0.65},
                    {"w": "PRODUCT", "t0": 0.66, "t1": 0.85},
                ],
                "emphasis": [0],
                "anim": "swipe_up",
                "style": "p3",
            },
        ],
        "matte_ranges": [],
        "hero_text": [],
        "fx": [{"t": 0.04, "type": "shake", "intensity": 0.5, "dur": 0.35, "seed": 1}],
        "sfx": [],
        "meta": {
            "schema_version": "1.0.0",
            "niche": "tech",
            "style_reason": "Explainer",
            "style_overrides": {
                "director_overlays": [
                    {
                        "kind": "hook_title",
                        "text": "WHY PRODUCT BEAT ODDS",
                        "t0": 0.12,
                        "t1": 2.40,
                        "y_pct": 14.5,
                        "anim": "swipe_up",
                        "accent_color": "#FFE45E",
                        "theme": "light_clean",
                        "font_size": 64,
                    },
                    {
                        "kind": "stat_callout",
                        "text": "42%",
                        "subtext": "REVENUE",
                        "t0": 5.00,
                        "t1": 6.80,
                        "y_pct": 18.0,
                        "anim": "pop",
                        "accent_color": "#38BDF8",
                        "theme": "solid_accent",
                        "font_size": 74,
                    },
                ]
            },
        },
    }

    built = build_edit_project(doc, load_style("p3"), None, out_dir=tmp_path / "ed_proj", duration_s=10.0)
    assert built.ok, built.errors
    html_text = Path(built.html_path).read_text(encoding="utf-8")

    # Consecutive captions must stay strictly separated past GSAP's +0.001 exit mark.
    cap_divs = _extract_cap_divs(html_text, div_prefix="cap-")
    assert len(cap_divs) == 3
    for i in range(len(cap_divs) - 1):
        id_a, s_a, d_a = cap_divs[i]
        id_b, s_b, _ = cap_divs[i + 1]
        assert d_a >= 0.12
        assert s_a + d_a + 0.001 < s_b, f"{id_a} [{s_a}+{d_a}] collides with {id_b} [{s_b}]"

    # Director overlays are rendered in #overlay-layer with explicit GSAP zero-opacity guards.
    assert '<div id="overlay-layer">' in html_text
    assert "WHY PRODUCT BEAT ODDS" in html_text
    assert "42%" in html_text
    assert 'tl.set("#ov-0-in", {opacity: 0}, 0);' in html_text

    # Anti-slop static lint must pass when node is installed.
    if shutil.which("node"):
        lint_proc = subprocess.run(
            ["node", "scripts/qa_dom_lint.mjs", str(built.html_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert lint_proc.returncode == 0, f"qa_dom_lint failed:\n{lint_proc.stdout}\n{lint_proc.stderr}"


def test_edit_stages_handles_sgn0zow_overlapping_words_pretrim_drift_and_director_wiring(
    tmp_path: Path,
) -> None:
    src = tmp_path / "pretrim_sample.mp4"
    src.write_bytes(b"fake-video-stream-sgn0zow")
    words = _make_sgn0zow_style_words()

    sanitized = _transcript_words({"words": words})
    for a, b in zip(sanitized, sanitized[1:]):
        assert a["t1"] <= b["t0"] + 1e-9
        assert a["t0"] <= b["t0"]

    duration = 16.50
    clip = ClipWindow(
        clip_id="sgn0zow_repro",
        source_path=str(src),
        start=0.0,
        end=duration,
        transcript={"words": words},
        clip_context={
            "niche": "tech / product explainer",
            "content_type": "editorial_explainer",
            "viral_title": "Why My Product Won",
            "hook_text": "From My Product",
        },
    )

    def _layout_with_drift(_clip, _transcript, _log):
        # Mimics pretrim audio/video mux overshoot (+0.08s > old 0.05 tolerance) and duplicate end keyframes.
        return {
            "layout_segments": [
                {
                    "t0": 0.0,
                    "t1": duration + 0.08,
                    "type": "single_face",
                    "crops": [
                        {
                            "track_id": 0,
                            "keyframes": [
                                {"t": 0.0, "x": 0.25, "y": 0.0, "w": 0.5, "h": 1.0},
                                {"t": duration + 0.02, "x": 0.26, "y": 0.0, "w": 0.5, "h": 1.0},
                                {"t": duration + 0.08, "x": 0.26, "y": 0.0, "w": 0.5, "h": 1.0},
                            ],
                        }
                    ],
                }
            ],
            "detections": {"faces": 1},
            "provenance": "test",
        }

    cache = EditCache(tmp_path / "cache")
    providers = Providers(layout=_layout_with_drift)

    reconciled = _reconcile_layout(_layout_with_drift(clip, {}, lambda _: None)["layout_segments"], duration)
    assert reconciled[0]["t1"] == round(duration, 6)
    kf_times = [k["t"] for k in reconciled[0]["crops"][0]["keyframes"]]
    assert kf_times == sorted(set(kf_times))

    res1 = run_edit_stages(clip, cache=cache, providers=providers, style="auto", emit=False)
    assert res1.ok, res1.errors
    assert res1.document is not None
    assert "editorial_explainer" in res1.director_skills

    # Strict EditDocument schema validation must pass with zero caption overlap and >= 0.25s display.
    parsed = parse_edit_document(res1.document)
    for cap in parsed.captions:
        assert round(cap.t1 - cap.t0, 3) >= 0.25
        for wa, wb in zip(cap.words, cap.words[1:]):
            assert wa.t0 <= wb.t0
    for left, right in zip(parsed.captions, parsed.captions[1:]):
        assert left.t1 <= right.t0 - 0.004

    # P3 editorial clips >= 8s must emit tasteful punch_zoom accents plus director overlays.
    assert any(fx.type == "punch_zoom" for fx in parsed.fx)
    overlays = (res1.document.get("meta") or {}).get("style_overrides", {}).get("director_overlays", [])
    assert len(overlays) >= 2
    assert overlays[0]["kind"] == "hook_title"
    assert overlays[0]["t0"] < 1.0

    # Warm cache repeatability preserved.
    res2 = run_edit_stages(clip, cache=cache, providers=providers, style="auto", emit=False)
    assert res2.ok
    assert res2.document == res1.document
