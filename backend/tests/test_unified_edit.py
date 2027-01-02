"""Unit and render-smoke tests for RelatiV's Phase 1 Unified Editing Engine."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from backend.pipeline.unified_edit import (
    ART_DIRECTION_PRESETS,
    timeline_from_dict,
    timeline_to_dict,
    validate_timeline,
)

try:
    import numpy as np
    from PIL import Image, ImageDraw
    HAS_IMAGING = True
except ImportError:
    HAS_IMAGING = False


def _sample_timeline_dict(duration: float = 6.0, preset: str = "minimal_editorial") -> dict:
    return {
        "version": "1.0",
        "title": "Test Unified Edit",
        "width": 360,
        "height": 640,
        "fps": 10,
        "duration": duration,
        "art_direction": {"preset": preset},
        "assets": {
            "etch_shop": {
                "path": "etch.png",
                "kind": "etching",
                "cutout_mode": "edge_flood_etching",
                "crop_box": [0.0, 0.0, 1.0, 0.5],
                "provider": "openrouter",
                "license": "generated",
            },
            "photo_hands": {
                "path": "photo.jpg",
                "kind": "photo",
                "cutout_mode": "none",
                "provider": "pexels",
                "license": "Pexels License",
            },
        },
        "captions": [
            {
                "start": 0.0,
                "end": 1.0,
                "lead": "You have a great",
                "hero": "business idea.",
                "underline_start": 0.3,
                "underline_end": 0.9,
            },
            {
                "start": 5.0,
                "end": 6.0,
                "lead": "is just a",
                "hero": "hobby.",
                "underline_start": 5.2,
                "underline_end": 5.9,
            },
        ],
        "camera_tracks": [
            {"start": 0.0, "end": 6.0, "crop_x": 0.5, "motion": "push_in", "zoom_amount": 0.06}
        ],
        "scenes": [
            {
                "id": "s1_cutout",
                "primitive": "editorial_cutout",
                "start": 1.0,
                "end": 2.0,
                "params": {
                    "surface": "primary",
                    "asset_id": "etch_shop",
                    "kicker": "But if nobody",
                    "hero": "ever sees it,",
                    "underline_delay": 0.2,
                    "exit_motion": "iris_dissolve",
                    "exit_at_rel": 0.6,
                },
            },
            {
                "id": "s2_typo",
                "primitive": "kinetic_typo",
                "start": 2.0,
                "end": 3.0,
                "params": {
                    "surface": "paper",
                    "kicker": "More than",
                    "lines": [
                        {
                            "text": "selling",
                            "serif": True,
                            "size": 140,
                            "y_norm": 0.44,
                            "at_rel": 0.0,
                            "stroke_kind": "underline",
                            "stroke_at_rel": 0.1,
                        },
                        {
                            "inline_prefix": "or",
                            "text": "ads.",
                            "serif": True,
                            "size": 120,
                            "y_norm": 0.56,
                            "x_norm": 0.56,
                            "at_rel": 0.3,
                            "stroke_kind": "strike",
                            "stroke_at_rel": 0.5,
                        },
                    ],
                },
            },
            {
                "id": "s3_diagram",
                "primitive": "concept_diagram",
                "start": 3.0,
                "end": 4.0,
                "params": {
                    "surface": "primary",
                    "diagram_kind": "arc_flow",
                    "kicker": "It's the entire",
                    "hero": "system",
                    "nodes": ["Idea", "Product", "Customer"],
                    "cutout_asset_id": "etch_shop",
                },
            },
            {
                "id": "s4_broll",
                "primitive": "full_bleed_broll",
                "start": 4.0,
                "end": 4.6,
                "params": {
                    "asset_id": "photo_hands",
                    "grade": "moody",
                    "motion": "ken_burns_in",
                    "text_zone": "top",
                    "kicker": "to a customer's",
                    "hero": "hands.",
                },
            },
            {
                "id": "s5_split",
                "primitive": "split_overlay",
                "start": 4.6,
                "end": 5.3,
                "params": {
                    "layout": "top_visual_bottom_speaker",
                    "surface": "dark",
                    "diagram_nodes": ["Idea", "Product", "Customer"],
                    "kicker": "SYSTEM",
                    "hero": "Distribution",
                },
            },
        ],
    }


class TestUnifiedTimelineSchema(unittest.TestCase):
    def test_valid_timeline_roundtrip_and_presets(self) -> None:
        for preset in ART_DIRECTION_PRESETS:
            tl = timeline_from_dict(_sample_timeline_dict(preset=preset))
            self.assertEqual(tl.art_direction.preset, preset)
            self.assertEqual(validate_timeline(tl), [])
            as_dict = timeline_to_dict(tl)
            self.assertEqual(as_dict["version"], "1.0")

    def test_rejects_overlapping_scenes(self) -> None:
        data = _sample_timeline_dict()
        data["scenes"][1]["start"] = 1.5  # overlaps s1_cutout ending at 2.0
        with self.assertRaises(ValueError) as ctx:
            timeline_from_dict(data)
        self.assertIn("overlaps", str(ctx.exception))

    def test_rejects_missing_asset_reference(self) -> None:
        data = _sample_timeline_dict()
        data["scenes"][3]["params"]["asset_id"] = "does_not_exist"
        with self.assertRaises(ValueError) as ctx:
            timeline_from_dict(data)
        self.assertIn("valid asset_id", str(ctx.exception))

    def test_rejects_invalid_palette_hex(self) -> None:
        data = _sample_timeline_dict()
        data["art_direction"] = {"preset": "custom", "palette": {"primary": "blue"}}
        with self.assertRaises(ValueError) as ctx:
            timeline_from_dict(data)
        self.assertIn("Invalid palette hex", str(ctx.exception))

    def test_custom_reference_art_direction_overrides(self) -> None:
        data = _sample_timeline_dict()
        data["art_direction"] = {
            "preset": "custom",
            "palette": {"primary": "#1E3A2F", "paper": "#FAF5E8", "accent": "#E07A5F"},
            "pacing": {"transition_sec": 0.15},
        }
        tl = timeline_from_dict(data)
        self.assertEqual(tl.art_direction.palette.primary, "#1E3A2F")
        self.assertEqual(tl.art_direction.palette.accent, "#E07A5F")
        self.assertAlmostEqual(tl.art_direction.pacing.transition_sec, 0.15)


@unittest.skipUnless(HAS_IMAGING, "Pillow and NumPy required for compositor tests")
class TestUnifiedCompositor(unittest.TestCase):
    def _make_assets(self, workdir: Path) -> None:
        # Synthetic white-ground line etching (2 stacked drawings)
        etch = Image.new("RGB", (400, 600), (255, 255, 255))
        d = ImageDraw.Draw(etch)
        d.rectangle((70, 50, 330, 240), outline=(20, 20, 20), width=10)
        d.line((70, 120, 330, 120), fill=(25, 25, 25), width=8)
        d.ellipse((110, 350, 290, 530), outline=(20, 20, 20), width=10)
        etch.save(workdir / "etch.png")

        # Synthetic photo with warm gradient
        arr = np.zeros((480, 640, 3), dtype=np.uint8)
        arr[:, :, 0] = np.linspace(30, 180, 640, dtype=np.uint8)
        arr[:, :, 1] = np.linspace(50, 120, 480, dtype=np.uint8)[:, None]
        arr[:, :, 2] = 90
        Image.fromarray(arr, mode="RGB").save(workdir / "photo.jpg")

    def test_all_six_primitives_and_diagram_variants_render_frames(self) -> None:
        from backend.pipeline.unified_edit.primitives import render_scene_frame
        from backend.pipeline.unified_edit.surfaces import AssetCache, FontBank

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self._make_assets(work)
            tl = timeline_from_dict(_sample_timeline_dict())
            fonts = FontBank()
            assets = AssetCache(tl.assets, tl.art_direction, base_dir=work)
            raw = Image.new("RGB", (640, 360), (45, 55, 70))

            # Render implicit speaker_camera + all 5 explicit scenes
            for t, sc in [(0.5, None)] + [((s.start + s.end) / 2.0, s) for s in tl.scenes]:
                frame = render_scene_frame(raw, tl, t, sc, fonts, assets)
                self.assertEqual(frame.size, (tl.width, tl.height))

            # Verify etching cutout actually created transparent outer corners
            cut = assets.get_cutout("etch_shop")
            self.assertEqual(cut.mode, "RGBA")
            self.assertEqual(cut.getpixel((0, 0))[3], 0)

            # Verify comparison, step_cards, counter diagram kinds & card_over_speaker layout
            for kind in ("comparison", "step_cards", "counter"):
                extra = _sample_timeline_dict(duration=2.0)
                extra["scenes"] = [
                    {
                        "id": f"diag_{kind}",
                        "primitive": "concept_diagram",
                        "start": 0.0,
                        "end": 2.0,
                        "params": {"surface": "dark", "diagram_kind": kind, "kicker": "TEST", "hero": kind},
                    }
                ]
                etl = timeline_from_dict(extra)
                f = render_scene_frame(raw, etl, 1.2, etl.scenes[0], fonts, assets)
                self.assertEqual(f.size, (etl.width, etl.height))

            card_tl_data = _sample_timeline_dict(duration=2.0)
            card_tl_data["scenes"] = [
                {
                    "id": "card_split",
                    "primitive": "split_overlay",
                    "start": 0.0,
                    "end": 2.0,
                    "params": {
                        "layout": "card_over_speaker",
                        "surface": "primary",
                        "kicker": "KEY IDEA",
                        "hero": "Distribution",
                    },
                }
            ]
            ctl = timeline_from_dict(card_tl_data)
            f = render_scene_frame(raw, ctl, 0.8, ctl.scenes[0], fonts, assets)
            self.assertEqual(f.size, (ctl.width, ctl.height))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg required")
    def test_end_to_end_ffmpeg_render_and_verify(self) -> None:
        from backend.pipeline.unified_edit.compositor import render_unified_timeline

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self._make_assets(work)
            src = work / "src.mp4"
            subprocess.check_call(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=size=640x360:rate=10:duration=6",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=6",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    str(src),
                ]
            )
            tl = timeline_from_dict(_sample_timeline_dict(duration=6.0))
            out = work / "out.mp4"
            sheet = work / "sheet.jpg"
            res = render_unified_timeline(
                tl,
                source_video=src,
                output_path=out,
                asset_base_dir=work,
                contact_sheet_path=sheet,
                threads=2,
            )
            self.assertTrue(res.ok, f"Render failed verification: {res.issues}")
            self.assertEqual(res.frames_written, 60)
            self.assertTrue(out.is_file() and out.stat().st_size > 1000)
            self.assertTrue(sheet.is_file() and sheet.stat().st_size > 1000)
            self.assertTrue(res.probe.has_audio)
            self.assertLess(res.av_sync_delta_ms, 65.0)


if __name__ == "__main__":
    unittest.main()
