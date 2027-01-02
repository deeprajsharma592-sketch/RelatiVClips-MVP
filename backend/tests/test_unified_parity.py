"""Phase 1.5 tests for bundled static OFL fonts, FontBank manifest, and SSIM parity."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    from PIL import Image, ImageDraw
    HAS_IMAGING = True
except ImportError:
    HAS_IMAGING = False


REPO_ROOT = Path(__file__).resolve().parents[2]
BUNDLED_FONTS_DIR = REPO_ROOT / "backend" / "pipeline" / "unified_edit" / "fonts"


def _read_sfnt_tags(font_path: Path) -> set[str]:
    data = font_path.read_bytes()
    if len(data) < 12:
        return set()
    sfnt_version = data[:4]
    if sfnt_version not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        return set()
    num_tables = struct.unpack(">H", data[4:6])[0]
    tags: set[str] = set()
    for i in range(num_tables):
        offset = 12 + i * 16
        if offset + 4 <= len(data):
            tags.add(data[offset : offset + 4].decode("latin1", errors="replace"))
    return tags


class TestBundledFontsLayout(unittest.TestCase):
    def test_required_static_fonts_and_licenses_exist_in_bundled_dir(self) -> None:
        self.assertTrue(BUNDLED_FONTS_DIR.is_dir(), f"Missing {BUNDLED_FONTS_DIR}")
        required_files = [
            "Inter-Bold.ttf",
            "Inter-ExtraBold.ttf",
            "Anton-Regular.ttf",
            "OFL-Inter.txt",
            "OFL-Anton.txt",
        ]
        for fname in required_files:
            fpath = BUNDLED_FONTS_DIR / fname
            self.assertTrue(fpath.is_file(), f"Missing bundled font/license file: {fpath}")
            if fname.endswith((".ttf", ".otf")):
                self.assertGreater(fpath.stat().st_size, 40_000)
                tags = _read_sfnt_tags(fpath)
                self.assertTrue({"head", "cmap", "hmtx"}.issubset(tags), f"Invalid font tables in {fname}: {tags}")

        # Verify a static SIL OFL italic serif font + its OFL license file are bundled
        serif_candidates = [
            ("PlayfairDisplay-Italic.ttf", "OFL-PlayfairDisplay.txt"),
            ("LiberationSerif-Italic.ttf", "OFL-Liberation.txt"),
        ]
        found_pair = [
            (font_name, lic_name)
            for font_name, lic_name in serif_candidates
            if (BUNDLED_FONTS_DIR / font_name).is_file() and (BUNDLED_FONTS_DIR / lic_name).is_file()
        ]
        self.assertTrue(found_pair, "No static OFL italic serif font + license pair found in bundled fonts/")
        serif_path = BUNDLED_FONTS_DIR / found_pair[0][0]
        self.assertGreater(serif_path.stat().st_size, 40_000)
        serif_tags = _read_sfnt_tags(serif_path)
        self.assertTrue({"head", "cmap", "hmtx"}.issubset(serif_tags))
        self.assertNotIn("fvar", serif_tags, "Bundled italic serif font must be static, not variable")


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for FontBank and parity tests")
class TestFontBankParity(unittest.TestCase):
    def test_font_bank_resolves_all_families_from_bundled_dir(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank

        fonts = FontBank()
        expected_families = ("Inter-Bold", "Inter-ExtraBold", "Anton-Regular", "Serif-Italic")
        for family in expected_families:
            resolved = fonts.resolve(family)
            self.assertIsNotNone(resolved, f"FontBank failed to resolve {family}")
            assert resolved is not None
            resolved_str = str(resolved.resolve())
            self.assertEqual(
                resolved.resolve().parent,
                BUNDLED_FONTS_DIR.resolve(),
                f"{family} resolved outside bundled fonts dir: {resolved_str}",
            )
            self.assertNotIn("/usr/share/fonts", resolved_str)
            self.assertNotIn("/System/Library/Fonts", resolved_str)
            self.assertNotIn("remotion-renderer", resolved_str)

            # Confirm Pillow loads the resolved static TTF cleanly
            font_obj = fonts.get(family, 48)
            bbox = font_obj.getbbox("Business idea.")
            self.assertIsNotNone(bbox)

        # Even if remotion-renderer/public/fonts is supplied via extra_dirs, bundled wins.
        remotion_fonts = REPO_ROOT / "remotion-renderer" / "public" / "fonts"
        fonts_with_extra = FontBank(extra_dirs=[remotion_fonts])
        for family in expected_families:
            resolved_extra = fonts_with_extra.resolve(family)
            self.assertIsNotNone(resolved_extra)
            assert resolved_extra is not None
            self.assertEqual(resolved_extra.resolve().parent, BUNDLED_FONTS_DIR.resolve())

    def test_font_bank_manifest_returns_filenames_and_sha256_prefixes(self) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank

        fonts = FontBank()
        for family in ("Inter-Bold", "Inter-ExtraBold", "Anton-Regular", "Serif-Italic"):
            fonts.get(family, 52)

        manifest = fonts.manifest()
        self.assertEqual(
            set(manifest.keys()),
            {"Inter-Bold", "Inter-ExtraBold", "Anton-Regular", "Serif-Italic"},
        )
        for family, entry in manifest.items():
            filename = entry.get("filename", "")
            digest = entry.get("sha256_12", "")
            self.assertTrue(filename, f"Empty filename for {family}")
            self.assertRegex(digest, r"^[0-9a-f]{12}$", f"Invalid sha256_12 for {family}: {digest!r}")
            expected_digest = hashlib.sha256((BUNDLED_FONTS_DIR / filename).read_bytes()).hexdigest()[:12]
            self.assertEqual(digest, expected_digest)

    def test_compositor_render_populates_font_manifest_and_result_field(self) -> None:
        from backend.pipeline.unified_edit import timeline_from_dict
        from backend.pipeline.unified_edit.compositor import RenderResult, VideoProbe
        from backend.pipeline.unified_edit.primitives import render_scene_frame
        from backend.pipeline.unified_edit.surfaces import AssetCache, FontBank

        tl = timeline_from_dict(
            {
                "version": "1.0",
                "title": "Manifest Smoke",
                "width": 360,
                "height": 640,
                "fps": 10,
                "duration": 2.0,
                "art_direction": {"preset": "high_energy_premium"},
                "captions": [{"start": 0.0, "end": 2.0, "lead": "Real", "hero": "distribution."}],
                "scenes": [
                    {
                        "id": "s1",
                        "primitive": "kinetic_typo",
                        "start": 0.5,
                        "end": 1.5,
                        "params": {
                            "surface": "paper",
                            "kicker": "SYSTEM",
                            "lines": [{"text": "growth", "serif": True, "display": True, "size": 120}],
                        },
                    }
                ],
            }
        )
        fonts = FontBank()
        assets = AssetCache(tl.assets, tl.art_direction)
        raw = Image.new("RGB", (640, 360), (20, 30, 45))
        render_scene_frame(raw, tl, 0.1, None, fonts, assets)
        render_scene_frame(raw, tl, 1.0, tl.scenes[0], fonts, assets)
        manifest = fonts.manifest()
        self.assertIn("Inter-ExtraBold", manifest)
        self.assertIn("Serif-Italic", manifest)
        self.assertIn("Anton-Regular", manifest)

        dummy_probe = VideoProbe(width=360, height=640, duration=2.0, fps=10.0, has_audio=True, audio_duration=2.0)
        res = RenderResult(
            output_path=Path("out.mp4"),
            contact_sheet_path=None,
            frames_written=20,
            elapsed_sec=0.5,
            probe=dummy_probe,
            av_sync_delta_ms=0.0,
            ok=True,
            issues=(),
            font_manifest=manifest,
        )
        self.assertEqual(res.font_manifest, manifest)

        # Verify compositor CLI JSON output includes font_manifest
        from backend.pipeline.unified_edit import compositor as comp_mod

        with tempfile.TemporaryDirectory() as tmp:
            tl_file = Path(tmp) / "tl.json"
            tl_file.write_text(
                json.dumps(
                    {
                        "version": "1.0",
                        "title": "CLI Manifest Smoke",
                        "width": 360,
                        "height": 640,
                        "fps": 10,
                        "duration": 2.0,
                        "scenes": [],
                    }
                ),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with mock.patch.object(comp_mod, "render_unified_timeline", return_value=res):
                with contextlib.redirect_stdout(buf):
                    rc = comp_mod.main(["--timeline", str(tl_file), "--video", "in.mp4", "--out", "out.mp4"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["font_manifest"], manifest)


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for SSIM parity tests")
class TestImageParitySSIM(unittest.TestCase):
    def _write_test_card(self, path: Path, text: str, bg: tuple[int, int, int], rect_box: tuple[int, int, int, int]) -> None:
        from backend.pipeline.unified_edit.surfaces import FontBank

        fonts = FontBank()
        im = Image.new("RGB", (320, 240), bg)
        draw = ImageDraw.Draw(im)
        draw.rectangle(rect_box, fill=(255, 218, 104))
        draw.text((28, 30), text, font=fonts.get("Serif-Italic", 42), fill=(244, 239, 223))
        im.save(path, format="PNG")

    def test_compare_images_ssim_identical_vs_altered(self) -> None:
        from backend.pipeline.unified_edit.parity import compare_images_ssim, main as parity_main, verify_parity

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            a_path = work / "baseline.png"
            b_same = work / "candidate_same.png"
            c_diff = work / "candidate_diff.png"
            d_mismatch = work / "mismatch_size.png"

            self._write_test_card(a_path, "Business.", (17, 58, 189), (30, 110, 290, 190))
            self._write_test_card(b_same, "Business.", (17, 58, 189), (30, 110, 290, 190))
            self._write_test_card(c_diff, "Totally Different!", (200, 45, 45), (10, 150, 160, 230))
            Image.new("RGB", (100, 100), (0, 0, 0)).save(d_mismatch)

            identical_ssim = compare_images_ssim(a_path, b_same)
            self.assertAlmostEqual(identical_ssim, 1.0, places=5)

            altered_ssim = compare_images_ssim(a_path, c_diff)
            self.assertLess(altered_ssim, 0.95)

            with self.assertRaises(ValueError):
                compare_images_ssim(a_path, d_mismatch)

            ok_report = verify_parity(a_path, b_same, min_ssim=0.995)
            self.assertTrue(ok_report["ok"])
            self.assertGreaterEqual(ok_report["ssim"], 0.995)

            fail_report = verify_parity(a_path, c_diff, min_ssim=0.995)
            self.assertFalse(fail_report["ok"])
            self.assertLess(fail_report["ssim"], 0.95)

            mismatch_report = verify_parity(a_path, d_mismatch, min_ssim=0.995)
            self.assertFalse(mismatch_report["ok"])
            self.assertIn("error", mismatch_report)

            # Verify CLI entrypoint exit codes and JSON output
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_ok = parity_main(["--baseline", str(a_path), "--candidate", str(b_same), "--min-ssim", "0.995"])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = parity_main(["--baseline", str(a_path), "--candidate", str(c_diff), "--min-ssim", "0.995"])
            self.assertEqual(rc_fail, 1)
            self.assertFalse(json.loads(buf_fail.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
