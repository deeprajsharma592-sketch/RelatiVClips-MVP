import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const bundled = await build({
  entryPoints: [path.join(rootDir, "src", "layers", "index.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
const layersMod = await import(modUrl);

const ALL_TRANSITION_TYPES = [
  "cut",
  "cross_dissolve",
  "fade_to_black",
  "wipe_left",
  "wipe_right",
  "slide_up",
  "slide_down",
  "blur_dissolve",
];

function makeSampleV2Doc() {
  return {
    clip_id: "v2_sample",
    fps: 30,
    size: [1080, 1920],
    duration: 10,
    scene: [
      { id: "n_cap", kind: "text", t0: 0, t1: 10, text: "CAPTIONS" },
      { id: "n_person", kind: "video", t0: 0, t1: 10, src: "/tmp/person.webm" },
      { id: "n_gfx_hi", kind: "image", t0: 0, t1: 10, src: "/tmp/badge.png", transform: { z: 5 } },
      { id: "n_gfx_lo", kind: "shape", t0: 0, t1: 10, transform: { z: 1 } },
      { id: "n_bg", kind: "video", t0: 0, t1: 10, src: "/tmp/bg.mp4" },
      { id: "n_late", kind: "image", t0: 4, t1: 6, src: "/tmp/late.png" },
      { id: "n_hidden", kind: "image", t0: 0, t1: 10, src: "/tmp/hidden.png" },
    ],
    tracks: [
      // Deliberately scrambled relative to mandated band order:
      { id: "t_cap", kind: "text", clips: [{ id: "c_cap", t0: 0, t1: 10, node_ids: ["n_cap"] }] },
      { id: "t_person", kind: "overlay", clips: [{ id: "c_person", t0: 0, t1: 10, node_ids: ["n_person"] }] },
      {
        id: "t_gfx",
        kind: "overlay",
        clips: [
          {
            id: "c_gfx",
            t0: 0,
            t1: 10,
            node_ids: ["n_gfx_hi", "n_gfx_lo"],
          },
          {
            id: "c_late",
            t0: 4,
            t1: 6,
            node_ids: ["n_late"],
          },
        ],
      },
      { id: "t_hidden", kind: "overlay", hidden: true, clips: [{ id: "c_hid", t0: 0, t1: 10, node_ids: ["n_hidden"] }] },
      { id: "t_audio", kind: "audio", clips: [{ id: "c_aud", t0: 0, t1: 10, node_ids: [] }] },
      { id: "t_bg", kind: "video", clips: [{ id: "c_bg", t0: 0, t1: 10, node_ids: ["n_bg"] }] },
    ],
  };
}

test("buildLayerStack maintains mandated background -> graphics -> person -> captions order and z-sorting", () => {
  const doc = makeSampleV2Doc();
  const stack = layersMod.buildLayerStack(doc);

  assert.deepEqual(
    stack.map((l) => l.band),
    ["background", "graphics", "graphics", "graphics", "person", "captions"],
  );
  // Within t_gfx, Transform2D.z orders ascending across the track:
  // n_late (default z: 0) < n_gfx_lo (z: 1) < n_gfx_hi (z: 5), even though n_gfx_hi appeared first.
  assert.deepEqual(
    stack.map((l) => l.nodeId),
    ["n_bg", "n_late", "n_gfx_lo", "n_gfx_hi", "n_person", "n_cap"],
  );
});

test("buildLayerStack excludes hidden tracks, audio tracks, and clips outside their t0..t1", () => {
  const doc = makeSampleV2Doc();
  const all = layersMod.buildLayerStack(doc);
  assert.equal(all.some((l) => l.trackId === "t_hidden"), false);
  assert.equal(all.some((l) => l.trackId === "t_audio"), false);

  // At t = 2.0s: c_late [4, 6) is excluded.
  const at2 = layersMod.buildLayerStack(doc, { t: 2.0 });
  assert.equal(at2.some((l) => l.clipId === "c_late"), false);

  // At t = 4.0s (start inclusive): c_late is included.
  const at4 = layersMod.buildLayerStack(doc, { t: 4.0 });
  assert.equal(at4.some((l) => l.clipId === "c_late"), true);

  // At t = 6.0s (end exclusive): c_late is excluded.
  const at6 = layersMod.buildLayerStack(doc, { t: 6.0 });
  assert.equal(at6.some((l) => l.clipId === "c_late"), false);
});

test("buildLayerStack excludes clips completely outside [0, doc.duration] or with invalid ranges", () => {
  const doc = {
    clip_id: "bounds",
    fps: 30,
    duration: 5,
    scene: [
      { id: "n_ok", kind: "video", t0: 0, t1: 5, src: "/tmp/ok.mp4" },
      { id: "n_past", kind: "image", t0: 6, t1: 8, src: "/tmp/past.png" },
      { id: "n_disjoint", kind: "image", t0: 3, t1: 4, src: "/tmp/disjoint.png" },
    ],
    tracks: [
      {
        id: "t1",
        kind: "video",
        clips: [
          { id: "c_ok", t0: 0, t1: 5, node_ids: ["n_ok"] },
          { id: "c_past", t0: 6, t1: 8, node_ids: ["n_past"] },
          { id: "c_disjoint", t0: 0, t1: 2, node_ids: ["n_disjoint"] },
        ],
      },
    ],
  };

  const stack = layersMod.buildLayerStack(doc);
  assert.deepEqual(
    stack.map((l) => l.clipId),
    ["c_ok"],
  );
});

test("resolveTransition outputs are 0..1 bounded and exact at the boundary for all 8 types", () => {
  const fps = 30;
  const boundaryT = 3.0;
  const boundaryFrame = boundaryT * fps; // 90

  for (const type of ALL_TRANSITION_TYPES) {
    const dur = type === "cut" ? 0 : 1.0;
    const doc = {
      clip_id: `tr_${type}`,
      fps,
      duration: 6,
      transitions: [
        {
          type,
          t: boundaryT,
          dur,
          easing: "ease_in_out",
          before_id: "clip_a",
          after_id: "clip_b",
        },
      ],
    };

    const startFrame = Math.round((boundaryT - dur / 2) * fps);
    const endFrame = Math.round((boundaryT + dur / 2) * fps);

    for (let f = startFrame; f <= endFrame; f += 1) {
      const res = layersMod.resolveTransition(doc, f, fps);
      assert.equal(res.active, true, `${type} should be active at frame ${f}`);
      assert.ok(Number.isFinite(res.progress) && res.progress >= 0 && res.progress <= 1);
      assert.ok(Number.isFinite(res.blackoutOpacity) && res.blackoutOpacity >= 0 && res.blackoutOpacity <= 1);
      for (const side of [res.outgoing, res.incoming]) {
        assert.ok(Number.isFinite(side.opacity) && side.opacity >= 0 && side.opacity <= 1);
        assert.ok(Number.isFinite(side.clipReveal) && side.clipReveal >= 0 && side.clipReveal <= 1);
        assert.ok(Number.isFinite(side.blurNorm) && side.blurNorm >= 0 && side.blurNorm <= 1);
        assert.ok(Number.isFinite(side.blurPx) && side.blurPx >= 0);
        assert.ok(Number.isFinite(side.offsetX) && side.offsetX >= -1 && side.offsetX <= 1);
        assert.ok(Number.isFinite(side.offsetY) && side.offsetY >= -1 && side.offsetY <= 1);
      }
    }

    const atMid = layersMod.resolveTransition(doc, boundaryFrame, fps);
    if (type === "cut") {
      assert.equal(atMid.progress, 1);
      assert.equal(atMid.outgoing.opacity, 0);
      assert.equal(atMid.incoming.opacity, 1);
    } else {
      assert.equal(atMid.progress, 0.5, `${type} progress at exact boundary t must be 0.5`);
      if (type === "cross_dissolve") {
        assert.equal(atMid.outgoing.opacity, 0.5);
        assert.equal(atMid.incoming.opacity, 0.5);
      } else if (type === "fade_to_black") {
        assert.equal(atMid.outgoing.opacity, 0);
        assert.equal(atMid.incoming.opacity, 0);
        assert.equal(atMid.blackoutOpacity, 1);
      } else if (type === "wipe_left" || type === "wipe_right") {
        assert.equal(atMid.outgoing.clipReveal, 0.5);
        assert.equal(atMid.incoming.clipReveal, 0.5);
      } else if (type === "slide_up") {
        assert.equal(atMid.outgoing.offsetY, -0.5);
        assert.equal(atMid.incoming.offsetY, 0.5);
      } else if (type === "slide_down") {
        assert.equal(atMid.outgoing.offsetY, 0.5);
        assert.equal(atMid.incoming.offsetY, -0.5);
      } else if (type === "blur_dissolve") {
        assert.equal(atMid.outgoing.opacity, 0.5);
        assert.equal(atMid.incoming.opacity, 0.5);
        assert.equal(atMid.outgoing.blurNorm, 1);
        assert.equal(atMid.incoming.blurNorm, 1);
      }
    }

    if (dur > 0) {
      const atStart = layersMod.resolveTransition(doc, startFrame, fps);
      const atEnd = layersMod.resolveTransition(doc, endFrame, fps);
      assert.equal(atStart.progress, 0, `${type} at start edge must be 0`);
      assert.equal(atEnd.progress, 1, `${type} at end edge must be 1`);
      assert.equal(atStart.blackoutOpacity, 0);
      assert.equal(atEnd.blackoutOpacity, 0);
      assert.equal(atStart.outgoing.blurNorm, 0);
      assert.equal(atEnd.incoming.blurNorm, 0);
    }
  }
});

test("resolveTransition never produces NaN when dur = 0 (including non-cut types)", () => {
  const fps = 30;
  for (const type of ALL_TRANSITION_TYPES) {
    const doc = {
      clip_id: `dur0_${type}`,
      fps,
      duration: 4,
      transitions: [{ type, t: 2.0, dur: 0 }],
    };
    for (const frame of [59, 60, 61]) {
      const res = layersMod.resolveTransition(doc, frame, fps);
      for (const val of [
        res.progress,
        res.t,
        res.time,
        res.blackoutOpacity,
        res.outgoing.opacity,
        res.outgoing.offsetX,
        res.outgoing.offsetY,
        res.outgoing.clipReveal,
        res.outgoing.blurNorm,
        res.outgoing.blurPx,
        res.incoming.opacity,
        res.incoming.offsetX,
        res.incoming.offsetY,
        res.incoming.clipReveal,
        res.incoming.blurNorm,
        res.incoming.blurPx,
      ]) {
        assert.equal(Number.isNaN(val), false, `${type} produced NaN at frame ${frame}`);
        assert.equal(Number.isFinite(val), true, `${type} produced non-finite value at frame ${frame}`);
      }
    }
  }
});

test("buildLayerStack and resolveTransition are deterministic across repeated runs", () => {
  const doc = makeSampleV2Doc();
  doc.transitions = [
    { type: "blur_dissolve", t: 4.0, dur: 0.6, easing: "ease_in_out", before_id: "c_gfx", after_id: "c_late" },
  ];

  const stackA = layersMod.buildLayerStack(doc, { frame: 120, fps: 30 });
  const stackB = layersMod.buildLayerStack(doc, { frame: 120, fps: 30 });
  assert.deepEqual(stackA, stackB);

  const trA = layersMod.resolveTransition(doc, 118, 30);
  const trB = layersMod.resolveTransition(doc, 118, 30);
  assert.deepEqual(trA, trB);
});

test("buildLayerStack honors explicit Track.band over (track.kind, node.kind) inference (Charter §3.2 #2)", () => {
  const doc = {
    clip_id: "explicit_bands",
    fps: 30,
    duration: 5,
    scene: [
      { id: "n_video_as_overlay", kind: "video", t0: 0, t1: 5, src: "/tmp/card.webm" },
      { id: "n_person_cutout", kind: "video", t0: 0, t1: 5, src: "/tmp/person.webm" },
      { id: "n_backdrop", kind: "shape", t0: 0, t1: 5 },
      { id: "n_bg", kind: "video", t0: 0, t1: 5, src: "/tmp/bg.mp4" },
      { id: "n_text_band", kind: "text", t0: 0, t1: 5, text: "HERO" },
      { id: "n_caps", kind: "text", t0: 0, t1: 5, text: "CAP" },
    ],
    tracks: [
      { id: "t_caps", kind: "text", band: "captions", clips: [{ id: "c1", t0: 0, t1: 5, node_ids: ["n_caps"] }] },
      // Intentionally kind: "overlay" + node.kind: "video" which would infer "person",
      // overridden explicitly to band: "overlay" so it draws ABOVE person cutout.
      { id: "t_ov", kind: "overlay", band: "overlay", clips: [{ id: "c2", t0: 0, t1: 5, node_ids: ["n_video_as_overlay"] }] },
      { id: "t_person", kind: "overlay", band: "person", clips: [{ id: "c3", t0: 0, t1: 5, node_ids: ["n_person_cutout"] }] },
      { id: "t_text", kind: "text", band: "text", clips: [{ id: "c4", t0: 0, t1: 5, node_ids: ["n_text_band"] }] },
      { id: "t_gfx", kind: "overlay", band: "graphics", clips: [{ id: "c5", t0: 0, t1: 5, node_ids: ["n_backdrop"] }] },
      { id: "t_bg", kind: "video", band: "background", clips: [{ id: "c6", t0: 0, t1: 5, node_ids: ["n_bg"] }] },
    ],
  };

  const stack = layersMod.buildLayerStack(doc);
  assert.deepEqual(
    stack.map((l) => l.band),
    ["background", "graphics", "person", "text", "overlay", "captions"],
  );
  assert.deepEqual(
    stack.map((l) => l.nodeId),
    ["n_bg", "n_backdrop", "n_person_cutout", "n_text_band", "n_video_as_overlay", "n_caps"],
  );
});
