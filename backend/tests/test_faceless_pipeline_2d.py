"""Pure-2D Faceless pipeline unit tests (unittest-compatible, no network or GPU)."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.pipeline.faceless import images, story
from backend.pipeline.faceless.scripts import check as faceless_check
from backend.services import entitlements, faceless_voice

try:
    import aiosqlite  # noqa: F401
    import fastapi
    import httpx
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    _HAS_DB_API_DEPS = True
except ImportError:
    _HAS_DB_API_DEPS = False

_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)

_CLEAN_SCRIPT = (
    "At 2:14 AM, one quiet rule governs the downtown archive vault: never sign the second slip without checking the red stamp. "
    "Your shift ends in twelve minutes when a courier slides a warm unmarked envelope under the reinforced glass. "
    "The ink smells fresh, the wax seal is unbroken, and the security timer drops from forty seconds to thirty-nine. "
    "You turn the envelope over and spot a pinprick beside the barcode—the exact signal meant to warn of an inside swap. "
    "The hallway fluorescent strip clicks off for three full seconds, leaving only the crimson exit sign buzzing overhead. "
    "Now two brass keys sit under your palm: lock the tray and call the supervisor, or slip the spare copy into your coat pocket."
)


def _make_wav_bytes(*, sample_rate: int = 24000, duration_s: float = 2.5, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    frame_count = int(sample_rate * duration_s)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frame_count * channels)
    return buf.getvalue()


def _stub_story_json(*, script: str, ending_type: str = "cliffhanger_ab", title: str = "Vault Swap") -> str:
    payload = {
        "title": title,
        "winning_angle": "2nd-person cold open with hard time constraint",
        "hook_type": "world_rule",
        "script": script,
        "choice_card": (
            {
                "prompt": "What do you do with the second key?",
                "option_a": "Lock the tray & report",
                "option_b": "Pocket the spare key",
                "cta": "Comment A or B for Part 2",
            }
            if ending_type == "cliffhanger_ab"
            else None
        ),
    }
    return json.dumps(payload)


class TestFacelessStory2D(unittest.TestCase):
    def test_all_three_styles_produce_valid_v2_plans(self) -> None:
        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
            for style_id in ("noir_thriller", "cutaway_explainer", "editorial_collage"):
                with self.subTest(style=style_id):
                    self.assertIn(style_id, story.STYLE_PRESETS)
                    plan = story.generate_story_plan(
                        "the missing blueprint",
                        style=style_id,
                        ending_type="cliffhanger_ab",
                        request_fn=None,
                    )
                    self.assertEqual(plan["version"], 2)
                    self.assertEqual(plan["style"], style_id)
                    self.assertIn("visual_bible", plan)
                    self.assertGreaterEqual(len(plan["keyframes"]), 6)
                    self.assertEqual(len(plan["beats"]), len(plan["keyframes"]) * 2)
                    self.assertTrue(plan["beats"][1]["is_punch_in"])
                    self.assertFalse(plan["beats"][0]["is_punch_in"])

    def test_legacy_mode_mapping(self) -> None:
        self.assertEqual(story.normalize_style("3d_explainer"), "cutaway_explainer")
        self.assertEqual(story.normalize_style("roblox_story"), "noir_thriller")
        self.assertEqual(story.normalize_style("parallax_story"), "noir_thriller")
        self.assertEqual(story.normalize_style("map_explainer"), "editorial_collage")
        self.assertEqual(story.normalize_style("cutaway_explainer"), "cutaway_explainer")
        self.assertEqual(story.normalize_style("unknown_mode"), "noir_thriller")

    def test_anti_slop_gate_retries_banned_opener(self) -> None:
        calls: list[list[dict[str, str]]] = []
        slop_script = "Have you ever wondered why vaults have two keys? " + _CLEAN_SCRIPT

        def _stub_llm(messages: list[dict[str, str]]) -> str:
            calls.append(messages)
            if len(calls) == 1:
                return _stub_story_json(script=slop_script)
            return _stub_story_json(script=_CLEAN_SCRIPT)

        plan = story.generate_story_plan(
            "vault key protocol",
            style="noir_thriller",
            ending_type="cliffhanger_ab",
            request_fn=_stub_llm,
        )
        self.assertEqual(len(calls), 2)
        self.assertIn("banned AI-slop opener", calls[1][-1]["content"])
        self.assertEqual(plan["script"], _CLEAN_SCRIPT)
        self.assertEqual(plan["anti_slop_issues"], [])
        self.assertFalse(plan["fallback"])

    def test_cliffhanger_ab_choice_card_and_standalone_omits_it(self) -> None:
        cliff = story.generate_story_plan(
            "midnight courier swap",
            style="noir_thriller",
            ending_type="cliffhanger_ab",
            request_fn=lambda _msgs: _stub_story_json(script=_CLEAN_SCRIPT, ending_type="cliffhanger_ab"),
        )
        self.assertIsInstance(cliff["choice_card"], dict)
        self.assertIn("option_a", cliff["choice_card"])
        self.assertIn("option_b", cliff["choice_card"])

        standalone = story.generate_story_plan(
            "midnight courier swap",
            style="editorial_collage",
            ending_type="standalone_twist",
            request_fn=lambda _msgs: _stub_story_json(script=_CLEAN_SCRIPT, ending_type="standalone_twist"),
        )
        self.assertIsNone(standalone["choice_card"])

    def test_part_two_continuation_propagates_choice(self) -> None:
        captured: list[list[dict[str, str]]] = []

        def _capture(messages: list[dict[str, str]]) -> str:
            captured.append(messages)
            return _stub_story_json(script=_CLEAN_SCRIPT)

        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
            offline_plan = story.generate_story_plan(
                "harbor locker 19",
                style="noir_thriller",
                part_number=2,
                previous_choice="Pocket the spare key",
            )
        self.assertEqual(offline_plan["part_number"], 2)
        self.assertIn("Part 2", offline_plan["title"])
        self.assertIn("Pocket the spare key", offline_plan["script"])
        self.assertTrue(offline_plan["fallback"])

        llm_plan = story.generate_story_plan(
            "harbor locker 19",
            style="noir_thriller",
            part_number=2,
            previous_choice="Pocket the spare key",
            request_fn=_capture,
        )
        self.assertEqual(llm_plan["part_number"], 2)
        self.assertIn("Part 2", captured[0][1]["content"])
        self.assertIn("Pocket the spare key", captured[0][1]["content"])

    def test_deterministic_offline_fallback(self) -> None:
        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
            plan = story.generate_story_plan("battery swelling physics", style="cutaway_explainer")
        self.assertTrue(plan["fallback"])
        self.assertEqual(plan["provider"], "deterministic")
        self.assertEqual(plan["legacy_mode"], "3d_explainer")
        self.assertEqual(plan["anti_slop_issues"], [])

    def test_estimate_story_cost_math(self) -> None:
        klein = story.estimate_story_cost(images.DEFAULT_IMAGE_MODEL, 6)
        self.assertEqual(klein["image_tier"], "standard")
        self.assertEqual(klein["credits"], 500)
        self.assertAlmostEqual(klein["images_usd"], round(6 * 0.0145, 4), places=4)
        self.assertEqual(klein["tts_usd"], 0.0)
        self.assertEqual(klein["render_usd"], 0.0)
        self.assertAlmostEqual(klein["total_usd"], round(klein["llm_usd"] + klein["images_usd"], 4), places=4)

        schnell = story.estimate_story_cost(images.BUDGET_IMAGE_MODEL, 6, paid_tts=True, redraws=2)
        self.assertEqual(schnell["image_tier"], "budget")
        self.assertEqual(schnell["credits"], 200 + 2 * 30)
        self.assertAlmostEqual(schnell["images_usd"], round(8 * 0.003, 4), places=4)
        self.assertAlmostEqual(schnell["tts_usd"], 0.015, places=4)
        self.assertAlmostEqual(
            schnell["total_usd"],
            round(schnell["llm_usd"] + schnell["images_usd"] + 0.015, 4),
            places=4,
        )

        byo = story.estimate_story_cost("none", 6)
        self.assertEqual(byo["image_tier"], "byo")
        self.assertEqual(byo["images_usd"], 0.0)
        self.assertEqual(byo["credits"], 100)

        with self.assertRaises(ValueError):
            story.estimate_story_cost("invalid/model-id", 6)

    def test_taste_context_accepts_str_and_list(self) -> None:
        captured: list[list[dict[str, str]]] = []

        def _capture(messages: list[dict[str, str]]) -> str:
            captured.append(messages)
            return _stub_story_json(script=_CLEAN_SCRIPT)

        story.generate_story_plan(
            "midnight courier",
            taste_context="Short punchy sentences; zero hype",
            request_fn=_capture,
        )
        story.generate_story_plan(
            "midnight courier",
            taste_context=["Crisp cold open", "Tangible prop focus"],
            request_fn=_capture,
        )
        self.assertIn("Short punchy sentences; zero hype", captured[0][1]["content"])
        self.assertIn("- Crisp cold open", captured[1][1]["content"])
        self.assertIn("- Tangible prop focus", captured[1][1]["content"])

    def test_keyframe_count_honored_and_clamped_to_4_through_7(self) -> None:
        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
            p4 = story.generate_story_plan("locker key", keyframe_count=4)
            p_low = story.generate_story_plan("locker key", keyframe_count=2)
            p_high = story.generate_story_plan("locker key", keyframe_count=9)
        self.assertEqual(len(p4["keyframes"]), 4)
        self.assertEqual(len(p4["beats"]), 8)
        self.assertAlmostEqual(p4["cost_estimate"]["images_usd"], round(4 * 0.0145, 4), places=4)
        self.assertEqual(len(p_low["keyframes"]), 4)
        self.assertEqual(len(p_high["keyframes"]), 7)


class TestFacelessImages2D(unittest.TestCase):
    def test_prompt_bible_prepending_and_deterministic_hash(self) -> None:
        bible = {
            "style_name": "Noir Thriller",
            "art_direction": "Gritty 2D comic illustration",
            "lighting": "Sodium-vapor key light",
            "character_anchor": "Trench coat detective",
            "palette": {"bg": "#111318", "accent": "#E6392F"},
            "negative_rules": "no 3D CGI",
        }
        full = images.build_full_prompt("Detects a forged stamp under rain", bible)
        self.assertTrue(full.startswith("Style: Noir Thriller. Gritty 2D comic illustration."))
        self.assertIn("Scene: Detects a forged stamp under rain.", full)
        self.assertIn("Character continuity: Trench coat detective.", full)
        self.assertIn("Avoid: no 3D CGI.", full)

        h1 = images.prompt_cache_key(images.DEFAULT_IMAGE_MODEL, full, "9:16")
        h2 = images.prompt_cache_key(images.DEFAULT_IMAGE_MODEL, "  " + full.replace(" ", "  "), "9:16")
        h3 = images.prompt_cache_key(images.BUDGET_IMAGE_MODEL, full, "9:16")
        self.assertEqual(len(h1), 64)
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)

    def test_cache_hit_skips_http_and_force_refresh_bypasses_cache(self) -> None:
        b64_png = base64.b64encode(_VALID_PNG).decode("ascii")
        calls = 0

        def _fake_post(url: str, headers: dict[str, str], payload: dict[str, object], timeout: float) -> dict[str, object]:
            nonlocal calls
            calls += 1
            return {
                "data": [{"b64_json": b64_png}],
                "usage": {"cost": 0.0123},
            }

        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td)
            first = images.generate_keyframe(
                "k1",
                "Rainy alley door",
                model=images.DEFAULT_IMAGE_MODEL,
                cache_dir=cache_dir,
                api_key="test-key",
                http_post=_fake_post,
            )
            self.assertFalse(first.cached)
            self.assertFalse(first.fallback)
            self.assertEqual(first.mime_type, "image/png")
            self.assertAlmostEqual(first.cost_usd, 0.0123, places=4)
            self.assertEqual(calls, 1)

            second = images.generate_keyframe(
                "k1",
                "Rainy alley door",
                model=images.DEFAULT_IMAGE_MODEL,
                cache_dir=cache_dir,
                api_key="test-key",
                http_post=_fake_post,
            )
            self.assertTrue(second.cached)
            self.assertEqual(second.prompt_hash, first.prompt_hash)
            self.assertAlmostEqual(second.cost_usd, 0.0123, places=4)
            self.assertEqual(calls, 1)

            refreshed = images.generate_keyframe(
                "k1",
                "Rainy alley door",
                model=images.DEFAULT_IMAGE_MODEL,
                cache_dir=cache_dir,
                force_refresh=True,
                api_key="test-key",
                http_post=_fake_post,
            )
            self.assertFalse(refreshed.cached)
            self.assertEqual(calls, 2)

    def test_invalid_model_rejected(self) -> None:
        with self.assertRaises(ValueError):
            images.generate_keyframe("k1", "Test", model="evil/unknown-model")
        with self.assertRaises(ValueError):
            images.generate_keyframes([{"id": "k1", "prompt": "Test"}], model="evil/unknown-model")

    def test_magic_byte_validation_rejects_bogus_bytes(self) -> None:
        bad_b64 = base64.b64encode(b"<html>not an image</html>").decode("ascii")
        frame = images.generate_keyframe(
            "k1",
            "Suspicious payload",
            api_key="test-key",
            http_post=lambda *_args: {"data": [{"b64_json": bad_b64}]},
        )
        self.assertTrue(frame.fallback)
        self.assertEqual(frame.cost_usd, 0.0)
        self.assertEqual(frame.data_url, "")
        self.assertEqual(frame.reason, "invalid_image")

    def test_aspect_4_5_cache_key_distinct_and_size_sent(self) -> None:
        b64_png = base64.b64encode(_VALID_PNG).decode("ascii")
        seen_sizes: list[str] = []

        def _fake_post(_url: str, _headers: dict[str, str], payload: dict[str, object], _timeout: float) -> dict[str, object]:
            seen_sizes.append(str(payload.get("size")))
            return {"data": [{"b64_json": b64_png}]}

        h_916 = images.prompt_cache_key(images.DEFAULT_IMAGE_MODEL, "Scene", "9:16")
        h_45 = images.prompt_cache_key(images.DEFAULT_IMAGE_MODEL, "Scene", "4:5")
        self.assertNotEqual(h_916, h_45)

        f_916 = images.generate_keyframe("k1", "Scene", aspect_ratio="9:16", api_key="test-key", http_post=_fake_post)
        f_45 = images.generate_keyframe("k1", "Scene", aspect_ratio="4:5", api_key="test-key", http_post=_fake_post)
        self.assertEqual(seen_sizes, ["768x1344", "768x960"])
        self.assertNotEqual(f_916.prompt_hash, f_45.prompt_hash)

    def test_oversized_base64_and_sanitized_upstream_reason(self) -> None:
        oversized = "A" * (images._MAX_IMAGE_B64_CHARS + 4)
        with mock.patch.object(images.base64, "b64decode") as mock_decode:
            with self.assertRaises(ValueError):
                images._decode_b64_image(oversized)
            mock_decode.assert_not_called()

        def _boom(*_args: object) -> dict[str, object]:
            raise RuntimeError("secret-provider-token-12345")

        frame = images.generate_keyframe("k1", "Fail safely", api_key="test-key", http_post=_boom)
        self.assertTrue(frame.fallback)
        self.assertEqual(frame.reason, "upstream_error")
        self.assertNotIn("secret-provider-token-12345", frame.reason)

    def test_offline_and_missing_key_graceful_fallback(self) -> None:
        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1", "OPENROUTER_API_KEY": ""}, clear=False):
            offline = images.generate_keyframe("k1", "Offline still")
        self.assertTrue(offline.fallback)
        self.assertEqual(offline.reason, "offline")
        self.assertEqual(offline.cost_usd, 0.0)

        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "0", "OPENROUTER_API_KEY": ""}, clear=False):
            missing = images.generate_keyframe("k2", "No key still")
        self.assertTrue(missing.fallback)
        self.assertEqual(missing.reason, "missing_api_key")
        self.assertEqual(missing.cost_usd, 0.0)


class TestFacelessCheckAndEntitlements(unittest.TestCase):
    def test_expanded_banned_openers_and_modes(self) -> None:
        for opener in (
            "Have you ever wondered why locks jam?",
            "Have you ever noticed the red seal?",
            "Imagine if your key vanished.",
            "In today's video we look at seals.",
            "In today\u2019s video we look at seals.",
            "Here's why the ledger cracked.",
            "And here's the crazy part about margins.",
            "Hey guys check this out.",
            "Welcome back to the vault.",
        ):
            with self.subTest(opener=opener):
                with self.assertRaises(ValueError):
                    faceless_check.check_script_anti_slop(opener)

        words = [
            {"text": "At", "start": 0.0, "end": 0.2},
            {"text": "midnight", "start": 0.2, "end": 0.6},
            {"text": "40%", "start": 0.6, "end": 1.0},
            {"text": "vanishes.", "start": 1.0, "end": 1.5},
        ]
        for mode in (
            "noir_thriller",
            "cutaway_explainer",
            "editorial_collage",
            "map_explainer",
            "parallax_story",
            "3d_explainer",
            "roblox_story",
        ):
            with self.subTest(mode=mode):
                plan = {
                    "style": "FACELESS",
                    "mode": mode,
                    "language": "en",
                    "sfx": [],
                    "runs": [
                        {
                            "first": 0,
                            "last": 3,
                            "scene_kind": "scene_a",
                            "camera_move": "push_in",
                            "palette": "#111318",
                            "hero_label": "40%",
                            "why": "grounded stat beat",
                        }
                    ],
                }
                faceless_check.check({"words": words}, plan)

    def test_entitlements_faceless_and_existing_pricing(self) -> None:
        self.assertEqual(entitlements.FACELESS_SCRIPT_ONLY_CREDITS, 100)
        self.assertEqual(entitlements.FACELESS_BUDGET_STORY_CREDITS, 200)
        self.assertEqual(entitlements.FACELESS_STANDARD_STORY_CREDITS, 500)
        self.assertEqual(entitlements.FACELESS_FRAME_REDRAW_SCHNELL_CREDITS, 30)
        self.assertEqual(entitlements.FACELESS_FRAME_REDRAW_KLEIN_CREDITS, 100)

        # Existing clip pricing must remain untouched.
        self.assertEqual(entitlements.CLIP_CREDIT_COST, 200)
        self.assertEqual(entitlements.EDIT_POLISH_CREDITS, 50)
        self.assertEqual(entitlements.REMAKE_BASE_CREDITS, 400)


class TestFacelessVoice(unittest.TestCase):
    def test_wav_header_duration_parsing_at_24khz(self) -> None:
        wav_bytes = _make_wav_bytes(sample_rate=24000, duration_s=2.5, channels=1)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key", "RELATIV_EDIT_OFFLINE": "0"}):
                result = faceless_voice.resolve_faceless_voice(
                    "One tiny gasket snaps under pressure.",
                    output_dir=Path(td),
                    language="en",
                    openrouter_fn=lambda model, _text, _voice: wav_bytes
                    if model == faceless_voice.OPENROUTER_HEYGEN_MODEL
                    else b"",
                )
        self.assertEqual(result.provider, "openrouter_heygen")
        self.assertAlmostEqual(result.duration_s, 2.5, delta=0.05)

    def test_offline_voice_never_calls_live_providers(self) -> None:
        with (
            tempfile.TemporaryDirectory() as td,
            mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "on", "OPENROUTER_API_KEY": "fixture"}),
            mock.patch.object(faceless_voice, "_run_edge_tts_sync") as edge,
            mock.patch.object(faceless_voice, "_call_openrouter_tts") as remote,
        ):
            with self.assertRaisesRegex(RuntimeError, "Offline mode"):
                faceless_voice.resolve_faceless_voice("Stay local.", output_dir=Path(td))
            remote.assert_not_called()
            edge.assert_not_called()

    def test_voice_fallback_chain(self) -> None:
        pcm = b"\x00\x01" * (44100 * 2)  # 2s of 44.1kHz mono 16-bit PCM

        def _inworld_only(model: str, _text: str, _voice: str) -> bytes:
            if model == faceless_voice.OPENROUTER_HEYGEN_MODEL:
                raise RuntimeError("429 rate limited")
            self.assertEqual(model, faceless_voice.OPENROUTER_INWORLD_MODEL)
            return pcm

        def _always_fail(_model: str, _text: str, _voice: str) -> bytes:
            raise RuntimeError("provider unavailable")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key", "RELATIV_EDIT_OFFLINE": "0"}):
                r_inworld = faceless_voice.resolve_faceless_voice(
                    "Second provider takes over cleanly.",
                    output_dir=root / "inworld",
                    language="es",
                    openrouter_fn=_inworld_only,
                )
                self.assertEqual(r_inworld.provider, "openrouter_inworld")
                self.assertEqual(len(r_inworld.fallback_reasons), 1)
                self.assertAlmostEqual(r_inworld.duration_s, 2.0, delta=0.05)

                r_edge = faceless_voice.resolve_faceless_voice(
                    "Edge fallback handles offline mode.",
                    output_dir=root / "edge",
                    language="hi",
                    openrouter_fn=_always_fail,
                    edge_tts_fn=lambda _t, _v, dest: (
                        dest.write_bytes(b"mp3data") and 1.8,
                        [{"id": "w_0", "w": "Edge", "t0": 0.0, "t1": 0.4}],
                    ),
                )
                self.assertEqual(r_edge.provider, "edge_tts")
                self.assertEqual(len(r_edge.fallback_reasons), 2)
                self.assertAlmostEqual(r_edge.duration_s, 1.8, delta=0.05)

    def test_paid_tts_env_flag_24khz_wav_and_voice_override(self) -> None:
        pcm_24k = b"\x00\x01" * 24000  # 1.0s of 24kHz mono 16-bit PCM
        seen_calls: list[tuple[str, str]] = []

        def _paid_only(model: str, _text: str, voice: str) -> bytes:
            seen_calls.append((model, voice))
            if model in {faceless_voice.OPENROUTER_HEYGEN_MODEL, faceless_voice.OPENROUTER_INWORLD_MODEL}:
                raise RuntimeError("free tier unavailable")
            return pcm_24k

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            env_primary = {
                "OPENROUTER_API_KEY": "test-key",
                "RELATIV_EDIT_OFFLINE": "0",
                "OPENROUTER_TTS_PAID_FALLBACK": "1",
                "OPENROUTER_PAID_TTS_FALLBACK": "0",
            }
            with mock.patch.dict(os.environ, env_primary, clear=False):
                paid = faceless_voice.resolve_faceless_voice(
                    "Paid fallback uses 24kHz PCM.",
                    output_dir=root / "paid",
                    language="en",
                    voice="nova",
                    openrouter_fn=_paid_only,
                )
                self.assertEqual(paid.provider, "openrouter_paid")
                self.assertEqual(len(paid.fallback_reasons), 2)
                self.assertAlmostEqual(paid.duration_s, 1.0, delta=0.02)
                with wave.open(paid.audio_path, "rb") as wf:
                    self.assertEqual(wf.getframerate(), 24000)
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(seen_calls[0][1], "nova")
                self.assertEqual(seen_calls[2][1], "nova")

            env_override_off = {
                "OPENROUTER_TTS_PAID_FALLBACK": "0",
                "OPENROUTER_PAID_TTS_FALLBACK": "1",
            }
            with mock.patch.dict(os.environ, env_override_off, clear=False):
                self.assertFalse(faceless_voice._paid_tts_enabled())

            env_alias_on = {
                "OPENROUTER_TTS_PAID_FALLBACK": "",
                "OPENROUTER_PAID_TTS_FALLBACK": "1",
            }
            with mock.patch.dict(os.environ, env_alias_on, clear=False):
                self.assertTrue(faceless_voice._paid_tts_enabled())

            with self.assertRaises(ValueError):
                faceless_voice._write_pcm_wav(b"\x00\x01\x02", root / "odd.wav", sample_rate=24000)
            with self.assertRaises(ValueError):
                faceless_voice._write_pcm_wav(
                    b"\x00" * (faceless_voice.MAX_PCM_BYTES + 2),
                    root / "big.wav",
                    sample_rate=24000,
                )


class TestXperimentDiaryPreset(unittest.TestCase):
    def test_preset_definition_and_normalize_style_aliases(self) -> None:
        self.assertIn("xperiment_diary", story.STYLE_PRESETS)
        preset = story.STYLE_PRESETS["xperiment_diary"]
        self.assertEqual(preset["id"], "xperiment_diary")
        self.assertEqual(preset["label"], "XPERIMENT · Hostel Diary")
        self.assertEqual(preset["legacy_mode"], "parallax_story")
        self.assertEqual(preset["palette"]["bg"], "#0E0F12")
        self.assertEqual(preset["palette"]["accent"], "#E8A849")
        self.assertEqual(preset["palette"]["highlight"], "#F2EFE9")
        self.assertEqual(preset["default_overlay"], "stamp")
        self.assertEqual(preset["default_sfx"], ["shutter", "hit", "tick", "rise"])

        self.assertEqual(story.normalize_style("xperiment"), "xperiment_diary")
        self.assertEqual(story.normalize_style("hostel_diary"), "xperiment_diary")
        self.assertEqual(story.normalize_style("xperiment_diary"), "xperiment_diary")
        self.assertEqual(story.normalize_style("XPERIMENT"), "xperiment_diary")

    def test_offline_xperiment_diary_plan_is_valid_v2_and_anti_slop_clean(self) -> None:
        with mock.patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
            cliff = story.generate_story_plan(
                "shipping v1 before sunrise",
                style="xperiment_diary",
                ending_type="cliffhanger_ab",
            )
            standalone = story.generate_story_plan(
                "shipping v1 before sunrise",
                style="hostel_diary",
                ending_type="standalone_twist",
            )

        for plan in (cliff, standalone):
            self.assertEqual(plan["version"], 2)
            self.assertEqual(plan["style"], "xperiment_diary")
            self.assertEqual(plan["legacy_mode"], "parallax_story")
            self.assertEqual(plan["anti_slop_issues"], [])
            word_count = len(plan["script"].split())
            self.assertGreaterEqual(word_count, 80)
            self.assertLessEqual(word_count, 165)
            self.assertGreaterEqual(len(plan["keyframes"]), 6)
            self.assertEqual(len(plan["beats"]), len(plan["keyframes"]) * 2)
            self.assertEqual(plan["visual_bible"]["palette"]["accent"], "#E8A849")
            self.assertFalse(plan["beats"][0]["is_punch_in"])
            self.assertTrue(plan["beats"][1]["is_punch_in"])
            self.assertIn("hostel", plan["keyframes"][0]["prompt"].lower())

        self.assertIsInstance(cliff["choice_card"], dict)
        self.assertIsNone(standalone["choice_card"])


class TestFacelessImagesLoqFailover(unittest.TestCase):
    def test_loq_primary_success_skips_openrouter_and_cache_preserves_provider(self) -> None:
        b64_png = base64.b64encode(_VALID_PNG).decode("ascii")
        loq_calls: list[tuple[str, dict[str, str], dict[str, object]]] = []
        openrouter_calls = 0

        def _fake_loq_post(
            url: str,
            headers: dict[str, str],
            payload: dict[str, object],
            _timeout: float,
        ) -> dict[str, object]:
            loq_calls.append((url, headers, payload))
            return {"data": [{"b64_json": b64_png}]}

        def _fail_if_openrouter_called(*_args: object) -> dict[str, object]:
            nonlocal openrouter_calls
            openrouter_calls += 1
            raise AssertionError("OpenRouter must not be called when LOQ primary succeeds")

        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "cache"
            lock_path = Path(td) / "spare-gpu.lock"
            env = {
                "LOQ_IMAGE_BASE_URL": "http://100.64.0.10:8188",
                "LOQ_IMAGE_TOKEN": "loq-test-token",
                "LOQ_IMAGE_LOCK_PATH": str(lock_path),
                "RELATIV_EDIT_OFFLINE": "0",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                first = images.generate_keyframe(
                    "k1",
                    "3am concrete hostel desk with amber lamp",
                    model=images.DEFAULT_IMAGE_MODEL,
                    cache_dir=cache_dir,
                    api_key="openrouter-test-key",
                    http_post=_fail_if_openrouter_called,
                    loq_http_post=_fake_loq_post,
                )
                self.assertEqual(first.provider, "loq")
                self.assertEqual(first.as_dict()["provider"], "loq")
                self.assertEqual(first.cost_usd, 0.0)
                self.assertFalse(first.fallback)
                self.assertFalse(first.cached)
                self.assertEqual(first.mime_type, "image/png")
                self.assertEqual(openrouter_calls, 0)
                self.assertEqual(len(loq_calls), 1)
                self.assertEqual(loq_calls[0][0], "http://100.64.0.10:8188/v1/images")
                self.assertEqual(loq_calls[0][1].get("Authorization"), "Bearer loq-test-token")

                second = images.generate_keyframe(
                    "k1",
                    "3am concrete hostel desk with amber lamp",
                    model=images.DEFAULT_IMAGE_MODEL,
                    cache_dir=cache_dir,
                    api_key="openrouter-test-key",
                    http_post=_fail_if_openrouter_called,
                    loq_http_post=_fail_if_openrouter_called,
                )
                self.assertTrue(second.cached)
                self.assertEqual(second.provider, "loq")
                self.assertEqual(second.as_dict()["provider"], "loq")
                self.assertEqual(second.cost_usd, 0.0)
                self.assertFalse(second.fallback)
                self.assertEqual(openrouter_calls, 0)
                self.assertEqual(len(loq_calls), 1)

    def test_loq_failure_automatically_fails_over_to_openrouter(self) -> None:
        b64_png = base64.b64encode(_VALID_PNG).decode("ascii")

        def _loq_conn_error(*_args: object) -> object:
            raise ConnectionError("LOQ host unreachable")

        def _loq_timeout(*_args: object) -> object:
            raise TimeoutError("LOQ inference timed out")

        def _loq_http_503(*_args: object) -> object:
            return SimpleNamespace(status_code=503, text="GPU busy", content=b"GPU busy")

        for label, loq_stub in (
            ("connection_error", _loq_conn_error),
            ("timeout", _loq_timeout),
            ("http_503", _loq_http_503),
        ):
            with self.subTest(failure=label):
                openrouter_calls = 0

                def _fake_openrouter(*_args: object) -> dict[str, object]:
                    nonlocal openrouter_calls
                    openrouter_calls += 1
                    return {
                        "data": [{"b64_json": b64_png}],
                        "usage": {"cost": 0.0145},
                    }

                with tempfile.TemporaryDirectory() as td:
                    env = {
                        "LOQ_IMAGE_BASE_URL": "http://100.64.0.10:8188",
                        "LOQ_IMAGE_LOCK_PATH": str(Path(td) / "gpu.lock"),
                        "RELATIV_EDIT_OFFLINE": "0",
                    }
                    with mock.patch.dict(os.environ, env, clear=False):
                        frame = images.generate_keyframe(
                            "k2",
                            f"Failover test {label}",
                            model=images.DEFAULT_IMAGE_MODEL,
                            api_key="openrouter-test-key",
                            http_post=_fake_openrouter,
                            loq_http_post=loq_stub,
                        )
                self.assertEqual(openrouter_calls, 1)
                self.assertEqual(frame.provider, "openrouter")
                self.assertEqual(frame.as_dict()["provider"], "openrouter")
                self.assertFalse(frame.fallback)
                self.assertEqual(frame.mime_type, "image/png")
                self.assertAlmostEqual(frame.cost_usd, 0.0145, places=4)

    def test_openrouter_ssrf_guard_blocks_private_while_loq_tailscale_allowed(self) -> None:
        def _fail_if_client_used(*_args: object, **_kwargs: object) -> object:
            raise AssertionError("httpx.Client must never open for SSRF-blocked URLs")

        fake_httpx = SimpleNamespace(Client=_fail_if_client_used)
        for blocked_url in (
            "http://127.0.0.1/secret.png",
            "https://10.0.0.1/internal.png",
        ):
            with self.subTest(blocked_url=blocked_url):
                with self.assertRaises(ValueError):
                    images._validate_remote_image_url(blocked_url)

                with (
                    mock.patch.dict(os.environ, {"LOQ_IMAGE_BASE_URL": ""}, clear=False),
                    mock.patch.dict(sys.modules, {"httpx": fake_httpx}),
                ):
                    frame = images.generate_keyframe(
                        "k3",
                        "SSRF rejection check",
                        api_key="openrouter-test-key",
                        http_post=lambda *_args, u=blocked_url: {"data": [{"url": u}]},
                    )
                self.assertTrue(frame.fallback)
                self.assertEqual(frame.provider, "fallback")
                self.assertEqual(frame.reason, "invalid_url")

        # Operator-configured Tailscale LOQ endpoint is explicitly allowed.
        self.assertEqual(
            images._loq_images_endpoint("http://100.64.0.10:8188"),
            "http://100.64.0.10:8188/v1/images",
        )
        b64_png = base64.b64encode(_VALID_PNG).decode("ascii")
        with tempfile.TemporaryDirectory() as td:
            env = {
                "LOQ_IMAGE_BASE_URL": "http://100.64.0.10:8188",
                "LOQ_IMAGE_LOCK_PATH": str(Path(td) / "gpu.lock"),
                "RELATIV_EDIT_OFFLINE": "0",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                loq_frame = images.generate_keyframe(
                    "k4",
                    "Tailscale LOQ allowed check",
                    loq_http_post=lambda *_args: {"data": [{"b64_json": b64_png}]},
                )
        self.assertEqual(loq_frame.provider, "loq")
        self.assertFalse(loq_frame.fallback)
        self.assertEqual(loq_frame.cost_usd, 0.0)


@unittest.skipUnless(
    _HAS_DB_API_DEPS,
    "requires fastapi, httpx, sqlalchemy, and aiosqlite",
)
class TestFacelessDurableJobsAndWorker(unittest.TestCase):
    def test_jobs_submit_credits_pools_idempotency_status_and_failure_refund(self) -> None:
        from backend.database.base import Base
        from backend.database.models import (
            ClipModel,
            CreditTransactionModel,
            RequestCounter,
            TaskModel,
            UserModel,
        )
        from backend.database.session import get_session
        from backend.routers import faceless_router
        from backend.routers.auth_router import get_current_user
        from backend.services import credits

        async def _scenario() -> None:
            engine = create_async_engine("sqlite+aiosqlite://")
            tables = [
                RequestCounter.__table__,
                UserModel.__table__,
                TaskModel.__table__,
                ClipModel.__table__,
                CreditTransactionModel.__table__,
            ]
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all, tables=tables)

            session_factory = async_sessionmaker(engine, expire_on_commit=False)

            pro_user = UserModel(
                id="user-pro-1",
                email="pro@example.com",
                role="creator",
                name="Pro Creator",
                plan_tier="pro",
                polar_subscription_status="active",
                credit_balance=1000,
                is_admin=False,
            )
            free_user = UserModel(
                id="user-free-1",
                email="free@example.com",
                role="creator",
                name="Free Creator",
                plan_tier="free",
                polar_subscription_status="none",
                credit_balance=400,
                is_admin=False,
            )
            byo_user = UserModel(
                id="user-byo-1",
                email="byo@example.com",
                role="creator",
                name="BYO Creator",
                plan_tier="free",
                polar_subscription_status="none",
                credit_balance=250,
                is_admin=False,
            )
            broke_user = UserModel(
                id="user-broke-1",
                email="broke@example.com",
                role="creator",
                name="Broke Creator",
                plan_tier="free",
                polar_subscription_status="none",
                credit_balance=150,
                is_admin=False,
            )
            async with session_factory() as seed_session:
                seed_session.add_all([pro_user, free_user, byo_user, broke_user])
                await seed_session.commit()

            active_user: dict[str, UserModel] = {"current": pro_user}

            app = fastapi.FastAPI()
            app.include_router(faceless_router.router)

            async def _override_session():
                async with session_factory() as session:
                    yield session

            def _override_user() -> UserModel:
                return active_user["current"]

            app.dependency_overrides[get_session] = _override_session
            app.dependency_overrides[get_current_user] = _override_user

            env = {
                "EDIT_BETA_GATE": "0",
                "FACELESS_BETA_GATE": "0",
                "PIPELINE_ROLE": "api",
                "PIPELINE_PAUSED": "0",
                "PIPELINE_FREE_PAUSED": "0",
                "PIPELINE_PREMIUM_PAUSED": "0",
            }
            transport = httpx.ASGITransport(app=app)
            with mock.patch.dict(os.environ, env, clear=False):
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                    # 1. Standard story (500 credits) for pro user -> premium pool + idempotency.
                    std_body = {
                        "topic": "hostel room 308 midnight launch",
                        "style": "xperiment_diary",
                        "image_model": images.DEFAULT_IMAGE_MODEL,
                        "include_images": True,
                        "idempotency_key": "idem-std-001",
                    }
                    with mock.patch.dict(os.environ, {"PIPELINE_ROLE": "legacy"}):
                        legacy = await client.post("/api/v1/faceless/jobs", json=std_body)
                        self.assertEqual(legacy.status_code, 503)
                    with mock.patch.dict(os.environ, {"FACELESS_BETA_GATE": "1"}):
                        private = await client.post("/api/v1/faceless/jobs", json=std_body)
                        self.assertEqual(private.status_code, 403)
                    unmetered = await client.post("/api/v1/faceless/images", json={
                        "keyframes": [{"id": "k1", "prompt": "a vault"}],
                    })
                    self.assertEqual(unmetered.status_code, 403)
                    r1 = await client.post("/api/v1/faceless/jobs", json=std_body)
                    self.assertEqual(r1.status_code, 202, r1.text)
                    d1 = r1.json()
                    self.assertEqual(d1["status"], "queued")
                    self.assertEqual(d1["worker_pool"], "premium")
                    self.assertEqual(d1["credits_reserved"], entitlements.FACELESS_STANDARD_STORY_CREDITS)
                    self.assertEqual(d1["credits_remaining"], 500)
                    self.assertEqual(d1["job_id"], d1["task_id"])

                    # Replaying exact same idempotency_key returns same job_id without double-charging.
                    r1_dup = await client.post("/api/v1/faceless/jobs", json=std_body)
                    self.assertEqual(r1_dup.status_code, 202, r1_dup.text)
                    d1_dup = r1_dup.json()
                    self.assertEqual(d1_dup["job_id"], d1["job_id"])
                    self.assertEqual(d1_dup["credits_reserved"], 500)
                    self.assertEqual(d1_dup["credits_remaining"], 500)

                    with mock.patch.dict(entitlements.FACELESS_MONTHLY_KLEIN_CAP, {"pro": 1}):
                        capped = await client.post("/api/v1/faceless/jobs", json={
                            **std_body, "idempotency_key": "second",
                        })
                        self.assertEqual(capped.status_code, 429, capped.text)
                        self.assertEqual(capped.json()["detail"]["code"], "FACELESS_MONTHLY_KLEIN_CAP")
                    # Reusing idempotency_key with different settings fails with 409.
                    r1_conflict = await client.post(
                        "/api/v1/faceless/jobs",
                        json={**std_body, "topic": "different topic"},
                    )
                    self.assertEqual(r1_conflict.status_code, 409)

                    # 2. Budget story (200 credits) for free user -> free pool.
                    active_user["current"] = free_user
                    r2 = await client.post(
                        "/api/v1/faceless/jobs",
                        json={
                            "topic": "the second vault key",
                            "style": "noir_thriller",
                            "image_model": images.BUDGET_IMAGE_MODEL,
                            "include_images": True,
                        },
                    )
                    self.assertEqual(r2.status_code, 202, r2.text)
                    d2 = r2.json()
                    self.assertEqual(d2["worker_pool"], "free")
                    self.assertEqual(d2["credits_reserved"], entitlements.FACELESS_BUDGET_STORY_CREDITS)
                    self.assertEqual(d2["credits_remaining"], 200)

                    # 3. Script-only story (100 credits) -> free pool.
                    active_user["current"] = byo_user
                    r3 = await client.post(
                        "/api/v1/faceless/jobs",
                        json={
                            "topic": "battery swelling physics",
                            "style": "cutaway_explainer",
                            "image_model": "none",
                            "include_images": False,
                        },
                    )
                    self.assertEqual(r3.status_code, 202, r3.text)
                    d3 = r3.json()
                    self.assertEqual(d3["worker_pool"], "free")
                    self.assertEqual(d3["credits_reserved"], entitlements.FACELESS_SCRIPT_ONLY_CREDITS)
                    self.assertEqual(d3["credits_remaining"], 150)

                    # 4. Insufficient credits -> 402.
                    active_user["current"] = broke_user
                    r4 = await client.post(
                        "/api/v1/faceless/jobs",
                        json={
                            "topic": "cannot afford standard",
                            "style": "noir_thriller",
                            "image_model": images.DEFAULT_IMAGE_MODEL,
                            "include_images": True,
                        },
                    )
                    self.assertEqual(r4.status_code, 402, r4.text)
                    self.assertEqual(r4.json()["detail"]["code"], "INSUFFICIENT_CREDITS")

                    # 5. GET /api/v1/faceless/jobs/{job_id} returns queued job for owner, 404 for another user.
                    active_user["current"] = pro_user
                    g_owner = await client.get(f"/api/v1/faceless/jobs/{d1['job_id']}")
                    self.assertEqual(g_owner.status_code, 200, g_owner.text)
                    g_data = g_owner.json()
                    self.assertEqual(g_data["job_id"], d1["job_id"])
                    self.assertEqual(g_data["status"], "queued")
                    self.assertEqual(g_data["worker_pool"], "premium")
                    self.assertEqual(g_data["credits_reserved"], 500)
                    self.assertEqual(g_data["clips"], [])

                    active_user["current"] = free_user
                    g_other = await client.get(f"/api/v1/faceless/jobs/{d1['job_id']}")
                    self.assertEqual(g_other.status_code, 404)

            # 6. Verify DB state + 100% refund on terminal failure settlement.
            async with session_factory() as verify_session:
                pro_row = (
                    await verify_session.execute(
                        select(UserModel).where(UserModel.id == pro_user.id)
                    )
                ).scalar_one()
                self.assertEqual(pro_row.credit_balance, 500)

                pro_tasks = (
                    await verify_session.execute(
                        select(TaskModel).where(TaskModel.user_id == pro_user.id)
                    )
                ).scalars().all()
                self.assertEqual(len(pro_tasks), 1)
                self.assertEqual(pro_tasks[0].job_kind, "faceless_story")
                self.assertEqual(pro_tasks[0].worker_pool, "premium")

                broke_tasks = (
                    await verify_session.execute(
                        select(TaskModel).where(TaskModel.user_id == broke_user.id)
                    )
                ).scalars().all()
                self.assertEqual(broke_tasks, [])

                reservation = credits.CreditReservation(**pro_tasks[0].job_payload["reservation"])
                balance_after_refund = await credits.settle_job(
                    verify_session,
                    reservation,
                    output_clips=0,
                    failed=True,
                )
                self.assertEqual(balance_after_refund, 1000)

                # Idempotent re-settlement must not double-refund.
                balance_repeat = await credits.settle_job(
                    verify_session,
                    reservation,
                    output_clips=0,
                    failed=True,
                )
                self.assertEqual(balance_repeat, 1000)

                pro_after = (
                    await verify_session.execute(
                        select(UserModel).where(UserModel.id == pro_user.id)
                    )
                ).scalar_one()
                self.assertEqual(pro_after.credit_balance, 1000)

            await engine.dispose()

        asyncio.run(_scenario())

    def test_topic_only_job_rejects_demo_script_before_image_spend(self) -> None:
        from backend import worker
        from backend.services import dispatch

        claim = dispatch.Claim(
            "task", "token", "faceless_story", "faceless://test",
            {"options": {"topic": "Astronomy"}}, 1,
        )
        with (
            tempfile.TemporaryDirectory() as td,
            mock.patch.dict(os.environ, {"RELATIV_JOB_DIR": td}),
            mock.patch.object(story, "generate_story_plan", return_value={"fallback": True}),
            mock.patch.object(images, "generate_keyframes") as generate,
            mock.patch.object(faceless_voice, "resolve_faceless_voice") as voice,
        ):
            with self.assertRaisesRegex(RuntimeError, "story provider unavailable"):
                asyncio.run(worker._run_faceless_story_job(claim, mock.Mock()))
            generate.assert_not_called()
            voice.assert_not_called()

    def test_worker_rejects_incomplete_frames_before_voice(self) -> None:
        from backend import worker
        from backend.services import dispatch

        plan = {
            "keyframes": [{"id": "k1"}, {"id": "k2"}],
            "beats": [{"frame_id": "k1"}, {"frame_id": "k2"}],
        }
        claim = dispatch.Claim(
            "task", "token", "faceless_story", "faceless://test",
            {"options": {"topic": "Test frames", "include_images": True}}, 1,
        )
        for state in ("queued", "processing"):
            row = SimpleNamespace(status=state, job_kind=claim.kind, job_payload=claim.payload)
            self.assertEqual(dispatch.settings_phase(row), "locked")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "real.png"
            path.write_bytes(_VALID_PNG)
            empty = Path(td) / "empty.png"
            empty.touch()
            first = {"frame_id": "k1", "path": str(path)}
            second = {"frame_id": "k2", "path": str(path)}
            with (
                mock.patch.dict(os.environ, {"RELATIV_JOB_DIR": td}),
                mock.patch.object(story, "generate_story_plan", return_value=plan),
                mock.patch.object(images, "generate_keyframes") as generate,
                mock.patch.object(faceless_voice, "resolve_faceless_voice") as voice,
            ):
                for frames in ([], [first], [first, {**second, "fallback": True}],
                               [first, {**second, "path": str(empty)}]):
                    generate.return_value = frames
                    with self.assertRaisesRegex(RuntimeError, "FACELESS_RENDER_FAILED"):
                        asyncio.run(worker._run_faceless_story_job(claim, mock.Mock()))
                voice.assert_not_called()
                self.assertEqual(worker._faceless_frame_map(plan, [first, second]), {"k1": path, "k2": path})

    def test_graphic_cards_show_the_beat_text(self) -> None:
        from backend import worker
        from PIL import Image, ImageChops

        with tempfile.TemporaryDirectory() as td:
            a = worker._faceless_graphic_card({}, "The server started.", 0, Path(td))
            b = worker._faceless_graphic_card({}, "The bot stayed silent.", 1, Path(td))
            with Image.open(a) as first, Image.open(b) as second:
                self.assertEqual(first.size, (1080, 1920))
                self.assertIsNotNone(ImageChops.difference(first, second).getbbox())

    def test_worker_orchestrate_faceless_story_isolated(self) -> None:
        from backend import worker
        from backend.services import dispatch

        steps_seen: list[int] = []

        def _progress(_msg: str, step: int | None = None, **_kwargs: object) -> None:
            if isinstance(step, int):
                steps_seen.append(step)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            claim = dispatch.Claim(
                task_id="task-faceless-01",
                token="tok-faceless-01",
                kind="faceless_story",
                source="faceless://xperiment_diary/tech",
                payload={
                    "options": {
                        "topic": "shipping v1 before sunrise",
                        "script": _CLEAN_SCRIPT,
                        "style": "xperiment_diary",
                        "niche": "tech",
                        "goal": "max_views",
                        "ending_type": "cliffhanger_ab",
                        "language": "en",
                        "image_model": "none",
                        "include_images": False,
                        "keyframe_count": 6,
                    },
                    "reservation": {"requested_clips": 1, "reserved": 100},
                },
                attempt=1,
            )

            def _fake_voice(
                _script: str,
                *,
                output_dir: Path,
                language: str = "en",
                voice: str | None = None,
                allow_paid_fallback: bool = True,
            ) -> SimpleNamespace:
                del voice, allow_paid_fallback
                wav_path = Path(output_dir) / "narration.wav"
                wav_path.write_bytes(_make_wav_bytes(duration_s=2.0))
                return SimpleNamespace(
                    audio_path=str(wav_path),
                    duration_s=0.8,  # Deliberately underestimated provider metadata.
                    word_timings=[],
                    provider="edge_tts",
                    model="edge",
                    language=language,
                    fallback_reasons=[],
                )

            def _fake_render(
                _plan: dict,
                _frames: list,
                audio_path: Path,
                duration_s: float,
                work_dir: Path,
            ) -> tuple[Path, Path]:
                self.assertTrue(Path(audio_path).is_file())
                self.assertAlmostEqual(duration_s, 2.0, places=2)
                mp4 = Path(work_dir) / "faceless_story.mp4"
                jpg = Path(work_dir) / "thumb.jpg"
                mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
                jpg.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9")
                return mp4, jpg

            env = {
                "RELATIV_EDIT_OFFLINE": "1",
                "RELATIV_JOB_DIR": str(root),
            }
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch.object(faceless_voice, "resolve_faceless_voice", side_effect=_fake_voice) as mock_voice,
                mock.patch.object(worker, "_render_faceless_2d_video", side_effect=_fake_render) as mock_render,
                mock.patch.object(
                    worker,
                    "_run_faceless_story_job",
                    wraps=worker._run_faceless_story_job,
                ) as spy_faceless_job,
            ):
                clips = asyncio.run(worker._orchestrate(claim, _progress, on_clip=None))

            spy_faceless_job.assert_awaited_once()
            mock_voice.assert_called_once()
            mock_render.assert_called_once()
            self.assertEqual(steps_seen, [1, 3, 5, 7])
            self.assertEqual(len(clips), 1)
            clip = clips[0]
            self.assertTrue(Path(clip["file_path"]).is_file())
            self.assertTrue(Path(clip["thumb_path"]).is_file())
            self.assertAlmostEqual(clip["duration_s"], 2.0, places=2)
            self.assertEqual(clip["edit_document"]["kind"], "faceless_story")
            self.assertEqual(clip["edit_document"]["style"], "xperiment_diary")
            self.assertEqual(clip["edit_document"]["keyframe_count"], 6)
            self.assertEqual(clip["edit_document"]["beat_count"], 12)


if __name__ == "__main__":
    unittest.main()
