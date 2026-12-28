import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const bundled = await build({
  entryPoints: [path.join(rootDir, "src", "edit-math.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
const m = await import(modUrl);

test("panelsForSegment lays out single_face, stack_2, and stack_n+scene cleanly", () => {
  const single = m.panelsForSegment({ t0: 0, t1: 5, type: "single_face", crops: [] });
  assert.equal(single.length, 1);
  assert.equal(single[0].width, 1080);
  assert.equal(single[0].height, 1920);

  const stack2 = m.panelsForSegment({ t0: 0, t1: 5, type: "stack_2", crops: [] });
  assert.equal(stack2.length, 2);
  assert.equal(stack2[0].height, 960);
  assert.equal(stack2[1].y, 960);

  const crops9 = Array.from({ length: 9 }, (_, i) => ({
    track_id: i,
    keyframes: [{ t: 0, x: 0, y: 0, w: 0.3, h: 0.3 }],
  }));
  const stackN = m.panelsForSegment({
    t0: 0,
    t1: 5,
    type: "stack_n",
    crops: crops9,
    scene: { panel: "fit", position: "top", height_frac: 0.3 },
  });
  assert.equal(stackN.length, 10);
  assert.equal(stackN[9].fullFrame, true);
  assert.equal(stackN[9].y, 0);
});

test("evaluateStageFx shake is deterministic for same seed and zoom peaks at punch", () => {
  const fx = [{ t: 1.0, type: "shake", intensity: 0.8, dur: 0.4, seed: 42 }];
  const a = m.evaluateStageFx(fx, 1.15);
  const b = m.evaluateStageFx(fx, 1.15);
  assert.deepEqual(a, b);
  assert.notEqual(a.x, 0);

  const zoom = [{ t: 2.0, type: "punch_zoom", intensity: 1.0, dur: 0.4 }];
  const peak = m.evaluateStageFx(zoom, 2.14);
  assert.ok(Math.abs(peak.scale - 1.16) < 0.005);
  assert.equal(m.evaluateStageFx(zoom, 0.5).scale, 1);
});

test("resolveCutaways clamps valid ranges to document duration and drops tiny snippets", () => {
  const doc = {
    clip_id: "c1",
    duration: 10,
    layout_segments: [],
    meta: {
      style_overrides: {
        broll_cutaways: [
          { src: "/tmp/b1.mp4", t0: -1, t1: 3, mode: "fullscreen" },
          { src: "/tmp/too_short.mp4", t0: 4, t1: 4.1 },
          { src: "/tmp/b2.mp4", t0: 8, t1: 12, mode: "pip" },
        ],
      },
    },
  };
  const resolved = m.resolveCutaways(doc);
  assert.equal(resolved.length, 2);
  assert.equal(resolved[0].t0, 0);
  assert.equal(resolved[0].t1, 3);
  assert.equal(resolved[1].t0, 8);
  assert.equal(resolved[1].t1, 10);
});

test("effectiveLayersForDocument suppresses baked layers without hiding non-baked ones", () => {
  const docArr = {
    clip_id: "c_baked",
    duration: 5,
    layout_segments: [],
    meta: { baked_layers: ["layout", "captions", "hero", "fx"] },
  };
  assert.equal(m.isLayerBaked(docArr, "captions"), true);
  assert.equal(m.isLayerBaked(docArr, "sfx"), false);
  assert.deepEqual(m.effectiveLayersForDocument(docArr), {
    layout: false,
    captions: false,
    hero: false,
    fx: false,
    sfx: true,
  });

  const docMap = {
    clip_id: "c_map",
    duration: 5,
    layout_segments: [],
    meta: { baked_layers: { captions: true, fx: true } },
  };
  assert.deepEqual(m.effectiveLayersForDocument(docMap, { sfx: false }), {
    layout: true,
    captions: false,
    hero: true,
    fx: false,
    sfx: false,
  });
});

test("platformSafeZonePx matches composer 6%/6%/22% margins (422px bottom inset at 1920h)", () => {
  const zone = m.platformSafeZonePx(1080, 1920);
  assert.deepEqual(zone, {
    left: 65,
    right: 1015,
    top: 115,
    bottom: 1498,
    width: 950,
    height: 1383,
    bottomInset: 422,
  });
  assert.equal(m.CAPTION_TOP_PX, 115);
  assert.equal(m.CAPTION_SIDE_PX, 65);
  assert.equal(m.CAPTION_BOTTOM_PX, 422);

  const norm = m.platformSafeAreaRect(1080, 1920);
  assert.ok(Math.abs(norm.x - 65 / 1080) < 1e-6);
  assert.ok(Math.abs(norm.y - 115 / 1920) < 1e-6);
  assert.ok(Math.abs(norm.w - 950 / 1080) < 1e-6);
  assert.ok(Math.abs(norm.h - 1383 / 1920) < 1e-6);
});

test("computeCaptionBox clamps full caption box inside safe area and clears mouth box", () => {
  const style = m.captionStyleFor({ style: "p1", words: [], emphasis: [], anim: "pop", t0: 0, t1: 2 });
  const caption = {
    t0: 0,
    t1: 2,
    anim: "pop",
    emphasis: [0],
    words: [
      { w: "नमस्ते", t0: 0, t1: 0.5 },
      { w: "Creators", t0: 0.5, t1: 1.0 },
      { w: "Revisions", t0: 1.0, t1: 2.0 },
    ],
  };

  // Attempt to place caption straight over the mouth box at y_pct: 46%
  const mouth = [0.4, 0.44, 0.2, 0.04];
  const box = m.computeCaptionBox({ ...caption, y_pct: 46 }, style, 1080, 1920, { mouthBox: mouth });
  const zone = m.platformSafeZonePx(1080, 1920);

  assert.ok(box.px.left >= zone.left);
  assert.ok(box.px.left + box.px.width <= zone.right);
  assert.ok(box.px.top >= zone.top);
  assert.ok(box.px.top + box.px.height <= zone.bottom);
  assert.equal(box.shiftedForMouth, true);

  // Verify no overlap with mouth box
  const [bx, by, bw, bh] = box.normalized;
  const overlapsMouth =
    bx < mouth[0] + mouth[2] &&
    mouth[0] < bx + bw &&
    by < mouth[1] + mouth[3] &&
    mouth[1] < by + bh;
  assert.equal(overlapsMouth, false);

  // Attempt y_pct: 99% (TikTok UI zone) -> must clamp cleanly above bottom=1498
  const clamped = m.computeCaptionBox({ ...caption, y_pct: 99 }, style, 1080, 1920);
  assert.ok(clamped.px.top + clamped.px.height <= zone.bottom);
  assert.equal(clamped.clampedForSafeArea, true);
});

test("matteCovering requires enabled, accepted QC, and full-span coverage", () => {
  const doc = {
    clip_id: "m1",
    duration: 10,
    layout_segments: [],
    matte_ranges: [
      { t0: 1, t1: 5, enabled: true, cutout_path: "cut.webm", qc: { accepted: true } },
      { t0: 5, t1: 9, enabled: true, cutout_path: "unacc.webm", qc: { accepted: false } },
      { t0: 0, t1: 10, enabled: false, cutout_path: "off.webm", qc: { accepted: true } },
    ],
  };

  assert.equal(m.matteCovering(doc, 1, 5)?.cutout_path, "cut.webm");
  assert.equal(m.matteCovering(doc, 2, 4)?.cutout_path, "cut.webm");
  // Partial span must fail closed
  assert.equal(m.matteCovering(doc, 0.5, 5), null);
  assert.equal(m.matteCovering(doc, 2, 6), null);
  // Unaccepted QC must fail closed
  assert.equal(m.matteCovering(doc, 5, 9), null);
  // Disabled matte must fail closed
  assert.equal(m.matteCovering(doc, 0, 10), null);
  // Invalid span
  assert.equal(m.matteCovering(doc, 3, 3), null);
});

test("panelsForSegment scales properly for 16:9 canvas dimensions", () => {
  const single = m.panelsForSegment({ t0: 0, t1: 5, type: "single_face", crops: [] }, 1920, 1080);
  assert.equal(single[0].width, 1920);
  assert.equal(single[0].height, 1080);

  const stack2 = m.panelsForSegment({ t0: 0, t1: 5, type: "stack_2", crops: [] }, 1920, 1080);
  assert.equal(stack2[0].height, 540);
  assert.equal(stack2[1].y, 540);
});

test("saved Looks control export layers without overriding explicit Player comparisons", () => {
  for (const look of ["original", "quiet", "illustrated"]) {
    const doc = { meta: { style_overrides: { studio_look: look } } };
    const layers = m.effectiveStudioLayers(doc);
    assert.equal(layers.layout, true);
    assert.equal(layers.captions, look !== "original");
    for (const key of ["graphics", "backdrops", "hero", "fx", "sfx", "broll"]) {
      assert.equal(layers[key], look === "illustrated", key);
    }
    assert.equal(m.effectiveStudioLayers(doc, {}, { graphics: true }).graphics, true);
  }
});

test("director windows map to catalog slots without changing the approved document", () => {
  const doc = {duration: 8, meta: {style_overrides: {director_overlays: [
    {kind: "hook_title", text: "The proof", t0: 0, t1: 2},
    {kind: "stat_callout", text: "32%", subtext: "Growth", t0: 3, t1: 5, anchor: "top"},
    {kind: "beat_callout", text: "Invalid", t0: 7, t1: 6},
  ]}}};
  const before = structuredClone(doc);
  const windows = m.documentGraphics(doc);
  assert.equal(windows.length, 2);
  assert.equal(windows[0].slots.headline, "The proof");
  assert.deepEqual(windows[1].slots, {value: "32%", label: "Growth"});
  assert.equal(windows[1].anchor_override, "top");
  assert.deepEqual(doc, before);
  assert.deepEqual(m.documentGraphics({...doc, graphics: windows}), windows);
});
