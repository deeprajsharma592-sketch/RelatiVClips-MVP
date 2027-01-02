"""Tests for adaptive, multilingual-safe unified typography in surfaces.py."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

try:
    import numpy as np
    from PIL import Image, ImageDraw, features
    HAS_IMAGING = True
except ImportError:
    HAS_IMAGING = False


REPO_ROOT = Path(__file__).resolve().parents[2]
BUNDLED_FONTS_DIR = REPO_ROOT / "backend" / "pipeline" / "unified_edit" / "fonts"
SHARED_FONTS_DIR = REPO_ROOT / "backend" / "assets" / "fonts"


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for typography tests")
class TestUnifiedTypographyCoverageAndShaping(unittest.TestCase):
    def test_devanagari_font_resolves_to_existing_licensed_ttf(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_FALLBACK_FONT,
            FontBank,
        )

        fonts = FontBank()
        resolved = fonts.resolve(DEVANAGARI_FALLBACK_FONT)
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.name, "NotoSansDevanagari-Bold.ttf")
        self.assertEqual(resolved.resolve().parent, SHARED_FONTS_DIR.resolve())

        license_path = SHARED_FONTS_DIR / "licenses" / "OFL-NotoSansDevanagari.txt"
        self.assertTrue(license_path.is_file(), "Missing OFL license for NotoSansDevanagari")
        self.assertIn("SIL OPEN FONT LICENSE", license_path.read_text(encoding="utf-8"))

    def test_coverage_report_detects_missing_devanagari_in_latin_fonts(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_FALLBACK_FONT,
            FontBank,
        )

        fonts = FontBank()
        hindi_sample = "नमस्ते दुनिया। क्षत्रिय प्रदर्शन ज्ञान ₹75"

        self.assertTrue(fonts.supports_text("Inter-Bold", "Business idea. ₹75 — 100%"))
        self.assertFalse(fonts.supports_text("Inter-Bold", hindi_sample))
        inter_cov = fonts.coverage_report("Inter-Bold", hindi_sample)
        self.assertFalse(inter_cov["covered"])
        self.assertFalse(inter_cov["has_devanagari"])
        self.assertTrue(inter_cov["missing_codepoints"])

        self.assertTrue(fonts.supports_text(DEVANAGARI_FALLBACK_FONT, hindi_sample))
        deva_cov = fonts.coverage_report(
            DEVANAGARI_FALLBACK_FONT,
            hindi_sample + " ॥ फ़ायदा क़रीब क\u200c्\u200dष",
        )
        self.assertTrue(deva_cov["covered"], f"Missing: {deva_cov['missing_codepoints']}")
        self.assertEqual(deva_cov["devanagari_block_covered"], 128)
        self.assertTrue(deva_cov["has_gsub"])
        self.assertTrue(deva_cov["has_gpos"])
        self.assertTrue(deva_cov["has_gdef"])

    def test_shaping_capabilities_truthfully_matches_pillow_features(self) -> None:
        from backend.pipeline.unified_edit.surfaces import shaping_capabilities

        caps = shaping_capabilities()
        expected_raqm = bool(features.check("raqm"))
        self.assertEqual(caps["raqm"], expected_raqm)
        self.assertEqual(caps["complex_shaping_available"], expected_raqm)
        self.assertEqual(caps["layout_engine"], "raqm" if expected_raqm else "basic")
        self.assertIsInstance(caps["freetype2"], bool)

    def test_manifest_unchanged_for_latin_and_includes_devanagari_when_used(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_FALLBACK_FONT,
            FontBank,
            draw_centered_text,
        )

        im = Image.new("RGB", (1080, 480), (16, 20, 32))
        latin_fonts = FontBank()
        draw_centered_text(im, latin_fonts, "Real business.", 240, 120, "Serif-Italic", "#F4EFDF")
        self.assertEqual(set(latin_fonts.manifest().keys()), {"Serif-Italic"})

        mixed_fonts = FontBank()
        draw_centered_text(im, mixed_fonts, "Real business है।", 240, 120, "Serif-Italic", "#F4EFDF")
        manifest = mixed_fonts.manifest()
        self.assertEqual(set(manifest.keys()), {"Serif-Italic", DEVANAGARI_FALLBACK_FONT})
        expected_sha = hashlib.sha256(
            (SHARED_FONTS_DIR / "NotoSansDevanagari-Bold.ttf").read_bytes()
        ).hexdigest()[:12]
        self.assertEqual(manifest[DEVANAGARI_FALLBACK_FONT]["filename"], "NotoSansDevanagari-Bold.ttf")
        self.assertEqual(manifest[DEVANAGARI_FALLBACK_FONT]["sha256_12"], expected_sha)


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for typography tests")
class TestUnifiedTypographyScriptsAndClusters(unittest.TestCase):
    def test_detect_script_profile_and_line_height(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_LINE_HEIGHT,
            LATIN_SANS_LINE_HEIGHT,
            LATIN_SERIF_LINE_HEIGHT,
            detect_script_profile,
            get_line_height_for_text,
        )

        self.assertEqual(detect_script_profile("Real business ₹75 — 100%"), "latin")
        self.assertEqual(detect_script_profile("आपका असली बिज़नेस ₹75।"), "devanagari")
        self.assertEqual(detect_script_profile("Aaj ka real business है।"), "mixed")
        self.assertEqual(detect_script_profile("Hello।"), "mixed")

        self.assertEqual(get_line_height_for_text("Hello", "Inter-Bold"), LATIN_SANS_LINE_HEIGHT)
        self.assertEqual(get_line_height_for_text("Hello", "Serif-Italic"), LATIN_SERIF_LINE_HEIGHT)
        self.assertEqual(get_line_height_for_text("नमस्ते", "Serif-Italic"), DEVANAGARI_LINE_HEIGHT)
        self.assertEqual(get_line_height_for_text("Growth है", "Inter-Bold"), DEVANAGARI_LINE_HEIGHT)

    def test_split_clusters_keeps_devanagari_matras_and_conjuncts_intact(self) -> None:
        from backend.pipeline.unified_edit.surfaces import split_clusters

        self.assertEqual(split_clusters("क्षत्रिय"), ["क्ष", "त्रि", "य"])
        self.assertEqual(split_clusters("प्रदर्शन"), ["प्र", "द", "र्श", "न"])
        self.assertEqual(split_clusters("कीमती"), ["की", "म", "ती"])
        self.assertEqual(split_clusters("सुरुचि"), ["सु", "रु", "चि"])
        self.assertEqual(split_clusters("ज्ञान"), ["ज्ञा", "न"])
        self.assertEqual(split_clusters("क\u200d्\u200dष"), ["क\u200d्\u200dष"])
        self.assertEqual(split_clusters("क़रीब"), ["क़", "री", "ब"])

    def test_split_script_runs_preserves_latin_styling_in_hinglish(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_FALLBACK_FONT,
            FontBank,
            split_script_runs,
        )

        fonts = FontBank()
        runs = split_script_runs("Real business है।", "Serif-Italic", fonts=fonts)
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0].font_name, "Serif-Italic")
        self.assertEqual(runs[0].script, "latin")
        self.assertEqual(runs[1].font_name, DEVANAGARI_FALLBACK_FONT)
        self.assertEqual(runs[1].script, "devanagari")
        self.assertEqual("".join(r.text for r in runs), "Real business है।")

        pure_hi = split_script_runs("₹75 का असली फ़ायदा।", "Inter-Bold", fonts=fonts)
        self.assertEqual(len(pure_hi), 1)
        self.assertEqual(pure_hi[0].font_name, DEVANAGARI_FALLBACK_FONT)
        self.assertEqual(pure_hi[0].script, "devanagari")


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for typography tests")
class TestUnifiedTypographyFitAndRender(unittest.TestCase):
    def test_short_latin_stays_single_line_for_parity(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank, fit_text_block

        fonts = FontBank()
        plan = fit_text_block(fonts, "Real business.", 140, "Serif-Italic", max_width=860)
        self.assertEqual(plan.lines, ("Real business.",))
        self.assertFalse(plan.wrapped)
        self.assertFalse(plan.overflow)
        self.assertFalse(plan.truncated)
        self.assertGreaterEqual(plan.font_size, int(140 * 0.82))

    def test_long_latin_wraps_instead_of_shrinking_to_tiny_single_line(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank, fit_text_block

        fonts = FontBank()
        long_title = "Distribution is the difference between a hobby and a real business"
        wrapped = fit_text_block(fonts, long_title, 128, "Inter-Bold", max_width=780)
        single = fit_text_block(fonts, long_title, 128, "Inter-Bold", max_width=780, max_lines=1)

        self.assertTrue(wrapped.wrapped)
        self.assertGreaterEqual(len(wrapped.lines), 2)
        self.assertLessEqual(len(wrapped.lines), 3)
        self.assertGreater(wrapped.font_size, single.font_size * 1.35)
        self.assertFalse(wrapped.overflow)
        self.assertFalse(wrapped.truncated)
        self.assertEqual(" ".join(wrapped.lines), long_title)
        for w in wrapped.line_widths:
            self.assertLessEqual(w, 780.5)

    def test_soft_hyphen_and_unbreakable_cluster_wrap_preserve_all_characters(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank, fit_text_block, split_clusters

        fonts = FontBank()
        hyphenated = "hyper-personalization-distribution-platform"
        hplan = fit_text_block(fonts, hyphenated, 120, "Inter-Bold", max_width=640)
        self.assertTrue(hplan.wrapped)
        self.assertEqual("".join(hplan.lines), hyphenated)
        self.assertFalse(hplan.overflow)

        unbreakable_hi = "क्षत्रियप्रदर्शनज्ञानसुरुचिकीमतीफ़ायदा"
        uplan = fit_text_block(fonts, unbreakable_hi, 110, "Serif-Italic", max_width=460, max_lines=3)
        self.assertTrue(uplan.wrapped)
        self.assertEqual("".join(uplan.lines), unbreakable_hi)
        # Re-splitting the original equals the concatenation of per-line clusters (zero broken conjuncts/matras).
        joined_clusters = []
        for line in uplan.lines:
            joined_clusters.extend(split_clusters(line))
        self.assertEqual(joined_clusters, split_clusters(unbreakable_hi))

        # Normal single words must stay intact on one line.
        normal_word = fit_text_block(fonts, "Distribution", 190, "Serif-Italic", max_width=760)
        self.assertEqual(normal_word.lines, ("Distribution",))
        self.assertFalse(normal_word.wrapped)

    def test_hindi_and_hinglish_fit_and_respect_card_max_height(self) -> None:
        from backend.pipeline.unified_edit.surfaces import (
            DEVANAGARI_FALLBACK_FONT,
            DEVANAGARI_LINE_HEIGHT,
            FontBank,
            fit_text_block,
        )

        fonts = FontBank()
        hindi = "अगर कोई आपका शानदार प्रोडक्ट देख ही नहीं पाता, तो वह सिर्फ़ एक शौक है।"
        plan_hi = fit_text_block(
            fonts,
            hindi,
            108,
            "Serif-Italic",
            max_width=760,
            max_height=340,
            max_lines=3,
        )
        self.assertEqual(plan_hi.script_profile, "devanagari")
        self.assertEqual(plan_hi.line_height, DEVANAGARI_LINE_HEIGHT)
        self.assertIn(DEVANAGARI_FALLBACK_FONT, plan_hi.fonts_used)
        self.assertTrue(plan_hi.wrapped)
        self.assertLessEqual(plan_hi.total_height, 340.5)
        self.assertFalse(plan_hi.overflow)
        self.assertEqual(" ".join(plan_hi.lines), hindi)

        hinglish = "आपका product अच्छा है, लेकिन बिना distribution के growth नहीं होगी।"
        plan_hg = fit_text_block(
            fonts,
            hinglish,
            96,
            "Inter-Bold",
            max_width=780,
            max_height=320,
            max_lines=3,
        )
        self.assertEqual(plan_hg.script_profile, "mixed")
        self.assertEqual(plan_hg.line_height, DEVANAGARI_LINE_HEIGHT)
        self.assertIn("Inter-Bold", plan_hg.fonts_used)
        self.assertIn(DEVANAGARI_FALLBACK_FONT, plan_hg.fonts_used)
        self.assertTrue(plan_hg.wrapped)
        self.assertLessEqual(plan_hg.total_height, 320.5)
        self.assertFalse(plan_hg.overflow)
        self.assertEqual(" ".join(plan_hg.lines), hinglish)

    def test_max_lines_one_reports_overflow_truthfully_without_dropping_text(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank, fit_text_block

        fonts = FontBank()
        huge = "SUPERLONGUNBREAKABLETOKENWITHMANYCHARACTERSTHATCANTFIT"
        plan = fit_text_block(
            fonts,
            huge,
            64,
            "Inter-Bold",
            max_width=120,
            max_lines=1,
            min_size=24,
        )
        self.assertEqual(plan.lines, (huge,))
        self.assertEqual(plan.font_size, 24)
        self.assertTrue(plan.overflow)
        self.assertFalse(plan.truncated)

    def test_draw_centered_text_renders_latin_hindi_and_hinglish_within_margins(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank, draw_centered_text

        fonts = FontBank()
        cases = [
            (
                "long_latin",
                "Distribution turns a great product idea into a sustainable business",
                128,
                "Serif-Italic",
                0,
                780,
                280,
            ),
            (
                "hindi_matras_conjuncts",
                "क्षत्रिय प्रदर्शन और सुरुचि कीमती बिज़नेस ज्ञान है।",
                108,
                "Serif-Italic",
                185,
                780,
                320,
            ),
            (
                "hinglish_caption",
                "Aaj ka real business सिर्फ़ product नहीं, distribution है।",
                88,
                "Inter-Bold",
                190,
                780,
                290,
            ),
            (
                "narrow_card",
                "₹75 का फ़ायदा हर customer को",
                76,
                "Serif-Italic",
                0,
                400,
                240,
            ),
        ]

        for label, text, size, font_name, shadow, max_w, max_h in cases:
            bg = (17, 58, 189)
            im = Image.new("RGB", (1080, 540), bg)
            box = draw_centered_text(
                im,
                fonts,
                text,
                y=270,
                size=size,
                font_name=font_name,
                color="#F4EFDF",
                x=540,
                max_width=max_w,
                max_height=max_h,
                shadow_alpha=shadow,
            )
            l, t, r, b = box
            self.assertLess(l, r, f"{label}: empty width bbox {box}")
            self.assertLess(t, b, f"{label}: empty height bbox {box}")
            self.assertGreaterEqual(l, 540 - max_w / 2 - 20, f"{label}: left overflow {box}")
            self.assertLessEqual(r, 540 + max_w / 2 + 20, f"{label}: right overflow {box}")
            self.assertGreaterEqual(t, 0, f"{label}: top clipped {box}")
            self.assertLessEqual(b, 540, f"{label}: bottom clipped {box}")

            arr = np.asarray(im, dtype=np.int16)
            diff = np.abs(arr - np.array(bg, dtype=np.int16)).max(axis=2)
            ink_pixels = int((diff > 40).sum())
            self.assertGreater(ink_pixels, 200, f"{label}: too few rendered pixels ({ink_pixels})")


if __name__ == "__main__":
    unittest.main()
