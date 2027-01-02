"""Unit and FFmpeg smoke tests for unified_edit audio polish & SFX mixing."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from backend.pipeline.unified_edit.audio_polish import (
    AudioMixPlan,
    SfxCue,
    apply_audio_polish,
    build_ffmpeg_audio_filtergraph,
    derive_audio_plan,
    main as cli_main,
    probe_media,
)
from backend.pipeline.unified_edit.schema import (
    AssetRef,
    CaptionBeat,
    Scene,
    UnifiedTimeline,
    load_timeline_file,
)


def _has_ffmpeg() -> bool:
    ffmpeg = os.getenv("FFMPEG_PATH", "").strip() or shutil.which("ffmpeg")
    ffprobe = os.getenv("FFPROBE_PATH", "").strip() or shutil.which("ffprobe")
    return bool(ffmpeg and ffprobe)


def _make_timeline(
    *,
    duration: float = 12.0,
    scenes: list[Scene] | None = None,
    captions: list[CaptionBeat] | None = None,
) -> UnifiedTimeline:
    return UnifiedTimeline(
        duration=duration,
        assets={
            "etch": AssetRef(asset_id="etch", path="etch.png", kind="etching"),
            "photo": AssetRef(asset_id="photo", path="photo.jpg", kind="photo"),
        },
        captions=captions or [],
        scenes=scenes or [],
    )


class TestDeriveAudioPlan(unittest.TestCase):
    def test_whoosh_and_hit_selection_and_lead_clamping(self) -> None:
        tl = _make_timeline(
            duration=14.0,
            scenes=[
                Scene(id="s0_cutout_zero", primitive="editorial_cutout", start=0.0, end=1.2, params={"asset_id": "etch"}),
                Scene(id="s1_speaker_plain", primitive="speaker_camera", start=1.2, end=2.0, params={"motion": "push_in"}),
                Scene(id="s2_punch", primitive="speaker_camera", start=2.0, end=3.2, params={"motion": "punch_in"}),
                Scene(id="s3_typo", primitive="kinetic_typo", start=3.5, end=4.8, params={"hero": "FOCUS"}),
                Scene(id="s4_arc", primitive="concept_diagram", start=5.5, end=7.0, params={"diagram_kind": "arc_flow"}),
                Scene(id="s5_broll", primitive="full_bleed_broll", start=7.5, end=9.0, params={"asset_id": "photo"}),
                Scene(id="s6_compare", primitive="concept_diagram", start=9.5, end=11.5, params={"diagram_kind": "comparison"}),
                Scene(id="s7_split", primitive="split_overlay", start=11.5, end=12.8, params={"layout": "card_over_speaker"}),
            ],
        )
        plan = derive_audio_plan(tl, enable_bed=True)
        self.assertTrue(plan.enable_bed)
        self.assertEqual(plan.bed_gain_db, -28.0)

        by_reason = {c.reason: c for c in plan.cues}
        self.assertEqual(by_reason["s0_cutout_zero:editorial_cutout"].kind, "whoosh")
        self.assertEqual(by_reason["s0_cutout_zero:editorial_cutout"].at_sec, 0.0)
        self.assertEqual(by_reason["s0_cutout_zero:editorial_cutout"].gain_db, -17.0)

        self.assertEqual(by_reason["s2_punch:punch_in"].kind, "hit")
        self.assertEqual(by_reason["s2_punch:punch_in"].at_sec, 2.0)
        self.assertEqual(by_reason["s2_punch:punch_in"].gain_db, -15.5)

        self.assertEqual(by_reason["s3_typo:kinetic_typo"].kind, "hit")
        self.assertEqual(by_reason["s3_typo:kinetic_typo"].at_sec, 3.5)

        self.assertEqual(by_reason["s4_arc:concept_diagram:arc_flow"].kind, "whoosh")
        self.assertAlmostEqual(by_reason["s4_arc:concept_diagram:arc_flow"].at_sec, 5.44)

        self.assertEqual(by_reason["s5_broll:full_bleed_broll"].kind, "whoosh")
        self.assertAlmostEqual(by_reason["s5_broll:full_bleed_broll"].at_sec, 7.44)

        self.assertEqual(by_reason["s6_compare:comparison_reveal"].kind, "hit")
        self.assertEqual(by_reason["s6_compare:comparison_reveal"].at_sec, 9.5)

        # Plain push_in speaker and split_overlay should not trigger SFX cues
        self.assertFalse(any("s1_speaker_plain" in c.reason or "s7_split" in c.reason for c in plan.cues))

    def test_minimum_cue_spacing_prevents_spam(self) -> None:
        tl = _make_timeline(
            duration=8.0,
            scenes=[
                Scene(id="b1", primitive="full_bleed_broll", start=1.0, end=1.5, params={"asset_id": "photo"}),
                Scene(id="b2", primitive="full_bleed_broll", start=1.5, end=2.0, params={"asset_id": "photo"}),
                Scene(id="k3", primitive="kinetic_typo", start=2.1, end=3.0, params={"hero": "NOW"}),
            ],
        )
        plan = derive_audio_plan(tl)
        self.assertEqual(len(plan.cues), 2)
        self.assertAlmostEqual(plan.cues[0].at_sec, 0.94)
        self.assertAlmostEqual(plan.cues[1].at_sec, 2.1)
        for prev, nxt in zip(plan.cues, plan.cues[1:]):
            self.assertGreaterEqual(nxt.at_sec - prev.at_sec, 0.9 - 1e-6)

    def test_suppresses_signoff_and_final_second(self) -> None:
        tl = _make_timeline(
            duration=10.0,
            captions=[
                CaptionBeat(start=7.4, end=8.6, lead="Thanks for watching.", hero=""),
            ],
            scenes=[
                Scene(id="early_hit", primitive="kinetic_typo", start=2.0, end=3.0, params={"hero": "START"}),
                Scene(id="signoff_punch", primitive="speaker_camera", start=7.5, end=8.5, params={"motion": "punch_in"}),
                Scene(id="tail_broll", primitive="full_bleed_broll", start=9.05, end=9.9, params={"asset_id": "photo"}),
                Scene(id="tail_hit", primitive="kinetic_typo", start=9.1, end=10.0, params={"hero": "BYE"}),
            ],
        )
        plan = derive_audio_plan(tl)
        self.assertEqual(len(plan.cues), 1)
        self.assertEqual(plan.cues[0].reason, "early_hit:kinetic_typo")

    def test_enforces_max_cues_cap(self) -> None:
        scenes = [
            Scene(
                id=f"sc_{i}",
                primitive="kinetic_typo" if i % 2 == 0 else "editorial_cutout",
                start=1.0 + i * 1.5,
                end=2.0 + i * 1.5,
                params={"hero": f"H{i}"} if i % 2 == 0 else {"asset_id": "etch"},
            )
            for i in range(12)
        ]
        tl = _make_timeline(duration=22.0, scenes=scenes)
        plan = derive_audio_plan(tl, max_cues=4)
        self.assertEqual(len(plan.cues), 4)
        for prev, nxt in zip(plan.cues, plan.cues[1:]):
            self.assertGreaterEqual(nxt.at_sec - prev.at_sec, 0.9 - 1e-6)
        self.assertEqual(derive_audio_plan(tl, max_cues=0).cues, ())

    def test_example_timelines_produce_restrained_plans(self) -> None:
        examples_dir = Path(__file__).resolve().parents[1] / "pipeline" / "unified_edit" / "examples"
        for fname in ("editorial_distribution.json", "premium_dark_distribution.json"):
            tl = load_timeline_file(examples_dir / fname)
            plan = derive_audio_plan(tl)
            self.assertGreaterEqual(len(plan.cues), 4)
            self.assertLessEqual(len(plan.cues), 10)
            for prev, nxt in zip(plan.cues, plan.cues[1:]):
                self.assertGreaterEqual(nxt.at_sec - prev.at_sec, 0.9 - 1e-6)
            for cue in plan.cues:
                self.assertLess(cue.at_sec, tl.duration - 1.0)


class TestBuildFfmpegAudioFiltergraph(unittest.TestCase):
    def test_filtergraph_preserves_dialogue_and_delays_cues(self) -> None:
        plan = AudioMixPlan(
            dialogue_cleanup=True,
            highpass_hz=80,
            normalize_dialogue=True,
            cues=(
                SfxCue(at_sec=1.94, kind="whoosh", gain_db=-17.0),
                SfxCue(at_sec=3.5, kind="hit", gain_db=-15.5),
            ),
            enable_bed=True,
            bed_gain_db=-28.0,
        )
        fg = build_ffmpeg_audio_filtergraph(
            plan,
            {"whoosh": Path("edit-whoosh.m4a"), "hit": Path("edit-hit.m4a"), "bed": Path("edit-bed.m4a")},
            target_duration=5.0,
        )
        self.assertIn("highpass=f=80,afftdn=nf=-25", fg)
        self.assertIn("dynaudnorm=f=150:g=15:p=0.90", fg)
        self.assertIn("adelay=1940|1940,volume=-17.0dB[sfx0]", fg)
        self.assertIn("adelay=3500|3500,volume=-15.5dB[sfx1]", fg)
        self.assertIn("volume=-28.0dB,afade=t=in:d=0.4,afade=t=out:st=4.200:d=0.8[bed]", fg)
        self.assertIn("amix=inputs=4:duration=first:dropout_transition=0:normalize=0", fg)
        self.assertIn("alimiter=limit=0.95", fg)
        self.assertIn("[aout]", fg)

    def test_filtergraph_respects_disabled_cleanup_norm_and_missing_sfx(self) -> None:
        plan = AudioMixPlan(
            dialogue_cleanup=False,
            normalize_dialogue=False,
            cues=(
                SfxCue(at_sec=1.0, kind="whoosh", gain_db=-17.0),
                SfxCue(at_sec=2.5, kind="hit", gain_db=-15.5),
            ),
            enable_bed=False,
        )
        fg = build_ffmpeg_audio_filtergraph(plan, {"hit": "edit-hit.m4a"}, target_duration=4.0)
        self.assertNotIn("highpass", fg)
        self.assertNotIn("afftdn", fg)
        self.assertNotIn("dynaudnorm", fg)
        self.assertNotIn("1000|1000", fg)
        self.assertIn("[1:a]", fg)
        self.assertIn("adelay=2500|2500,volume=-15.5dB[sfx0]", fg)
        self.assertIn("amix=inputs=2:duration=first:dropout_transition=0:normalize=0", fg)
        self.assertIn("alimiter=limit=0.95", fg)

    def test_dialogue_only_filtergraph_omits_amix(self) -> None:
        plan = AudioMixPlan(cues=(), enable_bed=False)
        fg = build_ffmpeg_audio_filtergraph(plan, {}, target_duration=3.5)
        self.assertNotIn("amix", fg)
        self.assertIn("highpass=f=80,afftdn=nf=-25", fg)
        self.assertIn("alimiter=limit=0.95", fg)


@unittest.skipUnless(_has_ffmpeg(), "ffmpeg and ffprobe required")
class TestApplyAudioPolishFFmpeg(unittest.TestCase):
    def _synth_video(self, path: Path, duration: float = 5.0) -> None:
        ffmpeg = os.getenv("FFMPEG_PATH", "").strip() or shutil.which("ffmpeg") or "ffmpeg"
        subprocess.check_call(
            [
                ffmpeg,
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=size=320x240:rate=30:duration={duration}",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=440:sample_rate=48000:duration={duration}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                str(path),
            ]
        )

    def _smoke_timeline(self, duration: float = 5.0) -> UnifiedTimeline:
        return _make_timeline(
            duration=duration,
            scenes=[
                Scene(id="s1_cutout", primitive="editorial_cutout", start=1.2, end=2.4, params={"asset_id": "etch"}),
                Scene(id="s2_typo", primitive="kinetic_typo", start=2.8, end=3.8, params={"hero": "SYSTEM"}),
            ],
        )

    def test_apply_audio_polish_with_real_sfx_and_bed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            src = work / "src.mp4"
            out = work / "polished.mp4"
            self._synth_video(src, duration=5.0)
            tl = self._smoke_timeline(duration=5.0)

            res = apply_audio_polish(src, out, tl, enable_bed=True)
            self.assertTrue(res.ok, f"Audio polish failed verification: {res.issues}")
            self.assertTrue(out.is_file() and out.stat().st_size > 1000)
            self.assertEqual([c.kind for c in res.applied_cues], ["whoosh", "hit"])
            self.assertEqual(res.skipped_cues, ())
            self.assertTrue(res.bed_applied)
            self.assertTrue(res.has_audio)
            self.assertLess(res.av_sync_delta_ms, 65.0)

            pr = probe_media(out)
            self.assertTrue(pr.has_video and pr.has_audio)
            self.assertAlmostEqual(pr.video_duration, 5.0, delta=0.12)
            self.assertIsNotNone(pr.audio_duration)
            self.assertLess(abs(pr.video_duration - pr.audio_duration) * 1000.0, 65.0)

    def test_graceful_degradation_when_sfx_files_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            src = work / "src.mp4"
            out = work / "polished_no_sfx.mp4"
            empty_sfx = work / "empty_sfx"
            empty_sfx.mkdir()
            self._synth_video(src, duration=5.0)
            tl = self._smoke_timeline(duration=5.0)

            res = apply_audio_polish(src, out, tl, sfx_dir=empty_sfx, enable_bed=True)
            self.assertTrue(res.ok, f"Graceful degradation failed: {res.issues}")
            self.assertEqual(res.applied_cues, ())
            self.assertEqual(len(res.skipped_cues), 2)
            self.assertFalse(res.bed_applied)
            self.assertTrue(res.has_audio)
            self.assertLess(res.av_sync_delta_ms, 65.0)

    def test_cli_entrypoint_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            src = work / "src.mp4"
            out = work / "cli_out.mp4"
            plan_json = work / "plan.json"
            self._synth_video(src, duration=5.0)
            plan_json.write_text(
                json.dumps(
                    {
                        "version": "1.0",
                        "title": "CLI Smoke",
                        "width": 320,
                        "height": 240,
                        "fps": 30,
                        "duration": 5.0,
                        "scenes": [
                            {"id": "s1", "primitive": "kinetic_typo", "start": 1.5, "end": 3.0, "params": {"hero": "CLIP"}}
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rc = cli_main(["--video", str(src), "--timeline", str(plan_json), "--out", str(out), "--bed"])
            self.assertEqual(rc, 0)
            pr = probe_media(out)
            self.assertTrue(pr.has_video and pr.has_audio)
            self.assertLess(abs(pr.video_duration - (pr.audio_duration or 0.0)) * 1000.0, 65.0)


if __name__ == "__main__":
    unittest.main()
