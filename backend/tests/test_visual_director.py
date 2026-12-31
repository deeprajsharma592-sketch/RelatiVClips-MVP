"""Offline unit tests for backend.pipeline.visual_director (Phase 2)."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from backend.pipeline import visual_director as vd
from backend.pipeline.unified_edit.schema import timeline_from_dict, validate_timeline


def _make_png(width: int = 800, height: int = 1200, *, rgba: bool = False) -> bytes:
    """Build a valid minimal PNG in pure stdlib (zero Pillow dependency)."""
    color_type = 6 if rgba else 2
    bpp = 4 if rgba else 3
    sig = b"\x89PNG\r\n\x1a\n"

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    # Single white row repeated efficiently with zlib compression.
    row = b"\x00" + (b"\xff" * (width * bpp))
    raw = row * height
    idat = zlib.compress(raw, level=1)
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _make_jpeg_stub(width: int = 900, height: int = 1400) -> bytes:
    """Build a minimal JPEG header containing a valid SOF0 marker."""
    soi = b"\xff\xd8"
    app0_body = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    app0 = b"\xff\xe0" + struct.pack(">H", len(app0_body) + 2) + app0_body
    # SOF0: length=11, precision=8, height, width, components=1, comp_spec=3 bytes
    sof0 = b"\xff\xc0" + struct.pack(">HBHHBBBB", 11, 8, height, width, 1, 1, 0x11, 0)
    sos = b"\xff\xda" + struct.pack(">HBBBB", 8, 1, 1, 0, 0) + b"\x00\x3f\x00"
    eoi = b"\xff\xd9"
    return soi + app0 + sof0 + sos + eoi


def _make_webp_vp8l_stub(width: int = 800, height: int = 1000) -> bytes:
    """Build a minimal RIFF/WEBP VP8L header with valid dimensions."""
    bits = ((width - 1) & 0x3FFF) | (((height - 1) & 0x3FFF) << 14)
    vp8l_payload = b"\x2f" + struct.pack("<I", bits) + b"\x00\x00\x00"
    vp8l_chunk = b"VP8L" + struct.pack("<I", len(vp8l_payload)) + vp8l_payload
    riff_body = b"WEBP" + vp8l_chunk
    return b"RIFF" + struct.pack("<I", len(riff_body)) + riff_body


def _candidate(
    *,
    url: str = "https://images.pexels.com/photos/123/photo.jpg",
    preview_url: str = "https://images.pexels.com/photos/123/preview.jpg",
    provider: str = "pexels",
    license_name: str = "Pexels License",
    license_url: str = "https://www.pexels.com/license/",
    attribution: str = "Jane Doe via Pexels",
    width: int = 1080,
    height: int = 1920,
    title: str = "Vintage hourglass on wooden desk",
    source_page_url: str = "https://www.pexels.com/photo/123/",
    tags: tuple[str, ...] = ("hourglass", "time"),
) -> vd.AssetCandidate:
    return vd.AssetCandidate(
        url=url,
        preview_url=preview_url,
        provider=provider,
        license_name=license_name,
        license_url=license_url,
        attribution=attribution,
        width=width,
        height=height,
        title=title,
        source_page_url=source_page_url,
        tags=tags,
    )


class _FakeProvider:
    def __init__(self, name: str, items: list[vd.AssetCandidate] | Exception) -> None:
        self.name = name
        self._items = items
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return True

    def search(self, query: str, *, orientation: str = "portrait", limit: int = 8) -> list[vd.AssetCandidate]:
        self.calls.append(query)
        if isinstance(self._items, Exception):
            raise self._items
        return list(self._items[:limit])


class TestMetaphorIdeation(unittest.TestCase):
    def test_abstract_concepts_expand_to_sharp_metaphors(self) -> None:
        cases = [
            ("delaying decisions", "Every day you put off the launch you lose ground.", ("hourglass", "elevator", "train")),
            ("nobody sees it", "You build something great but nobody ever sees it.", ("storefront", "window", "stage")),
            ("compounding growth", "Tiny habits compound into massive leverage.", ("seedling", "staircase", "tree rings")),
            ("focus", "Stop letting notifications scatter your attention.", ("spotlight", "crowd", "compass")),
            ("artisan coffee craft", "Morning pour over ritual with fresh beans.", ("coffee", "pour over", "espresso")),
            ("distribution system", "Without distribution your product stays silent.", ("parcel", "transit", "lighthouse")),
        ]
        for concept, spoken, expected_any in cases:
            with self.subTest(concept=concept):
                intent = vd.VisualBeatIntent(
                    beat_id="b1",
                    spoken_text=spoken,
                    concept=concept,
                    visual_role="metaphor",
                )
                metaphors, queries = vd.plan_visual_queries(intent)
                joined = " | ".join(metaphors + queries)
                self.assertTrue(
                    any(tok in joined for tok in expected_any),
                    f"Expected one of {expected_any} in {joined!r}",
                )
                for q in queries:
                    self.assertLessEqual(len(q.split()), 5, f"Query too long: {q!r}")

    def test_privacy_never_leaks_raw_transcript(self) -> None:
        private_transcript = (
            "Yesterday my cofounder Priya and I argued about raising two million from Acme Ventures "
            "because our Q3 churn hit fourteen percent in Bangalore."
        )
        intent = vd.VisualBeatIntent(
            beat_id="b_priv",
            spoken_text=private_transcript,
            concept="burnout and pressure",
            visual_role="metaphor",
        )
        _metaphors, queries = vd.plan_visual_queries(intent)
        self.assertTrue(queries)
        for q in queries:
            self.assertLessEqual(len(q.split()), 5)
            self.assertNotIn("priya", q.lower())
            self.assertNotIn("acme", q.lower())
            self.assertNotIn("bangalore", q.lower())
            self.assertNotIn("fourteen", q.lower())

    def test_concrete_product_and_editorial_cutout_queries(self) -> None:
        product = vd.VisualBeatIntent(
            beat_id="b_prod",
            spoken_text="Fresh espresso poured slowly.",
            concept="ceramic espresso cup",
            visual_role="product",
            avoid_terms=("plastic", "starbucks"),
        )
        _m, q_prod = vd.plan_visual_queries(product)
        self.assertTrue(any("espresso" in q for q in q_prod))
        self.assertTrue(all("plastic" not in q and "starbucks" not in q for q in q_prod))

        cutout = vd.VisualBeatIntent(
            beat_id="b_cut",
            spoken_text="Waiting too long kills momentum.",
            concept="delay",
            visual_role="editorial_cutout",
        )
        _m2, q_cut = vd.plan_visual_queries(cutout)
        self.assertTrue(q_cut[0].endswith("engraving"))

    def test_injectable_query_fn_and_fallback(self) -> None:
        intent = vd.VisualBeatIntent(beat_id="b_fn", spoken_text="text", concept="delay")
        m, q = vd.plan_visual_queries(
            intent,
            query_fn=lambda it: (["rusty brass clock"], ["rusty brass clock", "closing iron gate"]),
        )
        self.assertEqual(m, ["rusty brass clock"])
        self.assertEqual(q, ["rusty brass clock", "closing iron gate"])

        # Dict shape + avoid_terms filtering
        intent_avoid = vd.VisualBeatIntent(
            beat_id="b_fn2", spoken_text="text", concept="delay", avoid_terms=("iron",)
        )
        m2, q2 = vd.plan_visual_queries(
            intent_avoid,
            query_fn=lambda it: {"metaphors": ["hourglass"], "queries": ["closing iron gate", "sand timer wood"]},
        )
        self.assertEqual(m2, ["hourglass"])
        self.assertEqual(q2, ["sand timer wood"])

        # Exception degrades cleanly to deterministic planner
        m3, q3 = vd.plan_visual_queries(
            intent,
            query_fn=lambda it: (_ for _ in ()).throw(RuntimeError("llm down")),
        )
        self.assertTrue(m3)
        self.assertTrue(q3)


class TestImageParsingAndSSRF(unittest.TestCase):
    def test_inspect_image_bytes_pure_stdlib(self) -> None:
        png = _make_png(720, 1280)
        self.assertEqual(vd.inspect_image_bytes(png), ("image/png", (720, 1280)))

        jpg = _make_jpeg_stub(1080, 1920)
        self.assertEqual(vd.inspect_image_bytes(jpg), ("image/jpeg", (1080, 1920)))

        webp = _make_webp_vp8l_stub(800, 1000)
        self.assertEqual(vd.inspect_image_bytes(webp), ("image/webp", (800, 1000)))

        self.assertEqual(vd.inspect_image_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'/>"), (None, None))

    def test_ssrf_guard_blocks_private_and_insecure_urls(self) -> None:
        bad_urls = [
            "http://example.com/a.jpg",
            "https://localhost/a.jpg",
            "https://127.0.0.1/a.jpg",
            "https://10.0.0.5/a.jpg",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/a.jpg",
            "https://[::ffff:127.0.0.1]/a.jpg",
            "https://user:pass@93.184.216.34/a.jpg",
            "https://93.184.216.34:8443/a.jpg",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    vd.validate_public_https_url(url)

        self.assertEqual(
            vd.validate_public_https_url("https://93.184.216.34/photo.jpg"),
            "https://93.184.216.34/photo.jpg",
        )


class TestTier1Providers(unittest.TestCase):
    def test_wikimedia_parses_and_filters_non_bitmap(self) -> None:
        payload = {
            "query": {
                "pages": {
                    "1": {
                        "title": "File:Old_Hourglass.jpg",
                        "imageinfo": [{
                            "mime": "image/jpeg",
                            "url": "https://upload.wikimedia.org/commons/a/a1/Old_Hourglass.jpg",
                            "thumburl": "https://upload.wikimedia.org/commons/thumb/a/a1/Old_Hourglass.jpg/1280px-Old_Hourglass.jpg",
                            "width": 2400,
                            "height": 3200,
                            "thumbwidth": 1280,
                            "thumbheight": 1706,
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Old_Hourglass.jpg",
                            "extmetadata": {
                                "LicenseShortName": {"value": "Public domain"},
                                "LicenseUrl": {"value": "https://creativecommons.org/publicdomain/mark/1.0/"},
                                "Artist": {"value": "<a href='x'>Historic Archive</a>"},
                            },
                        }],
                    },
                    "2": {
                        "title": "File:Diagram.svg",
                        "imageinfo": [{
                            "mime": "image/svg+xml",
                            "url": "https://upload.wikimedia.org/commons/b/b2/Diagram.svg",
                            "width": 1000,
                            "height": 1000,
                            "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                        }],
                    },
                    "3": {
                        "title": "File:Scan.pdf",
                        "imageinfo": [{
                            "mime": "application/pdf",
                            "url": "https://upload.wikimedia.org/commons/c/c3/Scan.pdf",
                            "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                        }],
                    },
                }
            }
        }
        with patch.object(vd, "_http_get_json", return_value=payload):
            items = vd.WikimediaCommonsProvider().search("hourglass")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].license_name, "Public domain")
        self.assertEqual(items[0].attribution, "Historic Archive")
        self.assertEqual(items[0].width, 1280)
        self.assertEqual(items[0].height, 1706)
        self.assertEqual(items[0].title, "Old_Hourglass.jpg")

    def test_openverse_normalizes_and_handles_429(self) -> None:
        payload = {
            "results": [{
                "url": "https://upload.wikimedia.org/ok.jpg",
                "thumbnail": "https://api.openverse.org/thumb.jpg",
                "license": "by-sa",
                "license_version": "4.0",
                "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
                "creator": "Alice",
                "width": 1200,
                "height": 1600,
                "title": "Morning coffee",
                "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:Ok.jpg",
                "tags": [{"name": "coffee"}, {"name": "steam"}],
            }]
        }
        with patch.object(vd, "_http_get_json", return_value=payload):
            items = vd.OpenverseProvider().search("coffee")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].license_name, "CC BY-SA 4.0")
        self.assertEqual(items[0].tags, ("coffee", "steam"))

        with patch.object(vd, "_http_get_json", side_effect=RuntimeError("HTTP 429")):
            self.assertEqual(vd.OpenverseProvider().search("coffee"), [])

    def test_optional_keyed_providers_activate_only_with_env_keys(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            names = [p.name for p in vd.default_stock_providers()]
            self.assertEqual(names, ["wikimedia", "openverse"])

        env = {
            "PEXELS_API_KEY": "px-key",
            "UNSPLASH_ACCESS_KEY": "un-key",
            "PIXABAY_API_KEY": "pb-key",
        }
        with patch.dict(os.environ, env, clear=True):
            names = [p.name for p in vd.default_stock_providers()]
            self.assertEqual(names, ["pexels", "unsplash", "pixabay", "wikimedia", "openverse"])

        with patch.object(
            vd,
            "_http_get_json",
            return_value={
                "photos": [{
                    "src": {"large2x": "https://images.pexels.com/p1.jpg", "medium": "https://images.pexels.com/m1.jpg"},
                    "photographer": "Bob",
                    "width": 1200,
                    "height": 1800,
                    "alt": "Coffee cup",
                    "url": "https://www.pexels.com/photo/1/",
                }]
            },
        ):
            res = vd.PexelsProvider(api_key="px-key").search("coffee")
        self.assertEqual(res[0].license_name, "Pexels License")
        self.assertEqual(res[0].attribution, "Bob via Pexels")

        with patch.object(
            vd,
            "_http_get_json",
            return_value={
                "results": [{
                    "urls": {"regular": "https://images.unsplash.com/u1.jpg", "small": "https://images.unsplash.com/s1.jpg"},
                    "user": {"name": "Clara"},
                    "width": 1080,
                    "height": 1620,
                    "alt_description": "Quiet window",
                    "links": {"html": "https://unsplash.com/photos/1"},
                    "tags": [{"title": "window"}],
                }]
            },
        ):
            res_u = vd.UnsplashProvider(access_key="un-key").search("window")
        self.assertEqual(res_u[0].license_name, "Unsplash License")
        self.assertEqual(res_u[0].tags, ("window",))

        with patch.object(
            vd,
            "_http_get_json",
            return_value={
                "hits": [{
                    "largeImageURL": "https://cdn.pixabay.com/photo/x.jpg",
                    "webformatURL": "https://cdn.pixabay.com/photo/x_sm.jpg",
                    "user": "Dev",
                    "imageWidth": 1280,
                    "imageHeight": 1920,
                    "tags": "clock, antique",
                    "pageURL": "https://pixabay.com/photos/1/",
                }]
            },
        ):
            res_p = vd.PixabayProvider(api_key="pb-key").search("clock")
        self.assertEqual(res_p[0].license_name, "Pixabay License")
        self.assertEqual(res_p[0].tags, ("clock", "antique"))

    def test_search_tier1_dedupes_interleaves_and_isolates_errors(self) -> None:
        shared_url = "https://images.pexels.com/photos/shared.jpg"
        p1 = _FakeProvider("p1", [_candidate(url=shared_url), _candidate(url="https://images.pexels.com/photos/a2.jpg")])
        p2 = _FakeProvider("p2", [_candidate(url=shared_url + "#frag"), _candidate(url="https://upload.wikimedia.org/b2.jpg")])
        p_err = _FakeProvider("broken", RuntimeError("boom"))

        out = vd.search_tier1_candidates(["hourglass"], providers=[p1, p2, p_err], max_per_provider=3)
        urls = [c.url for c in out]
        self.assertEqual(len(urls), 3)
        self.assertEqual(urls[0], shared_url)
        self.assertIn("https://upload.wikimedia.org/b2.jpg", urls)
        self.assertIn("https://images.pexels.com/photos/a2.jpg", urls)


class TestTier2RiskGate(unittest.TestCase):
    def setUp(self) -> None:
        self.intent = vd.VisualBeatIntent(
            beat_id="b_gate",
            spoken_text="Delaying hurts momentum.",
            concept="delay",
            visual_role="metaphor",
        )

    def test_license_whitelist_allows_safe_licenses(self) -> None:
        allowed = [
            "CC0",
            "Public domain",
            "PDM",
            "Pexels License",
            "Unsplash License",
            "Pixabay License",
            "CC BY",
            "CC BY 2.0",
            "CC BY 3.0",
            "CC BY 4.0",
            "CC-BY-4.0",
            "CC BY-SA 3.0",
            "CC BY-SA 4.0",
        ]
        for lic in allowed:
            with self.subTest(license=lic):
                res = vd.evaluate_candidate_risk(_candidate(license_name=lic), self.intent)
                self.assertTrue(res.passed, f"Expected {lic!r} to pass, got {res}")
                self.assertTrue(res.license_ok)

    def test_license_whitelist_rejects_unsafe_licenses(self) -> None:
        denied = [
            "CC BY-NC 4.0",
            "CC-BY-NC-SA 4.0",
            "CC BY-ND 4.0",
            "CC BY-NC-ND 3.0",
            "non-commercial use",
            "Editorial Use Only",
            "All Rights Reserved",
            "fair use",
            "copyrighted",
            "",
            "unknown",
            "Custom Proprietary License",
        ]
        for lic in denied:
            with self.subTest(license=lic):
                res = vd.evaluate_candidate_risk(_candidate(license_name=lic), self.intent)
                self.assertFalse(res.passed, f"Expected {lic!r} to fail")
                self.assertFalse(res.license_ok)

    def test_agency_domain_blocklist(self) -> None:
        blocked = [
            "https://media.gettyimages.com/id/123.jpg",
            "https://www.shutterstock.com/image-photo/123.jpg",
            "https://c8.alamy.com/comp/ABC.jpg",
            "https://media.istockphoto.com/id/123.jpg",
            "https://stock.adobe.com/images/123.jpg",
            "https://thumbs.dreamstime.com/z/123.jpg",
            "https://previews.123rf.com/images/123.jpg",
            "https://st.depositphotos.com/1/123.jpg",
            "https://www.apimages.com/photo/123.jpg",
            "https://pictures.reuters.com/doc/123.jpg",
            "https://cdn.corbis.com/123.jpg",
            "https://media.wireimage.com/123.jpg",
            "https://static.vecteezy.com/system/123.jpg",
            "https://img.freepik.com/free-photo/123.jpg",
        ]
        for bad_url in blocked:
            with self.subTest(url=bad_url):
                cand = _candidate(url=bad_url, preview_url=bad_url, source_page_url=bad_url)
                res = vd.evaluate_candidate_risk(cand, self.intent)
                self.assertFalse(res.passed)
                self.assertFalse(res.domain_ok)
                self.assertTrue(any(f.startswith("blocked_agency:") for f in res.risk_flags))

    def test_resolution_aspect_and_magic_byte_checks(self) -> None:
        # Tiny metadata thumbnail rejected
        tiny = _candidate(width=400, height=300)
        res_tiny = vd.evaluate_candidate_risk(tiny, self.intent)
        self.assertFalse(res_tiny.passed)
        self.assertIn("low_resolution", res_tiny.risk_flags)

        # Extreme aspect ratio rejected
        banner = _candidate(width=2400, height=500)
        res_banner = vd.evaluate_candidate_risk(banner, self.intent)
        self.assertFalse(res_banner.passed)
        self.assertIn("extreme_aspect_ratio", res_banner.risk_flags)

        with tempfile.TemporaryDirectory() as td:
            # Bad magic bytes pretending to be JPEG
            fake_jpg = Path(td) / "fake.jpg"
            fake_jpg.write_bytes(b"<html><body>not an image</body></html>")
            res_bad = vd.evaluate_candidate_risk(_candidate(), self.intent, local_image_path=fake_jpg)
            self.assertFalse(res_bad.passed)
            self.assertIn("bad_magic_bytes", res_bad.risk_flags)

            # Valid magic bytes but tiny actual pixels (lies in metadata!)
            tiny_png = Path(td) / "tiny.png"
            tiny_png.write_bytes(_make_png(300, 300))
            res_small = vd.evaluate_candidate_risk(_candidate(width=1920, height=1080), self.intent, local_image_path=tiny_png)
            self.assertFalse(res_small.passed)
            self.assertIn("low_resolution", res_small.risk_flags)

            # Valid PNG passes
            good_png = Path(td) / "good.png"
            good_png.write_bytes(_make_png(768, 1344))
            res_ok = vd.evaluate_candidate_risk(_candidate(), self.intent, local_image_path=good_png)
            self.assertTrue(res_ok.passed)

            # Oversized (>12 MB) rejected
            huge = Path(td) / "huge.png"
            huge.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"\x00" * (vd.MAX_IMAGE_BYTES + 1)))
            res_huge = vd.evaluate_candidate_risk(_candidate(), self.intent, local_image_path=huge)
            self.assertFalse(res_huge.passed)
            self.assertIn("file_too_large", res_huge.risk_flags)

    def test_vlm_judge_factories_parse_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = Path(td) / "cand.png"
            img_path.write_bytes(_make_png(768, 1344))
            cand = _candidate()

            ollama_resp = {
                "message": {
                    "content": json.dumps({
                        "score": 8.4,
                        "watermarked": False,
                        "focal_xy": [0.42, 0.38],
                        "passed": True,
                        "reason": "clean vertical frame",
                    })
                }
            }
            with patch.object(vd, "_http_post_json", return_value=ollama_resp):
                judge = vd.make_ollama_vlm_judge(base_url="http://127.0.0.1:11434", model="qwen3-vl:8b")
                verdict = judge(img_path, self.intent, cand)
            self.assertEqual(verdict["score"], 8.4)
            self.assertFalse(verdict["watermarked"])

            or_resp = {
                "choices": [{
                    "message": {
                        "content": '```json\n{"score": 2.0, "watermarked": true, "reason": "tiled logo"}\n```'
                    }
                }]
            }
            with patch.object(vd, "_http_post_json", return_value=or_resp):
                judge_or = vd.make_openrouter_vlm_judge(api_key="test-key")
                verdict_or = judge_or(img_path, self.intent, cand)
            self.assertTrue(verdict_or["watermarked"])


class TestTier3AndOrchestrator(unittest.TestCase):
    def test_vlm_watermark_rejection_triggers_tier3_editorial_cutout(self) -> None:
        intent = vd.VisualBeatIntent(
            beat_id="cutout_delay",
            spoken_text="You keep delaying the decision.",
            concept="delay",
            visual_role="editorial_cutout",
            art_direction_preset="minimal_editorial",
        )
        stock_cand = _candidate(url="https://upload.wikimedia.org/commons/a/hourglass.png", provider="wikimedia", license_name="CC0")
        provider = _FakeProvider("wikimedia", [stock_cand])
        seen_prompts: list[str] = []

        def _fake_download(cand: vd.AssetCandidate, dest: Path) -> Path:
            dest.write_bytes(_make_png(800, 1200))
            return dest

        def _watermarked_vlm(path: Path, it: vd.VisualBeatIntent, cand: vd.AssetCandidate) -> dict:
            return {"score": 3.0, "watermarked": True, "focal_xy": [0.5, 0.5], "reason": "diagonal stock text"}

        def _fake_ai(prompt: str, it: vd.VisualBeatIntent) -> bytes:
            seen_prompts.append(prompt)
            return _make_png(1024, 1024)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "sourced"
            manifest = vd.source_visuals_for_beats(
                [intent],
                out_dir,
                providers=[provider],
                download_fn=_fake_download,
                vlm_judge_fn=_watermarked_vlm,
                image_gen_fn=_fake_ai,
            )

            self.assertEqual(manifest["summary"]["sourced_ai"], 1)
            self.assertEqual(manifest["summary"]["sourced_stock"], 0)
            self.assertEqual(len(seen_prompts), 1)
            self.assertIn("monochrome vintage engraving etching", seen_prompts[0].lower())
            self.assertIn("#ffffff", seen_prompts[0].lower())

            asset_ref = manifest["assets"]["cutout_delay"]
            self.assertEqual(asset_ref["cutout_mode"], "edge_flood_etching")
            self.assertEqual(asset_ref["kind"], "etching")
            self.assertEqual(asset_ref["license"], "generated")

            # Verify winning asset + manifest persisted, temp dir wiped
            self.assertTrue((out_dir / asset_ref["path"]).is_file())
            self.assertTrue((out_dir / "visual_manifest.json").is_file())
            self.assertFalse((out_dir / ".tmp_candidates").exists())
            saved_manifest = json.loads((out_dir / "visual_manifest.json").read_text(encoding="utf-8"))
            rejected = saved_manifest["results"][0]["rejected_candidates"]
            self.assertTrue(any("vlm_watermarked" in r["risk_flags"] for r in rejected))

            # Validate asset_ref_dict passes unified_edit.schema.timeline_from_dict()
            tl_dict = {
                "version": "1.0",
                "title": "Visual Director Cutout Check",
                "width": 1080,
                "height": 1920,
                "fps": 30,
                "duration": 4.0,
                "art_direction": {"preset": "minimal_editorial"},
                "assets": {"cutout_delay": asset_ref},
                "scenes": [{
                    "id": "s1",
                    "primitive": "editorial_cutout",
                    "start": 0.0,
                    "end": 4.0,
                    "params": {"surface": "primary", "asset_id": "cutout_delay", "hero": "Delay."},
                }],
            }
            tl = timeline_from_dict(tl_dict)
            self.assertEqual(validate_timeline(tl), [])
            self.assertEqual(tl.assets["cutout_delay"].cutout_mode, "edge_flood_etching")

    def test_stock_win_temp_cleanup_dedupe_cap_and_keep_speaker(self) -> None:
        b1 = vd.VisualBeatIntent(beat_id="beat_1", spoken_text="Coffee beans", concept="coffee", visual_role="real_world")
        b2 = vd.VisualBeatIntent(beat_id="beat_2", spoken_text="Focus", concept="focus", visual_role="metaphor", allow_ai_fallback=False)
        b3 = vd.VisualBeatIntent(beat_id="beat_3", spoken_text="Growth", concept="growth", visual_role="metaphor")

        bad_cand = _candidate(url="https://upload.wikimedia.org/bad.png", license_name="CC BY-NC 4.0", provider="wikimedia")
        tiny_cand = _candidate(url="https://upload.wikimedia.org/tiny.png", license_name="CC0", provider="wikimedia", width=1200, height=1600)
        good_cand = _candidate(url="https://upload.wikimedia.org/good.png", license_name="CC0", provider="wikimedia", width=1080, height=1920)
        provider = _FakeProvider("wikimedia", [bad_cand, tiny_cand, good_cand])

        def _fake_download(cand: vd.AssetCandidate, dest: Path) -> Path:
            if "tiny" in cand.url:
                dest.write_bytes(_make_png(200, 200))
            else:
                dest.write_bytes(_make_png(768, 1344))
            return dest

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            with patch.dict(os.environ, {"RELATIV_EDIT_OFFLINE": "1"}, clear=False):
                manifest = vd.source_visuals_for_beats(
                    [b1, b2, b3],
                    out_dir,
                    max_inserts=2,
                    max_workers=1,
                    providers=[provider],
                    download_fn=_fake_download,
                    vlm_judge_fn=lambda p, it, c: {"score": 8.2, "watermarked": False, "focal_xy": [0.4, 0.3]},
                )

            # b1 wins stock; b2 cannot reuse b1's winning URL and has allow_ai_fallback=False -> keep_speaker; b3 capped -> keep_speaker
            self.assertEqual(manifest["summary"]["sourced_stock"], 1)
            self.assertEqual(manifest["summary"]["sourced_ai"], 0)
            self.assertEqual(manifest["summary"]["keep_speaker"], 2)

            r_by_id = {r["beat_id"]: r for r in manifest["results"]}
            self.assertEqual(r_by_id["beat_1"]["status"], "sourced_stock")
            self.assertEqual(tuple(r_by_id["beat_1"]["focal_xy"]), (0.4, 0.3))
            disk_manifest = json.loads((out_dir / "visual_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(disk_manifest["results"][0]["focal_xy"], [0.4, 0.3])
            self.assertEqual(r_by_id["beat_2"]["status"], "keep_speaker")
            self.assertEqual(r_by_id["beat_3"]["status"], "keep_speaker")
            self.assertEqual(r_by_id["beat_3"]["rejected_candidates"][0]["stage"], "cap")

            # Confirm NO rejected candidate temp files linger in out_dir
            files = sorted(p.name for p in out_dir.iterdir())
            self.assertEqual(files, ["beat_1.png", "visual_manifest.json"])

            # Validate stock asset_ref_dict against UnifiedTimeline schema
            stock_ref = manifest["assets"]["beat_1"]
            tl = timeline_from_dict({
                "version": "1.0",
                "title": "Stock B-Roll Check",
                "width": 1080,
                "height": 1920,
                "fps": 30,
                "duration": 5.0,
                "art_direction": {"preset": "warm_documentary"},
                "assets": {"beat_1": stock_ref},
                "scenes": [{
                    "id": "s1",
                    "primitive": "full_bleed_broll",
                    "start": 0.0,
                    "end": 5.0,
                    "params": {"asset_id": "beat_1", "motion": "ken_burns_in", "grade": "warm"},
                }],
            })
            self.assertEqual(validate_timeline(tl), [])

    def test_parallel_beats_never_claim_duplicate_url(self) -> None:
        b1 = vd.VisualBeatIntent(beat_id="p1", spoken_text="Coffee", concept="coffee", allow_ai_fallback=False)
        b2 = vd.VisualBeatIntent(beat_id="p2", spoken_text="Roast", concept="coffee", allow_ai_fallback=False)
        only = _candidate(url="https://upload.wikimedia.org/single.png", license_name="CC0", provider="wikimedia")
        provider = _FakeProvider("wikimedia", [only])

        def _dl(cand: vd.AssetCandidate, dest: Path) -> Path:
            dest.write_bytes(_make_png(768, 1344))
            return dest

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "parallel_out"
            manifest = vd.source_visuals_for_beats(
                [b1, b2],
                out_dir,
                max_inserts=2,
                max_workers=2,
                providers=[provider],
                download_fn=_dl,
            )
            self.assertEqual(manifest["summary"]["sourced_stock"], 1)
            self.assertEqual(manifest["summary"]["keep_speaker"], 1)
            self.assertFalse((out_dir / ".tmp_candidates").exists())
            files = sorted(p.name for p in out_dir.iterdir())
            self.assertEqual(len(files), 2)
            self.assertIn("visual_manifest.json", files)

    def test_tier3_openrouter_and_offline_degradation(self) -> None:
        intent = vd.VisualBeatIntent(
            beat_id="ai_b1",
            spoken_text="Momentum builds.",
            concept="compounding growth",
            visual_role="metaphor",
        )
        with tempfile.TemporaryDirectory() as td:
            # Missing API key degrades cleanly to None
            with patch.dict(os.environ, {}, clear=True):
                self.assertIsNone(vd.generate_tier3_ai_asset(intent, Path(td) / "a.png"))

            # RELATIV_EDIT_OFFLINE=1 degrades cleanly to None even if key exists
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-test", "RELATIV_EDIT_OFFLINE": "1"}, clear=True):
                self.assertIsNone(vd.generate_tier3_ai_asset(intent, Path(td) / "b.png"))

            # Valid OpenRouter b64_json response writes file cleanly
            raw_png = _make_png(768, 1344)
            fake_resp = {"data": [{"b64_json": base64.b64encode(raw_png).decode("ascii")}]}
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-test"}, clear=True):
                with patch.object(vd, "_http_post_json", return_value=fake_resp):
                    res = vd.generate_tier3_ai_asset(intent, Path(td) / "c.png")
            self.assertIsNotNone(res)
            assert res is not None
            self.assertEqual(res["provider"], "openrouter")
            self.assertEqual(res["model"], vd.DEFAULT_AI_MODEL)
            self.assertTrue(Path(res["path"]).is_file())

    def test_cli_entrypoint_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            beats_file = Path(td) / "beats.json"
            out_dir = Path(td) / "cli_out"
            beats_file.write_text(
                json.dumps([{
                    "beat_id": "../escape_test",
                    "spoken_text": "Time slips away.",
                    "concept": "delay",
                    "visual_role": "metaphor",
                }]),
                encoding="utf-8",
            )
            with patch.object(vd, "default_stock_providers", return_value=[]):
                rc = vd.main(["--beats", str(beats_file), "--out-dir", str(out_dir), "--no-ai-fallback"])
            self.assertEqual(rc, 0)
            manifest = json.loads((out_dir / "visual_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["summary"]["keep_speaker"], 1)


if __name__ == "__main__":
    unittest.main()
