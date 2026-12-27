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
