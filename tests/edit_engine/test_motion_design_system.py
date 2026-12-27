"""Motion Templates v2: hidden design system, skills, cues and edit-stage wiring."""

from __future__ import annotations

import copy
from pathlib import Path

from backend.pipeline.design_system import (
    DESIGN_SYSTEM_VERSION,
    DESIGN_TEMPLATE_IDS,
    TEMPLATE_IDS,
    apply_motion_design,
    build_motion_cues,
    design_skill_digest,
    design_tokens,
    select_design_template,
)
from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.pipeline.events import EventBus
from schemas.edit import parse_edit_document, validate_edit_document


def _base_document(*, duration: float = 16.0, captions=None, fx=None, sfx=None, overrides=None) -> dict:
    return {
        "style": "p3",
        "clip_id": "motion_design_test",
        "fps": 30,
        "size": [1080, 1920],
        "duration": duration,
        "source": {"path": "/tmp/motion_design.mp4", "sha256": "0" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7},
                            {"t": duration, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7},
                        ],
                    }
                ],
            }
        ],
        "captions": captions if captions is not None else [],
        "matte_ranges": [],
        "hero_text": [],
        "fx": fx if fx is not None else [],
        "sfx": sfx if sfx is not None else [],
        "meta": {
            "schema_version": "1.0.0",
            "niche": "education",
            "style_reason": "test",
            **({"style_overrides": overrides} if overrides is not None else {}),
            "hashes": {},
        },
    }


def _caption_words_sequence(texts, *, start: float = 0.2, step: float = 0.32) -> list[dict]:
    words = []
    t = start
    for text in texts:
        words.append({"w": text, "t0": round(t, 3), "t1": round(t + step * 0.8, 3)})
        t += step
    return words


def _simple_captions(texts, *, start: float = 0.2, step: float = 0.32, style: str = "p3") -> list[dict]:
    words = _caption_words_sequence(texts, start=start, step=step)
    captions = []
    for index in range(0, len(words), 3):
        chunk = words[index : index + 3]
        captions.append(
            {
                "t0": chunk[0]["t0"],
                "t1": chunk[-1]["t1"],
                "words": chunk,
                "emphasis": [0],
                "anim": "pop",
                "style": style,
            }
        )
    return captions


def test_tokens_contract_and_variants():
    tokens = design_tokens()
    assert tokens["version"] == DESIGN_SYSTEM_VERSION == "relativ-motion-v2"
    assert tokens["template"] == "editorial_paper"
    assert tokens["variant"] == "vivid"
    assert tokens["fonts"] == {
        "display": "Anton",
        "text": "Inter",
        "display_file": "Anton-Regular.ttf",
        "text_file": "Inter-ExtraBold.ttf",
    }
    assert tokens["colors"]["ink"] == "#101114"
    assert tokens["colors"]["paper"] == "#F7F3EA"
    assert tokens["colors"]["accent"] == "#FFD233"
    assert tokens["colors"]["muted"] == "#6B6A63"
    assert tokens["colors"]["surface"] == "#FFFDF7"
    assert tokens["colors"]["on_accent"] == "#101114"
    assert tokens["type"] == {
        "hero": 196,
        "display": 148,
        "headline": 92,
        "title": 64,
        "body": 52,
        "caption": 76,
        "label": 30,
        "overline": 26,
    }
    assert tokens["layout"]["caption_center_y_pct"] == 78
    assert tokens["layout"]["safe_bottom"] == 250
    assert tokens["motion"]["easing"]["outExpo"] == [0.16, 1, 0.3, 1]
    assert tokens["motion"]["base_ms"] == 280
    assert tokens["motion"]["stagger_ms"] == 85
    assert tokens["motion"]["settle_s"] == 0.55
    assert tokens["grade"] == {
        "brightness": 0.97,
        "contrast": 1.16,
        "saturate": 1.02,
        "vignette": 0.28,
        "grain": 0.035,
    }
    assert tokens["opening"] == {
        "flash": True,
        "flash_ms": 133,
        "zoom_from": 1.15,
        "zoom_ms": 520,
    }
    assert tokens["caption"] == {
        "font_size": 76,
        "y_pct": 78,
        "max_words": 4,
        "plate": True,
        "accent": "#FFD233",
    }
    assert tokens["audio"]["target_lufs"] == -14.0
    assert tokens["audio"]["true_peak_db"] == -1.5
    assert tokens["audio"]["sfx_palette"] == ["hit", "whoosh", "pop"]

    calm = design_tokens("editorial_paper", "calm")
    assert calm["variant"] == "calm"
    assert calm["opening"]["flash"] is False
    assert calm["grade"]["vignette"] < tokens["grade"]["vignette"]
    assert calm["grade"]["contrast"] < tokens["grade"]["contrast"]
    assert calm["colors"] == tokens["colors"]
    assert calm["fonts"] == tokens["fonts"]

    for template in DESIGN_TEMPLATE_IDS:
        for variant in ("vivid", "calm"):
            resolved = design_tokens(template, variant)
            assert resolved["template"] == template
            assert resolved["variant"] == variant
            assert resolved["fonts"]["display"] == "Anton"
            assert resolved["colors"]["accent"] == "#FFD233"


def test_hidden_template_selection_is_deterministic():
    assert select_design_template(style="p2") == "kinetic_bold"
    assert select_design_template(style="clean") == "clean_mono"
    assert select_design_template(content_type="finance_news") == "modern_newsroom"
    assert select_design_template(niche="wellness and lifestyle") == "soft_premium"
    assert select_design_template(content_type="editorial_explainer") == "editorial_paper"
    assert select_design_template(style="p3", niche="education") == "editorial_paper"
    assert select_design_template(style="p2") == select_design_template(style="p2")
    assert set(DESIGN_TEMPLATE_IDS) == {
        "editorial_paper",
        "kinetic_bold",
        "modern_newsroom",
        "soft_premium",
        "clean_mono",
    }


def test_design_skill_digest_is_compact_markdown_with_rules():
    digest = design_skill_digest()
    assert isinstance(digest, str)
    assert digest.startswith("# RelatiV Motion Design System v2")
    assert 200 < len(digest) < 12000
    for needle in (
        "Anton",
        "Inter",
        "#FFD233",
        "78%",
        "hook_flash",
        "list_reveal",
        "comparison_fullscreen",
        "behind_head",
        "callout_annotation",
        "scene_transition",
        "faceless",
    ):
        assert needle in digest
    assert digest == design_skill_digest()
    skill_dir = Path(__file__).resolve().parents[2] / "backend" / "pipeline" / "design_skills"
    assert 6 <= len(list(skill_dir.glob("*.md"))) <= 8


def test_build_motion_cues_maps_all_catalog_specs_and_opening():
    duration = 30.0
    specs = [
        "gfx_kinetic_stat",
        "gfx_list_reveal",
        "gfx_path_steps",
        "gfx_two_state_compare",
        "gfx_quote_card",
        "gfx_hook_card",
        "gfx_chapter_card",
        "gfx_callout_arrow",
    ]
    expected = [
        "big_number",
        "list_reveal",
        "list_reveal",
        "comparison_fullscreen",
        "quote_tagline",
        "hook_flash",
        "fullscreen_scene",
        "callout_annotation",
    ]
    graphics = []
    for index, (spec, template) in enumerate(zip(specs, expected)):
        t0 = round(1.0 + index * 3.0, 3)
        t1 = round(t0 + 2.2, 3)
        slots = {"title": f"title {index}", "value": "42%", "label": "growth"}
        reveals = []
        if spec == "gfx_list_reveal":
            slots = {"item_1": "first", "item_2": "second", "item_3": "third"}
            reveals = [
                {"slot": "item_1", "word_id": "w0", "t": t0},
                {"slot": "item_2", "word_id": "w1", "t": round(t0 + 0.5, 3)},
                {"slot": "item_3", "word_id": "w2", "t": round(t0 + 1.0, 3)},
            ]
        elif spec == "gfx_two_state_compare":
            slots = {
                "title": "THE SHIFT",
                "left_label": "BEFORE",
                "left_value": "conversation",
                "right_label": "AFTER",
                "right_value": "commitment",
            }
            reveals = [
                {"slot": "left_value", "word_id": "w3", "t": t0},
                {"slot": "right_value", "word_id": "w4", "t": round(t0 + 1.1, 3)},
            ]
        else:
            reveals = [{"slot": "value", "word_id": "w5", "t": t0}]
        graphics.append(
            {
                "id": f"gfx_{index}",
                "spec_id": spec,
                "kind": "overlay",
                "t0": t0,
                "t1": t1,
                "anchor": "top" if template == "list_reveal" else "center",
                "slots": slots,
                "reveals": reveals,
                "motion": {"in_ms": 260, "stagger_ms": 90, "gsap_ease": "power3.out", "settle_s": 0.6},
                "reason": f"reason {index}",
            }
        )
    transcript = {
        "words": [
            {"word": f"word{i}", "start": 0.1 + i * 0.2, "end": 0.25 + i * 0.2}
            for i in range(12)
        ]
    }
    captions = _simple_captions([f"word{i}" for i in range(12)], start=0.1, step=0.2)
    document = _base_document(duration=duration, captions=captions, overrides={"graphics": graphics})

    cues = build_motion_cues(document, transcript=transcript, captions=captions, hook_text="Why this works")
    assert len(cues) == len(graphics) + 1
    opening = cues[0]
    assert opening["id"] == "mc_0"
    assert opening["template"] == "hook_flash"
    assert opening["t0"] == 0.0
    assert opening["slots"]["headline"] == "Why this works"
    assert opening["slots"]["kicker"]
    assert opening["sfx"] == [{"t": 0.0, "id": "hit", "lufs": -16}]
    assert opening["t1"] == round(min(3.0, graphics[0]["t0"] - 0.12), 3)

    mapped = cues[1:]
    assert [cue["template"] for cue in mapped] == expected
    for cue in cues:
        assert cue["template"] in TEMPLATE_IDS
        assert cue["variant"] == "vivid"
        assert cue["accent"] == "#FFD233"
        assert cue["t0"] < cue["t1"]
        assert set(cue) >= {
            "id", "template", "variant", "t0", "t1", "anchor", "slots", "items",
            "reveals", "emphasis_word_ids", "accent", "motion", "sfx", "reason",
        }
        assert cue["motion"]["ease"] in {"outExpo", "outQuint", "inOutCubic", "inCubic"}
    for left, right in zip(cues, cues[1:]):
        assert left["t1"] <= right["t0"] + 1e-9

    compare = next(cue for cue in mapped if cue["template"] == "comparison_fullscreen")
    assert compare["anchor"] == "fullscreen"
    assert compare["slots"]["left_value"] == "conversation"
    assert compare["t0"] == graphics[3]["t0"]
    assert compare["t1"] == graphics[3]["t1"]
    assert compare["reason"] == "reason 3"
    assert [item["slot"] for item in compare["items"]] == ["left", "right"]
    assert [item["label"] for item in compare["items"]] == ["conversation", "commitment"]
    assert [item["emphasis"] for item in compare["items"]] == [False, True]
    assert compare["emphasis_word_ids"] == ["w4"]
    assert {"t": compare["t0"], "id": "whoosh", "lufs": -18} in compare["sfx"]
    assert any(cue["id"] == "pop" and cue["t"] == round(compare["t0"] + 1.1, 3) for cue in compare["sfx"])

    list_cue = mapped[1]
    assert list_cue["template"] == "list_reveal"
    assert [item["label"] for item in list_cue["items"]] == ["first", "second", "third"]
    assert [item["emphasis"] for item in list_cue["items"]] == [False, False, True]
    assert list_cue["emphasis_word_ids"] == ["w2"]


def test_visual_addon_v3_maps_all_remaining_catalog_shapes():
    duration = 36.0
    specs = [
        ("gfx_callout_arrow", {"label": "this part"}),
        ("gfx_screen_magnifier", {"label": "the publish button", "detail": "stays visible in the corner"}),
        ("gfx_lower_third", {"name": "Dana Whitfield", "role": "founder, northfield studio"}),
        ("gfx_name_tag", {"name": "Dana"}),
        ("gfx_progress_bar", {"label": "step 3 of 5"}),
        ("gfx_transition_wipe", {"title": "meanwhile"}),
        ("gfx_logo_sting", {"brand": "northfield"}),
        ("gfx_end_card", {"title": "full episode in the description", "subtitle": "new drops every tuesday", "cta": "follow for part two"}),
    ]
    expected = {
        "gfx_callout_arrow": "callout_annotation",
        "gfx_screen_magnifier": "callout_annotation",
        "gfx_lower_third": "identity_plate",
        "gfx_name_tag": "identity_plate",
        "gfx_progress_bar": "progress_rail",
        "gfx_transition_wipe": "scene_transition",
        "gfx_logo_sting": "brand_sting",
        "gfx_end_card": "end_card_cta",
    }
    graphics = []
    for index, (spec, slots) in enumerate(specs):
        t0 = round(1.0 + index * 3.0, 3)
        graphics.append(
            {
                "id": f"gfx_{index}",
                "spec_id": spec,
                "kind": "overlay",
                "t0": t0,
                "t1": round(t0 + 2.2, 3),
                "anchor": "center",
                "slots": slots,
                "reveals": [],
                "reason": f"reason {index}",
            }
        )
    document = _base_document(duration=duration, overrides={"graphics": graphics})
    cues = build_motion_cues(document, hook_text="Why this works")[1:]
    assert [cue["template"] for cue in cues] == [expected[spec] for spec, _ in specs]
    by_template = {cue["template"]: cue for cue in cues}
    assert by_template["progress_rail"]["placement"] == "overlay"
    assert by_template["progress_rail"]["anchor"] == "top_lane"
    assert by_template["scene_transition"]["placement"] == "fullscreen"
    assert by_template["scene_transition"]["anchor"] == "fullscreen"
    assert by_template["end_card_cta"]["placement"] == "fullscreen"
    assert by_template["identity_plate"]["placement"] == "overlay"
    assert by_template["callout_annotation"]["placement"] == "overlay"
    assert all(cue["items"] == [] for cue in cues)
    assert by_template["end_card_cta"]["slots"]["cta"] == "follow for part two"
    assert by_template["callout_annotation"]["slots"]["detail"].startswith("stays visible")


def test_behind_head_requires_covering_matte_and_degrades_to_fullscreen():
    word_cue = {
        "id": "gfx_word",
        "spec_id": "bd_word_behind",
        "kind": "backdrop",
        "t0": 2.0,
        "t1": 4.5,
        "anchor": "center",
        "slots": {"word": "DISTRIBUTION"},
        "reveals": [],
        "reason": "word behind the speaker",
    }
    no_matte = _base_document(duration=10.0, overrides={"graphics": [word_cue]})
    fallback = build_motion_cues(no_matte, hook_text="Hook")[1]
    assert fallback["template"] == "behind_head"
    assert fallback["placement"] == "fullscreen"
    assert fallback["anchor"] == "fullscreen"

    covered = _base_document(duration=10.0, overrides={"graphics": [word_cue]})
    covered["matte_ranges"] = [
        {
            "t0": 1.8,
            "t1": 4.8,
            "enabled": True,
            "qc": {"accepted": True},
            "cutout_path": "cutout.webm",
        }
    ]
    placed = build_motion_cues(covered, hook_text="Hook")[1]
    assert placed["template"] == "behind_head"
    assert placed["placement"] == "behind_head"
    assert placed["anchor"] == "behind_head"

    partial = _base_document(duration=10.0, overrides={"graphics": [word_cue]})
    partial["matte_ranges"] = [
        {
            "t0": 2.0,
            "t1": 2.4,
            "enabled": True,
            "qc": {"accepted": True},
            "cutout_path": "cutout.webm",
        },
        {
            "t0": 2.0,
            "t1": 9.0,
            "enabled": False,
            "qc": {"accepted": True},
            "cutout_path": "cutout.webm",
        },
    ]
    rejected = build_motion_cues(partial, hook_text="Hook")[1]
    assert rejected["placement"] == "fullscreen"


def test_faceless_documents_are_flagged_in_motion_design():
    captions = _simple_captions(["Faceless", "edits", "need", "beats"], start=0.2, step=0.35)
    raw = _base_document(
        duration=8.0,
        captions=captions,
        overrides={"content_type": "faceless_explainer"},
    )
    result = apply_motion_design(raw, captions=captions, style="p3", hook_text="No face needed")
    design = result["meta"]["style_overrides"]["motion_design"]
    assert design["faceless"] is True
    assert design["canvas"] == "paper"
    assert design["visual_addon"] == "relativ-visual-v3"

    normal = apply_motion_design(
        _base_document(duration=8.0, captions=captions),
        captions=captions,
        style="p3",
        hook_text="Talking head",
    )
    normal_design = normal["meta"]["style_overrides"]["motion_design"]
    assert normal_design["faceless"] is False
    assert normal_design["canvas"] == "video"


def test_opening_hook_text_fallbacks():
    captions = _simple_captions(
        ["Nobody", "told", "me", "that", "editing", "short", "clips", "could", "be", "this", "fast"],
        start=0.1,
        step=0.25,
    )
    raw = _base_document(duration=10.0, captions=captions)
    cue = build_motion_cues(raw, captions=captions, hook_text="My explicit hook")[0]
    assert cue["slots"]["headline"] == "My explicit hook"

    overlay = _base_document(
        duration=10.0,
        captions=captions,
        overrides={"director_overlays": [{"kind": "hook_title", "text": "WHY PRODUCT BEAT ODDS"}]},
    )
    cue = build_motion_cues(overlay, captions=captions)[0]
    assert cue["slots"]["headline"] == "WHY PRODUCT BEAT ODDS"

    cue = build_motion_cues(raw, captions=captions)[0]
    assert cue["slots"]["headline"] == "Nobody told me that editing short"
    assert len(cue["slots"]["headline"].split()) <= 6
    assert cue["t1"] == 2.8
    assert cue["sfx"][0]["id"] == "hit"


def test_apply_regroups_captions_and_preserves_every_word():
    texts = ["So", "the", "extraordinary", "commitment", "matters", "most", "when", "teams", "ship", "daily"]
    words = _caption_words_sequence(texts, start=0.1, step=0.31)
    # Deliberately one-word captions at the edges and legacy anim/style.
    captions = [
        {
            "t0": word["t0"],
            "t1": word["t1"],
            "words": [word],
            "emphasis": [],
            "anim": "pop",
            "style": "clean",
        }
        for word in words
    ]
    raw = _base_document(duration=10.0, captions=captions)
    before = copy.deepcopy(raw)
    result = apply_motion_design(raw, captions=captions, style="p3")

    assert raw == before  # input not mutated
    out_captions = result["captions"]
    assert out_captions
    assert [w["w"] for cap in out_captions for w in cap["words"]] == texts
    assert out_captions[0]["t0"] == round(words[0]["t0"], 3)
    for cap in out_captions:
        assert 2 <= len(cap["words"]) <= 4
        assert cap["y_pct"] == 78.0
        assert cap["anim"] == "swipe_up"
        assert cap["style"] == "clean"
        assert cap["t1"] - cap["t0"] >= 0.25 - 1e-6
        assert cap["emphasis"]
        idx = cap["emphasis"][0]
        emphasized = cap["words"][idx]["w"]
        content = [w["w"] for w in cap["words"] if w["w"].lower().strip(".,!?;:") not in {"so", "the", "when"}]
        candidates = content or [w["w"] for w in cap["words"]]
        assert len(emphasized.strip(".,!?;:")) == max(len(c.strip(".,!?;:")) for c in candidates)
    for left, right in zip(out_captions, out_captions[1:]):
        assert left["t1"] <= right["t0"] - 0.004
    assert validate_edit_document(result) == []
    parse_edit_document(result)


def test_punch_cadence_snaps_avoids_existing_and_adds_whooshes():
    texts = [f"word{index}" for index in range(44)]
    captions = _simple_captions(texts, start=0.2, step=0.31)
    existing_fx = [
        {"t": 0.04, "type": "shake", "intensity": 0.62, "dur": 0.42, "seed": 7},
        {"t": 2.0, "type": "punch_zoom", "intensity": 0.26, "dur": 0.28, "seed": 0},
    ]
    existing_sfx = [{"t": 0.04, "id": "hit", "lufs": -16}, {"t": 2.0, "id": "whoosh", "lufs": -22}]
    beats = [{"t0": 1.2}, {"t0": 5.2}, {"t0": 9.2}, {"t0": 13.2}]
    raw = _base_document(
        duration=15.0,
        captions=captions,
        fx=existing_fx,
        sfx=existing_sfx,
        overrides={"story_beats": beats},
    )
    result = apply_motion_design(raw, captions=captions, beats=beats, style="p3")

    fx = result["fx"]
    assert any(item == existing_fx[0] for item in fx)
    assert any(item["t"] == 2.0 and item["type"] == "punch_zoom" for item in fx)
    punches = [item for item in fx if item["type"] == "punch_zoom"]
    assert len(punches) >= 3
    assert [item["t"] for item in punches] == sorted(item["t"] for item in punches)
    for left, right in zip(punches, punches[1:]):
        assert right["t"] - left["t"] >= 2.2 - 1e-6
    new_punches = [item for item in punches if item["t"] != 2.0]
    assert len(new_punches) >= 2
    caption_starts = {round(cap["t0"], 3) for cap in result["captions"]}
    beat_starts = {round(beat["t0"], 3) for beat in beats}
    for item in new_punches:
        assert item["t"] in caption_starts | beat_starts
        assert 0.24 <= item["intensity"] <= 0.32
        assert item["dur"] == 0.30
        assert item["seed"] == 0
        assert abs(item["t"] - 2.0) >= 2.2 - 1e-6
    # Cadence of new punches stays in the ~3.5-4.5s band.
    for left, right in zip(new_punches, new_punches[1:]):
        assert 3.5 - 1e-6 <= right["t"] - left["t"] <= 4.5 + 1e-6
    assert 3.4 <= punches[1]["t"] - punches[0]["t"] <= 4.6
    whooshes = [item for item in result["sfx"] if item["id"] == "whoosh"]
    for item in new_punches:
        matches = [cue for cue in whooshes if abs(cue["t"] - item["t"]) < 0.02]
        assert len(matches) == 1
        assert matches[0]["lufs"] == -22
    assert len({(round(c["t"], 3), c["id"]) for c in result["sfx"]}) == len(result["sfx"])


def test_motion_design_metadata_grade_calm_and_determinism():
    captions = _simple_captions(["Editing", "short", "clips", "saves", "hours"], start=0.2, step=0.35)
    raw = _base_document(
        duration=12.0,
        captions=captions,
        overrides={
            "graphics": [
                {
                    "id": "gfx_0",
                    "spec_id": "gfx_kinetic_stat",
                    "t0": 2.0,
                    "t1": 4.5,
                    "slots": {"value": "42%", "label": "faster"},
                    "reveals": [{"slot": "value", "word_id": "w0", "t": 2.0}],
                    "reason": "stat",
                }
            ]
        },
    )
    first = apply_motion_design(raw, captions=captions, style="p3", hook_text="Faster edits")
    second = apply_motion_design(raw, captions=captions, style="p3", hook_text="Faster edits")
    assert first == second
    assert validate_edit_document(first) == []
    parse_edit_document(first)

    overrides = first["meta"]["style_overrides"]
    design = overrides["motion_design"]
    assert design["version"] == DESIGN_SYSTEM_VERSION
    assert design["template"] in DESIGN_TEMPLATE_IDS
    assert design["variant"] == "vivid"
    assert design["tokens"]["version"] == DESIGN_SYSTEM_VERSION
    assert design["grade"] == overrides["grade"] == design_tokens(design["template"], "vivid")["grade"]
    assert design["opening"]["zoom_from"] == 1.15
    assert design["caption"] == {
        "font_size": 76,
        "y_pct": 78,
        "max_words": 4,
        "plate": True,
        "accent": "#FFD233",
    }
    assert design["audio"]["target_lufs"] == -14.0
    assert overrides["motion_cues"]
    assert overrides["motion_cues"][0]["template"] == "hook_flash"

    calm_raw = copy.deepcopy(raw)
    calm_raw["meta"]["style_overrides"]["style_blueprint"] = {"density": 0.3}
    calm = apply_motion_design(calm_raw, captions=captions, style="p3", hook_text="Faster edits")
    calm_design = calm["meta"]["style_overrides"]["motion_design"]
    assert calm_design["variant"] == "calm"
    assert calm_design["opening"]["flash"] is False
    assert calm_design["grade"]["vignette"] < design["grade"]["vignette"]
    assert validate_edit_document(calm) == []

    low_density = copy.deepcopy(raw)
    low_density["meta"]["style_overrides"]["graphics_density"] = 0.2
    low = apply_motion_design(low_density, captions=captions, style="p3")
    assert low["meta"]["style_overrides"]["motion_design"]["variant"] == "calm"


def _integration_transcript(text: str, *, step: float = 0.55) -> dict:
    words = []
    t = 0.2
    for token in text.split():
        words.append({"word": token, "start": round(t, 3), "end": round(t + step * 0.8, 3)})
        t += step
    return {
        "language": "en",
        "duration_s": words[-1]["end"],
        "segments": [{"start": 0.1, "end": words[-1]["end"], "text": text, "words": words}],
    }


def _integration_layout(clip, _transcript, _progress) -> dict:
    return {
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": clip.duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                            {"t": clip.duration, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                        ],
                    }
                ],
            }
        ],
        "detections": [{"track_id": 1, "confidence": 0.9}],
        "provenance": "test",
    }


def test_run_edit_stages_integrates_motion_design_and_preview_count(tmp_path):
    src = tmp_path / "motion_source.mp4"
    src.write_bytes(b"fake-video-stream")
    text = (
        "Now I mark the claim, find the proof, then cut the rest. "
        "First I write the hook, record the proof, then polish the cut. "
        "Then I test the hook, fix the pacing, then ship the edit."
    )
    transcript = _integration_transcript(text)
    clip = ClipWindow(
        clip_id="motion_integration",
        source_path=str(src),
        start=0.0,
        end=16.0,
        proxy_path=str(src),
        clip_context={"niche": "education", "hook_text": "Mark the claim"},
    )
    plan = {
        "version": "graphic-direction-v1",
        "source": "provider",
        "beats": [{"id": "b0", "t0": 1.0, "t1": 4.0, "intent": "list"}],
        "graphics": [
            {
                "id": "gfx_0",
                "spec_id": "gfx_two_state_compare",
                "kind": "overlay",
                "t0": 1.2,
                "t1": 4.2,
                "anchor": "center",
                "slots": {
                    "title": "THE SHIFT",
                    "left_label": "OLD",
                    "left_value": "mark the claim",
                    "right_label": "NEW",
                    "right_value": "find the proof",
                },
                "reveals": [
                    {"slot": "left_value", "word_id": "w2", "t": 1.2},
                    {"slot": "right_value", "word_id": "w5", "t": 2.8},
                ],
                "reason": "Compare the two steps.",
            }
        ],
        "skipped": [],
        "errors": [],
    }
    providers = Providers(
        transcript=lambda _clip, _progress: transcript,
        layout=_integration_layout,
        graphics=lambda _context: plan,
    )
    cache = EditCache(tmp_path / "cache")
    bus = EventBus()
    cold = run_edit_stages(
        clip,
        run_id="motion_cold",
        cache=cache,
        bus=bus,
        providers=providers,
        style="p3",
    )
    assert cold.ok, cold.errors
    document = cold.document
    assert validate_edit_document(document) == []
    parsed = parse_edit_document(document)
    overrides = document["meta"]["style_overrides"]
    assert overrides["motion_design"]["version"] == DESIGN_SYSTEM_VERSION
    cues = overrides["motion_cues"]
    assert cues and cues[0]["template"] == "hook_flash"
    assert cues[0]["slots"]["headline"] == "Mark the claim"
    assert any(cue["template"] == "comparison_fullscreen" for cue in cues)
    assert parsed.captions
    assert all(cap.y_pct == 78.0 for cap in parsed.captions)
    assert all(cap.anim == "swipe_up" for cap in parsed.captions)
    assert all(2 <= len(cap.words) <= 4 for cap in parsed.captions)
    assert any(fx.type == "punch_zoom" for fx in parsed.fx)
    assert overrides["grade"]["contrast"] == design_tokens()["grade"]["contrast"]
    preview = [event for event in bus.history("motion_cold") if event.stage == "preview_ready"][-1]
    assert preview.payload["motion_templates"] == len(cues)

    warm = run_edit_stages(
        clip,
        run_id="motion_warm",
        cache=cache,
        bus=EventBus(),
        providers=providers,
        style="p3",
    )
    assert warm.ok
    assert warm.document == cold.document
