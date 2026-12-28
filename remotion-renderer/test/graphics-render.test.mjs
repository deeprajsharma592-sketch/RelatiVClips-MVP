import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const gateBundled = await build({
  entryPoints: [path.join(rootDir, "src", "graphics", "renderers", "gate.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const motionBundled = await build({
  entryPoints: [path.join(rootDir, "src", "graphics", "renderers", "motion.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const gate = await import(
  `data:text/javascript;base64,${Buffer.from(gateBundled.outputFiles[0].text).toString("base64")}`
);
const motion = await import(
  `data:text/javascript;base64,${Buffer.from(motionBundled.outputFiles[0].text).toString("base64")}`
);
const renderers = { ...gate, ...motion };

const catalogBundled = await build({
  entryPoints: [path.join(rootDir, "src", "graphics", "index.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const catalog = await import(
  `data:text/javascript;base64,${Buffer.from(catalogBundled.outputFiles[0].text).toString("base64")}`
);

test("every registered overlay and backdrop has a renderer entry", () => {
  assert.equal(renderers.RENDERABLE_OVERLAY_IDS.length, 15);
  assert.equal(renderers.RENDERABLE_BACKDROP_IDS.length, 6);
  assert.deepEqual(
    [...renderers.RENDERABLE_OVERLAY_IDS].sort(),
    catalog.CATALOG.map((g) => g.id).sort(),
  );
  assert.deepEqual(
    [...renderers.RENDERABLE_BACKDROP_IDS].sort(),
    catalog.BACKDROPS.map((b) => b.id).sort(),
  );
});

test("resolveListRevealStates triggers strictly at anchor frames [60, 100, 150]", () => {
  const listSpec = catalog.graphicById("gfx_list_reveal");
  const anchors = [{ frame: 60 }, { frame: 100 }, { frame: 150 }];

  const at59 = renderers.resolveListRevealStates(3, 59, 30, 60, listSpec.motion, anchors);
  assert.deepEqual(
    at59.map((r) => r.visible),
    [false, false, false],
  );

  const at60 = renderers.resolveListRevealStates(3, 60, 30, 60, listSpec.motion, anchors);
  assert.deepEqual(
    at60.map((r) => r.visible),
    [true, false, false],
  );
  assert.equal(at60[0].active, true);
  assert.ok(at60[0].opacity > 0.2, `frame 60 should be visibly entering, got opacity=${at60[0].opacity}`);

  const at100 = renderers.resolveListRevealStates(3, 100, 30, 60, listSpec.motion, anchors);
  assert.deepEqual(
    at100.map((r) => r.visible),
    [true, true, false],
  );
  assert.equal(at100[1].active, true);
  assert.ok(at100[1].opacity > 0.2, `frame 100 should be visibly entering, got opacity=${at100[1].opacity}`);

  const at150 = renderers.resolveListRevealStates(3, 150, 30, 60, listSpec.motion, anchors);
  assert.deepEqual(
    at150.map((r) => r.visible),
    [true, true, true],
  );
  assert.equal(at150[2].active, true);
  assert.ok(at150[2].opacity > 0.2, `frame 150 should be visibly entering, got opacity=${at150[2].opacity}`);

  // Low-motion collapses spatial offset to zero while keeping reveal frame exact
  const lowAt60 = renderers.resolveListRevealStates(3, 60, 30, 60, listSpec.motion, anchors, true);
  assert.equal(lowAt60[0].visible, true);
  assert.equal(lowAt60[0].x, 0);
  assert.equal(lowAt60[0].y, 0);
});

test("formatCountUpStat preserves prefixes, decimals, commas, suffixes and never fabricates numbers", () => {
  assert.equal(renderers.formatCountUpStat("92%", 0), "0%");
  assert.equal(renderers.formatCountUpStat("92%", 0.5), "46%");
  assert.equal(renderers.formatCountUpStat("92%", 1), "92%");
  assert.equal(renderers.formatCountUpStat("$4.2M", 0.5), "$2.1M");
  assert.equal(renderers.formatCountUpStat("1,200+", 1), "1,200+");
  assert.equal(renderers.formatCountUpStat("TBD", 0.5), "TBD");
});

test("resolveBackdropGate enforces whole-span accepted matte and playable matte URL", () => {
  const backdrop = {
    id: "bd-1",
    spec_id: "bd_word_behind",
    kind: "backdrop",
    t0: 2,
    t1: 5,
    slots: { word: "FOCUS" },
  };
  const docFull = {
    clip_id: "b1",
    duration: 10,
    layout_segments: [],
    matte_ranges: [
      { t0: 1.5, t1: 5.5, enabled: true, cutout_path: "cut.webm", qc: { accepted: true } },
    ],
  };
  const docPartial = {
    clip_id: "b2",
    duration: 10,
    layout_segments: [],
    matte_ranges: [
      { t0: 2, t1: 4.5, enabled: true, cutout_path: "cut.webm", qc: { accepted: true } },
    ],
  };

  assert.ok(renderers.resolveBackdropGate(backdrop, docFull, { "cut.webm": "http://x/cut.webm" }));
  assert.equal(renderers.resolveBackdropGate(backdrop, docFull, {}), null);
  assert.equal(renderers.resolveBackdropGate(backdrop, docPartial, { "cut.webm": "http://x/cut.webm" }), null);
});

test("resolveOverlayPlacement blocks placement when mouth box overlaps every anchor", () => {
  const hugeFaceGraphic = {
    id: "stat-blocked",
    spec_id: "gfx_kinetic_stat",
    kind: "overlay",
    t0: 0,
    t1: 3,
    slots: { value: "92%" },
  };
  // Full-height mouth box covering top, center, and bottom anchors
  const result = renderers.resolveOverlayPlacement(
    hugeFaceGraphic,
    1080,
    1920,
    [0.1, 0.05, 0.8, 0.9],
    [0.1, 0.05, 0.8, 0.85],
  );
  assert.equal(result, null);
});

test("backdrop gate matches all canonical cases.json multi-range, face, and hand-occlusion vectors", () => {
  const cases = JSON.parse(
    readFileSync(path.resolve(rootDir, "..", "tests", "fixtures", "relativ-edit", "cases.json"), "utf8"),
  );
  const { frames, cases: vectors } = cases.backdrop;
  for (const vec of vectors) {
    assert.equal(
      renderers.isBackdropFrameAllowed({
        frames,
        accepted: vec.accepted,
        faces: vec.faces,
        hand: vec.hand,
      }),
      vec.allow,
      `unexpected gate result for ${JSON.stringify(vec)}`,
    );
  }

  // Contiguous multi-range accepted matte passes resolveBackdropGate; 2 faces or hand occlusion block it.
  const bd = {
    id: "bd-union",
    spec_id: "bd_word_behind",
    kind: "backdrop",
    t0: 2.0,
    t1: 6.0,
    slots: { word: "FOCUS" },
  };
  const urls = { "a.webm": "http://x/a.webm", "b.webm": "http://x/b.webm" };
  const docUnion = {
    clip_id: "u1",
    duration: 10,
    layout_segments: [],
    matte_ranges: [
      { t0: 2.0, t1: 3.3333, enabled: true, cutout_path: "a.webm", qc: { accepted: true, face_count: 1 } },
      { t0: 3.3333, t1: 6.0, enabled: true, cutout_path: "b.webm", qc: { accepted: true, face_count: 1 } },
    ],
  };
  const gated = renderers.resolveBackdropGate(bd, docUnion, urls);
  assert.ok(gated);
  assert.equal(gated.mattes.length, 2);

  assert.equal(
    renderers.resolveBackdropGate(bd, { ...docUnion, meta: { hand_occlusion: true } }, urls),
    null,
  );
  assert.equal(
    renderers.resolveBackdropGate(bd, { ...docUnion, meta: { face_count: 2 } }, urls),
    null,
  );
  assert.equal(
    renderers.resolveBackdropGate(
      bd,
      {
        ...docUnion,
        face_tracks: [
          { track_id: 1, t0: 2, t1: 4, face_box: [0.1, 0.1, 0.2, 0.3] },
          { track_id: 2, t0: 3, t1: 5, face_box: [0.6, 0.1, 0.2, 0.3] },
        ],
      },
      urls,
    ),
    null,
  );
});

test("overlay placement clears mouth box on both vertical [1080,1920] and landscape [1920,1080]", () => {
  const listGraphic = {
    id: "list-ty",
    spec_id: "gfx_list_reveal",
    kind: "overlay",
    t0: 2,
    t1: 6,
    slots: { item_1: "अब proof दिखाएँ", item_2: "Chandrasekhar Venkataraman Subramanian" },
  };
  for (const [w, h] of [
    [1080, 1920],
    [1920, 1080],
  ]) {
    const placed = renderers.resolveOverlayPlacement(
      listGraphic,
      w,
      h,
      [0.32, 0.18, 0.36, 0.42],
      [0.42, 0.44, 0.16, 0.08],
    );
    assert.ok(placed, `expected placement on ${w}x${h}`);
    // Python caption_safe_zone rounds the four edges to whole canvas pixels.
    const { x, y, w: width, h: height } = placed.box;
    assert.ok(x * w >= Math.round(w * 0.06) - 1e-6);
    assert.ok((x + width) * w <= Math.round(w * 0.94) + 1e-6);
    assert.ok(y * h >= Math.round(h * 0.06) - 1e-6);
    assert.ok((y + height) * h <= Math.round(h * 0.78) + 1e-6);
    assert.ok(x + width <= 0.42 || x >= 0.58 || y + height <= 0.44 || y >= 0.52,
      "graphic must clear the speaker's mouth");
  }
});
