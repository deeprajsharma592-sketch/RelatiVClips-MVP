import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

async function bundleModule(entry) {
  const bundled = await build({
    entryPoints: [path.join(rootDir, "src", "templates", entry)],
    bundle: true,
    write: false,
    format: "esm",
    platform: "node",
  });
  const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
  return import(modUrl);
}

const tokens = await bundleModule("tokens.ts");
const videoMode = await bundleModule("video-mode.ts");
const captionMath = await bundleModule("caption-math.ts");

test("Nightfall template resolves full v4 token defaults", () => {
  const d = tokens.resolveMotionDesign({ template: "nightfall" });
  assert.equal(d.template, "nightfall");
  assert.equal(tokens.isNightfallDesign(d), true);
  assert.equal(d.fonts.display, "Inter");
  assert.equal(d.fonts.text, "Inter");
  assert.equal(d.fonts.numeric, "Anton");
  assert.equal(d.fonts.display_file, "Inter-ExtraBold.ttf");
  assert.equal(d.fonts.text_file, "Inter-Bold.ttf");
  assert.equal(d.colors.ink, "#F4F6FF");
  assert.equal(d.colors.paper, "#070B1A");
  assert.equal(d.colors.accent, "#FFC857");
  assert.equal(d.colors.muted, "#8E9AC2");
  assert.equal(d.colors.surface, "#111A36");
  assert.equal(d.colors.on_accent, "#0A0F1F");
  assert.equal(d.colors.accent2, "#6F8BFF");
  assert.equal(d.colors.line, "rgba(255,255,255,0.10)");
  assert.deepEqual(d.type, {
    hero: 104,
    display: 88,
    headline: 68,
    title: 46,
    body: 34,
    caption: 58,
    label: 24,
    overline: 20,
  });
  assert.equal(d.layout.margin_x, 56);
  assert.equal(d.layout.safe_top, 96);
  assert.equal(d.layout.safe_bottom, 230);
  assert.equal(d.layout.caption_center_y_pct, 82);
  assert.deepEqual(d.layout.video_inset, {
    scale: 0.67,
    center_y_pct: 58.5,
    radius: 36,
    border: "rgba(255,255,255,0.10)",
  });
  assert.deepEqual(d.caption, {
    font_size: 58,
    y_pct: 82,
    max_words: 3,
    max_lines: 2,
    plate: true,
    accent: "#FFC857",
  });
  assert.deepEqual(d.grade, {
    brightness: 0.96,
    contrast: 1.13,
    saturate: 1.03,
    vignette: 0.34,
    grain: 0.03,
  });
  assert.deepEqual(d.opening, { flash: true, flash_ms: 120, zoom_from: 1.12, zoom_ms: 520 });
  assert.equal(d.motion.base_ms, 300);
  assert.equal(d.motion.slow_ms, 520);
  assert.equal(d.motion.stagger_ms, 75);
  assert.equal(d.motion.settle_s, 0.6);
  assert.equal(d.motion.exit_ms, 180);
});

test("resolveMotionDesign reads nested + top-level tokens and new keys", () => {
  const d = tokens.resolveMotionDesign({
    template: "nightfall",
    tokens: {
      template: "nightfall",
      fonts: { display: "Inter", text: "Inter", display_file: "Inter-ExtraBold.ttf", text_file: "Inter-Bold.ttf" },
      colors: { accent2: "#7C9BFF", ink: "#FAFBFF" },
      layout: { video_inset: { scale: 0.6, center_y_pct: 55 } },
      caption: { font_size: 60, y_pct: 80, max_words: 2, max_lines: 2 },
      type: { title: 50 },
    },
    colors: { accent: "#FFD166" },
    layout: { video_inset: { radius: 44 } },
    fonts: { numeric: "Inter" },
  });
  assert.equal(d.colors.accent2, "#7C9BFF");
  assert.equal(d.colors.ink, "#FAFBFF");
  assert.equal(d.colors.accent, "#FFD166");
  assert.equal(d.type.title, 50);
  assert.equal(d.layout.video_inset.scale, 0.6);
  assert.equal(d.layout.video_inset.center_y_pct, 55);
  assert.equal(d.layout.video_inset.radius, 44);
  assert.equal(d.layout.video_inset.border, "rgba(255,255,255,0.10)");
  assert.equal(d.caption.font_size, 60);
  assert.equal(d.type.caption, 60);
  assert.equal(d.caption.y_pct, 80);
  assert.equal(d.caption.max_words, 2);
  assert.equal(d.fonts.numeric, "Inter");
});

test("legacy editorial_paper tokens keep their original defaults", () => {
  const d = tokens.resolveMotionDesign({ template: "editorial_paper" });
  assert.equal(tokens.isNightfallDesign(d), false);
  assert.equal(d.colors.paper, "#F7F3EA");
  assert.equal(d.colors.ink, "#101114");
  assert.equal(d.fonts.display, "Anton");
  assert.equal(d.type.hero, 196);
  assert.equal(d.layout.margin_x, 64);
  assert.equal(d.caption.font_size, 76);
  assert.equal(d.caption.y_pct, 78);
  assert.equal(d.caption.max_words, 4);
  assert.equal(d.colors.accent2, "#6F8BFF");
  assert.equal(d.layout.video_inset.scale, 0.67);
});

test("deriveVideoMode supplies sensible defaults when video_mode is missing", () => {
  const derive = videoMode.deriveVideoMode;
  assert.equal(derive({ template: "hook_flash", t0: 0, t1: 3 }), "hidden");
  assert.equal(derive({ template: "hook_flash", t0: 0.2, t1: 3 }), "hidden");
  assert.equal(derive({ template: "hook_flash", t0: 5, t1: 8 }), "inset");
  assert.equal(derive({ template: "hook_flash", t0: 5, t1: 8, anchor: "fullscreen" }), "hidden");
  for (const tpl of [
    "comparison_fullscreen",
    "quote_tagline",
    "end_card_cta",
    "fullscreen_scene",
    "chapter_card",
    "scene_transition",
  ]) {
    assert.equal(derive({ template: tpl, t0: 2, t1: 5 }), "hidden", `${tpl} should be hidden`);
  }
  for (const tpl of [
    "big_number",
    "list_reveal",
    "callout_annotation",
    "identity_plate",
    "progress_rail",
    "brand_sting",
  ]) {
    assert.equal(derive({ template: tpl, t0: 2, t1: 5 }), "inset", `${tpl} should be inset`);
  }
  assert.equal(
    derive({ template: "behind_head", placement: "behind_head", t0: 2, t1: 5 }),
    "behind_head",
  );
  assert.equal(derive({ template: "behind_head", placement: "fullscreen", t0: 2, t1: 5 }), "hidden");
  assert.equal(derive({ template: "caption_kinetic", t0: 0, t1: 5 }), "full");
});

test("cueVideoMode honours explicit video_mode overrides", () => {
  assert.equal(videoMode.cueVideoMode({ template: "hook_flash", t0: 0, t1: 2, video_mode: "inset" }), "inset");
  assert.equal(videoMode.cueVideoMode({ template: "big_number", t0: 2, t1: 4, video_mode: "hidden" }), "hidden");
  assert.equal(videoMode.cueVideoMode({ template: "big_number", t0: 2, t1: 4, video_mode: "FULL" }), "full");
  assert.equal(videoMode.cueVideoMode({ template: "big_number", t0: 2, t1: 4, video_mode: "garbage" }), "inset");
});

test("modeEnvelopeAt cross-fades hidden/inset modes over ~220ms", () => {
  const cues = [
    { template: "hook_flash", t0: 0, t1: 3, video_mode: "hidden" },
    { template: "big_number", t0: 3.6, t1: 6, video_mode: "inset" },
  ];
  assert.equal(videoMode.modeEnvelopeAt(cues, 0).cover, 0);
  assert.ok(Math.abs(videoMode.modeEnvelopeAt(cues, 0.11).cover - 0.5) < 0.001);
  assert.equal(videoMode.modeEnvelopeAt(cues, 0.23).cover, 1);
  assert.equal(videoMode.modeEnvelopeAt(cues, 2.7).cover, 1);
  assert.ok(Math.abs(videoMode.modeEnvelopeAt(cues, 2.89).cover - 0.5) < 0.001);
  assert.equal(videoMode.modeEnvelopeAt(cues, 3.0).cover, 0);
  assert.equal(videoMode.modeEnvelopeAt(cues, 3.6).inset, 0);
  assert.ok(Math.abs(videoMode.modeEnvelopeAt(cues, 3.71).inset - 0.5) < 0.001);
  assert.equal(videoMode.modeEnvelopeAt(cues, 3.83).inset, 1);
  const both = videoMode.modeEnvelopeAt(
    [
      { template: "big_number", t0: 1, t1: 3 },
      { template: "comparison_fullscreen", t0: 1.5, t1: 2.5 },
    ],
    2,
  );
  assert.equal(both.cover, 1);
  assert.equal(both.inset, 1);
});

test("videoStageGeometry scales the master stage to the 58.5% inset target", () => {
  const insetTokens = { scale: 0.67, center_y_pct: 58.5, radius: 36 };
  const full = videoMode.videoStageGeometry({ cover: 0, inset: 0 }, insetTokens, 1080, 1920);
  assert.equal(full.scale, 1);
  assert.equal(full.offsetY, 0);
  assert.equal(full.radiusPx, 0);
  assert.equal(full.opacity, 1);

  const inset = videoMode.videoStageGeometry({ cover: 0, inset: 1 }, insetTokens, 1080, 1920);
  assert.ok(Math.abs(inset.scale - 0.67) < 1e-9);
  assert.ok(Math.abs(inset.offsetY - 163.2) < 1e-6);
  assert.ok(Math.abs(inset.radiusPx - 36 / 0.67) < 1e-6);
  assert.ok(Math.abs(inset.borderPx - 1 / 0.67) < 1e-6);
  assert.equal(inset.opacity, 1);
  assert.equal(inset.hidden, false);

  const hidden = videoMode.videoStageGeometry({ cover: 1, inset: 0 }, insetTokens, 1080, 1920);
  assert.equal(hidden.opacity, 0);
  assert.equal(hidden.hidden, true);

  const half = videoMode.videoStageGeometry({ cover: 0.5, inset: 0.5 }, insetTokens, 1080, 1920);
  assert.equal(half.opacity, 0.5);
  assert.ok(Math.abs(half.scale - 0.835) < 1e-9);
  assert.ok(Math.abs(half.radiusPx - 18 / 0.835) < 1e-6);
});

test("splitCaptionChunks groups words into contiguous 2–3 word chunks", () => {
  const words = Array.from({ length: 7 }, (_, i) => ({
    w: `w${i}`,
    t0: 1 + i * 0.3,
    t1: 1.3 + i * 0.3,
  }));
  const chunks = captionMath.splitCaptionChunks(words, 3, 1, 3.1);
  assert.deepEqual(chunks.map((c) => c.words.length), [3, 3, 1]);
  assert.deepEqual(chunks[1].indices, [3, 4, 5]);
  assert.equal(chunks[0].start, 1);
  assert.equal(chunks[2].end, 3.1);
  assert.equal(chunks[0].end, chunks[1].start);
  assert.equal(chunks[1].end, chunks[2].start);

  assert.equal(captionMath.activeCaptionChunk(chunks, 1.1).words[0].w, "w0");
  assert.equal(captionMath.activeCaptionChunk(chunks, 2.5).words[0].w, "w3");
  assert.equal(captionMath.activeCaptionChunk(chunks, 3.05).words[0].w, "w6");
  assert.equal(captionMath.splitCaptionChunks([], 3).length, 0);
});
