"""Unit tests for Phase 7 motion_library package."""

from __future__ import annotations

import pytest

from motion_library import (
    CATEGORIES,
    COMPONENT_REGISTRY,
    MotionSnippet,
    badge,
    build_component,
    callout_pill,
    camera_push,
    collage_card,
    get_component,
    gradient_mesh,
    kinetic_title,
    list_components,
    progress_bar,
    slide_reveal,
    split_frame,
    spring_pop,
    stat_counter,
    subtle_grid,
    to_html_document,
)


def _assert_hyperframes_compatible(snippet: MotionSnippet) -> None:
    assert isinstance(snippet, MotionSnippet)
    assert snippet.category in CATEGORIES
    assert snippet.element_id
    assert 'window.__timelines["main"]' in snippet.gsap
    assert "paused: true" in snippet.gsap
    assert "Math.random" not in snippet.gsap
    assert "Date.now" not in snippet.gsap
    assert "NaN" not in snippet.gsap
    assert "Infinity" not in snippet.gsap


class TestRegistryAndComposition:
    def test_registry_has_all_twelve_components_across_five_categories(self) -> None:
        assert len(CATEGORIES) == 5
        assert len(COMPONENT_REGISTRY) == 12
        expected = {
            "typography": {"kinetic_title", "callout_pill"},
            "graphics": {"stat_counter", "progress_bar", "badge"},
            "image_compositions": {"collage_card", "split_frame"},
            "backgrounds": {"gradient_mesh", "subtle_grid"},
            "motion_presets": {"spring_pop", "slide_reveal", "camera_push"},
        }
        for cat, names in expected.items():
            found = {s.name for s in list_components(cat)}
            assert found == names

        with pytest.raises(ValueError):
            list_components("unknown_cat")
        with pytest.raises(KeyError):
            get_component("nonexistent")

    def test_build_component_and_serialization(self) -> None:
        snip = build_component("badge", "NEW", variant="success", start_s=0.5, duration_s=1.8)
        _assert_hyperframes_compatible(snip)
        d = snip.as_dict()
        assert d["name"] == "badge"
        assert d["category"] == "graphics"
        assert d["start_s"] == 0.5
        assert d["duration_s"] == 1.8
        bundle = snip.render_bundle()
        assert "<style>" in bundle
        assert "<script>" in bundle
        assert snip.element_id in bundle

    def test_to_html_document_composes_hyperframes_page(self) -> None:
        snippets = [
            gradient_mesh(duration_s=4.0),
            subtle_grid(duration_s=4.0),
            kinetic_title("Ship Faster Today", accent_word="Faster", start_s=0.2, duration_s=2.5),
            stat_counter(99.4, suffix="%", label="Uptime", decimals=1, start_s=0.8, duration_s=2.4),
            camera_push("#ml-kinetic-title", start_s=0.2, duration_s=2.5),
        ]
        doc = to_html_document(snippets, width=1080, height=1920, fps=30, title="Test Comp")
        assert "<!doctype html>" in doc
        assert 'data-composition-id="main"' in doc
        assert 'data-width="1080"' in doc
        assert 'data-height="1920"' in doc
        assert 'data-fps="30"' in doc
        assert 'data-duration="4"' in doc
        assert 'window.__timelines["main"] = gsap.timeline({ paused: true });' in doc
        for s in snippets:
            if s.html:
                assert s.element_id in doc


class TestTypographyComponents:
    def test_kinetic_title_splits_words_and_highlights_accent(self) -> None:
        snip = kinetic_title(
            "Build <Fast> Now!",
            subtitle="Zero boilerplate",
            accent_word="Now!",
            element_id="hero-title",
            start_s=0.5,
            duration_s=2.0,
        )
        _assert_hyperframes_compatible(snip)
        assert snip.element_id == "hero-title"
        assert "&lt;Fast&gt;" in snip.html
        assert 'class="ml-kt-word ml-kt-accent">Now!</span>' in snip.html
        assert "Zero boilerplate" in snip.html
        assert "tl.fromTo(\"#hero-title .ml-kt-word\"" in snip.gsap
        assert "tl.fromTo(\"#hero-title .ml-kt-sub\"" in snip.gsap

    def test_kinetic_title_validation(self) -> None:
        with pytest.raises(ValueError):
            kinetic_title("   ")
        with pytest.raises(ValueError):
            kinetic_title("Hello", align="diagonal")
        with pytest.raises(ValueError):
            kinetic_title("Hello", start_s=-0.1)
        with pytest.raises(ValueError):
            kinetic_title("Hello", duration_s=0.0)

    def test_callout_pill_renders_svg_and_escapes_text(self) -> None:
        snip = callout_pill('98% "Faster" <Builds>', start_s=1.0, duration_s=2.0)
        _assert_hyperframes_compatible(snip)
        assert "<svg" in snip.html
        assert "&lt;Builds&gt;" in snip.html
        assert "tl.fromTo(" in snip.gsap
        with pytest.raises(ValueError):
            callout_pill("")


class TestGraphicsComponents:
    def test_stat_counter_uses_deterministic_proxy_tween(self) -> None:
        snip = stat_counter(
            42.5,
            prefix="$",
            suffix="M",
            decimals=1,
            label="ARR",
            start_s=0.4,
            duration_s=2.5,
        )
        _assert_hyperframes_compatible(snip)
        assert "proxy.val.toFixed(1)" in snip.gsap
        assert "42.5" in snip.gsap
        assert "$</span>" in snip.html or 'ml-sc-prefix">$</span>' in snip.html
        assert "ARR" in snip.html
        with pytest.raises(ValueError):
            stat_counter(float("nan"))
        with pytest.raises(ValueError):
            stat_counter(10, decimals=6)

    def test_progress_bar_uses_scale_x_and_validates_bounds(self) -> None:
        snip = progress_bar(0.75, label="Upload", show_pct=True, start_s=0.2, duration_s=2.0)
        _assert_hyperframes_compatible(snip)
        assert "75%" in snip.html
        assert "scaleX: 0.75" in snip.gsap
        with pytest.raises(ValueError):
            progress_bar(1.2)
        with pytest.raises(ValueError):
            progress_bar(-0.1)

    def test_badge_variants(self) -> None:
        for variant in ("accent", "success", "warning", "danger", "neutral"):
            snip = badge("LIVE", variant=variant)
            _assert_hyperframes_compatible(snip)
            assert f'data-variant="{variant}"' in snip.html
            assert "<svg" in snip.html
        with pytest.raises(ValueError):
            badge("LIVE", variant="neon")


class TestImageCompositionComponents:
    def test_collage_card_fanned_layers_and_caption(self) -> None:
        snip = collage_card(
            ["a.jpg", "b.jpg", "c.jpg"],
            caption="Top 3 Moments",
            start_s=0.3,
            duration_s=3.0,
        )
        _assert_hyperframes_compatible(snip)
        assert snip.metadata["image_count"] == 3
        assert 'src="a.jpg"' in snip.html
        assert 'src="c.jpg"' in snip.html
        assert "Top 3 Moments" in snip.html
        assert "stagger: 0.08" in snip.gsap
        with pytest.raises(ValueError):
            collage_card([])

    def test_split_frame_vertical_and_horizontal(self) -> None:
        v_snip = split_frame("before.png", "after.png", left_label="Before", right_label="After")
        _assert_hyperframes_compatible(v_snip)
        assert "ml-sf-vertical" in v_snip.html
        assert "clip-path: inset(0 50% 0 0)" in v_snip.css

        h_snip = split_frame(
            "top.png",
            "bot.png",
            orientation="horizontal",
            split_pct=40.0,
        )
        _assert_hyperframes_compatible(h_snip)
        assert "ml-sf-horizontal" in h_snip.html
        assert "clip-path: inset(0 0 60% 0)" in h_snip.css

        with pytest.raises(ValueError):
            split_frame("", "b.png")
        with pytest.raises(ValueError):
            split_frame("a.png", "b.png", orientation="diagonal")
        with pytest.raises(ValueError):
            split_frame("a.png", "b.png", split_pct=100.0)


class TestBackgroundComponents:
    def test_gradient_mesh_animates_three_blobs(self) -> None:
        snip = gradient_mesh(colors=("#111", "#222", "#333", "#444"), duration_s=5.0)
        _assert_hyperframes_compatible(snip)
        assert "ml-gm-b1" in snip.html
        assert "ml-gm-b2" in snip.html
        assert "ml-gm-b3" in snip.html
        assert "duration: 5" in snip.gsap
        with pytest.raises(ValueError):
            gradient_mesh(colors=("#111",))

    def test_subtle_grid_renders_svg_pattern(self) -> None:
        snip = subtle_grid(cell_size_px=64, drift_px=32.0, duration_s=4.0)
        _assert_hyperframes_compatible(snip)
        assert "<pattern" in snip.html
        assert 'width="64" height="64"' in snip.html
        assert "x: 32, y: 32" in snip.gsap
        with pytest.raises(ValueError):
            subtle_grid(cell_size_px=2)


class TestMotionPresetComponents:
    def test_spring_pop(self) -> None:
        snip = spring_pop("#hero-card", start_s=0.5, duration_s=0.45, from_scale=0.6)
        _assert_hyperframes_compatible(snip)
        assert snip.html == ""
        assert "#hero-card" in snip.css
        assert "scale: 0.6" in snip.gsap
        assert 'tl.fromTo("#hero-card"' in snip.gsap
        with pytest.raises(ValueError):
            spring_pop("")

    def test_slide_reveal_directions_and_clip(self) -> None:
        for direction in ("up", "down", "left", "right"):
            snip = slide_reveal(".card", direction=direction, use_clip=True)
            _assert_hyperframes_compatible(snip)
            assert "clipPath" in snip.gsap
            assert "clip-path" in snip.css
        with pytest.raises(ValueError):
            slide_reveal(".card", direction="diagonal")

    def test_camera_push(self) -> None:
        snip = camera_push("#stage", start_scale=1.0, end_scale=1.15, pan_x_px=12, pan_y_px=-8)
        _assert_hyperframes_compatible(snip)
        assert "scale: 1.15" in snip.gsap
        assert "x: 12, y: -8" in snip.gsap
        with pytest.raises(ValueError):
            camera_push("  ")
