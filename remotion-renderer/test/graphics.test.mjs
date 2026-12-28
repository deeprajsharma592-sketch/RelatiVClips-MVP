/**
 * Motion system tests (node:test).
 *
 * Proves the closed catalog is data the rest of the pipeline can trust:
 * - twelve designer-authored specs, shape-valid against the local type
 * - placement can never overlap the mouth box
 * - picking is seeded and deterministic, and refuses to improvise
 *
 * Bundles `src/graphics/index.ts` with esbuild like `edit-math.test.mjs`, so no
 * build step is needed and the test exercises the module the renderer imports.
 */

import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const bundled = await build({
  entryPoints: [path.join(rootDir, "src", "graphics", "index.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
const g = await import(modUrl);

// A 9:16 platform safe area: 6% side margin, 10% top/bottom UI and caption room.
const SAFE = { x: 0.06, y: 0.1, w: 0.88, h: 0.8 };
// A typical tracked talking-head face (chin near 82% of the frame).
const FACE = { x: 0.12, y: 0.16, w: 0.76, h: 0.66 };
// The whole canvas as a mouth box: nothing can legally be placed.
const FULL = { x: 0, y: 0, w: 1, h: 1 };
const INTENTS = g.GRAPHIC_INTENTS;
const CATALOG = g.CATALOG;

test("catalog ships exactly fifteen graphics and every intent is served", () => {
  assert.equal(CATALOG.length, 15);
  assert.equal(INTENTS.length, 12);

  const issues = g.catalogIssues();
  assert.deepEqual(issues, [], `catalog issues:\n${issues.join("\n")}`);

  for (const intent of INTENTS) {
    const candidates = g.graphicsForIntent(intent);
    assert.ok(candidates.length >= 1, `intent "${intent}" has no graphic`);
  }
});

test("every spec validates against the local type", () => {
  for (const spec of CATALOG) {
    assert.deepEqual(g.validateGraphicSpec(spec), [], `${spec.id} is malformed`);
    // Required shape of GraphicSpec, checked field by field.
    assert.equal(typeof spec.id, "string");
    assert.equal(typeof spec.intent, "string");
    assert.ok(typeof spec.durationClass === "string");
    assert.ok(spec.durationSec.maxSec > spec.durationSec.minSec);
    assert.ok(Array.isArray(spec.slots) && spec.slots.length > 0);
    assert.equal(spec.placement.avoidMouthBox, true);
    assert.equal(spec.placement.respectSafeArea, true);
    assert.ok(spec.placement.maxWidthPct > 0 && spec.placement.maxWidthPct <= 100);
    assert.ok(spec.durationSec.minSec > 0);
    assert.ok(spec.motion.in.durationMs > 0);
    assert.ok(spec.motion.staggerMs >= 0);
    assert.ok(spec.motion.maxInMs >= spec.motion.in.durationMs);
  }

  // The validator is not a rubber stamp.
  assert.ok(g.validateGraphicSpec({}).length > 0);
  assert.ok(g.validateGraphicSpec({ id: "x" }).length > 0);
  const broken = structuredClone(CATALOG[0]);
  broken.placement.avoidMouthBox = false;
  assert.ok(g.validateGraphicSpec(broken).length > 0);
  const leaky = structuredClone(CATALOG[0]);
  leaky.placement.maxWidthPct = 140;
  assert.ok(g.validateGraphicSpec(leaky).length > 0);
});

test("ids are unique and match the scene-node id grammar", () => {
  const ids = CATALOG.map((spec) => spec.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const id of ids) {
    assert.match(id, g.GRAPHIC_ID_PATTERN);
    assert.ok(g.graphicById(id) === CATALOG.find((spec) => spec.id === id));
  }
  assert.equal(g.graphicById("gfx_does_not_exist"), null);

  const slotShapes = CATALOG.map((spec) =>
    spec.slots.map((slot) => `${slot.id}:${slot.maxChars}`).join("|"),
  );
  assert.equal(slotShapes.length, 15);
  for (const spec of CATALOG) {
    const slotIds = spec.slots.map((slot) => slot.id);
    assert.equal(new Set(slotIds).size, slotIds.length, `${spec.id} repeats a slot id`);
  }
});

test("every placement is rejected when it would overlap the mouth box", () => {
  for (const spec of CATALOG) {
    const anchors = [spec.placement.anchor, ...spec.placement.alternates];

    // 1. Put the mouth box exactly where an anchor wants to draw. That anchor
    //    can never be the winner; a different band may win, the overlap may not.
    for (const anchor of anchors) {
      const box = g.placementBox(spec, anchor, SAFE);
      const padded = g.inflateRect(box, spec.placement.faceClearancePct / 100);
      const verdict = g.validatePlacement(spec, null, SAFE, { mouthBox: box });
      if (verdict.ok) {
        assert.notEqual(verdict.anchor, anchor, `${spec.id} kept its blocked ${anchor} band`);
        assert.equal(
          g.rectsOverlap(padded, verdict.box),
          false,
          `${spec.id} accepted a box over the mouth at ${anchor}`,
        );
      } else {
        assert.equal(verdict.reason, "overlaps_mouth_box");
        assert.equal(verdict.box, null);
        assert.equal(verdict.anchor, null);
      }
      // The blocked anchor is either refused outright or skipped after probing.
      const attempt = verdict.attempts.find((row) => row.anchor === anchor);
      if (attempt) assert.equal(attempt.ok, false, `${spec.id} accepted ${anchor}`);
    }

    // 2. A mouth box covering the frame blocks every anchor and every fallback.
    const everywhere = g.validatePlacement(spec, null, SAFE, { mouthBox: FULL });
    assert.equal(everywhere.ok, false, `${spec.id} escaped a full-frame mouth box`);
    assert.equal(everywhere.reason, "overlaps_mouth_box");
    assert.equal(
      everywhere.attempts.length,
      1 + spec.placement.alternates.length,
      `${spec.id} skipped an anchor`,
    );
    for (const attempt of everywhere.attempts) {
      assert.equal(attempt.ok, false);
      assert.equal(attempt.reason, "overlaps_mouth_box");
    }

    // 3. Derived mouth boxes (no explicit box) also block a face that fills the
    //    candidate band, and the derived box stays inside the face.
    const mouth = g.mouthBoxForFace(FACE);
    assert.ok(g.rectContains(FACE, mouth));
    assert.ok(mouth.w > 0 && mouth.h > 0);
  }
});

test("accepted placements stay inside the safe area", () => {
  for (const spec of CATALOG) {
    const verdict = g.validatePlacement(spec, null, SAFE);
    assert.equal(verdict.ok, true, `${spec.id} has no legal placement with no face`);
    assert.ok(g.rectContains(SAFE, verdict.box), `${spec.id} left the safe area`);
    assert.ok(verdict.box.x >= SAFE.x - 1e-9);
    assert.ok(verdict.box.y >= SAFE.y - 1e-9);
    assert.equal(verdict.mouthBox, null);

    // A mouth box sitting outside the shot must not reject anything.
    const farMouth = { x: 0.0, y: 1.0, w: 0.2, h: 0.2 };
    const offscreen = g.validatePlacement(spec, null, SAFE, { mouthBox: farMouth });
    assert.equal(offscreen.ok, true, `${spec.id} rejected an off-screen mouth box`);
  }
});

test("a realistic talking head still gets a legal placement", () => {
  const mouth = g.mouthBoxForFace(FACE);
  let placed = 0;
  for (const spec of CATALOG) {
    const verdict = g.validatePlacement(spec, FACE, SAFE);
    if (!verdict.ok) {
      assert.equal(verdict.reason, "overlaps_mouth_box");
      continue;
    }
    placed += 1;
    assert.equal(verdict.mouthBox.y, mouth.y);
    assert.equal(g.rectsOverlap(g.inflateRect(mouth, spec.placement.faceClearancePct / 100), verdict.box), false);
    assert.ok(g.rectContains(SAFE, verdict.box));
  }
  // Most of the catalog has somewhere to live in a normal framing.
  assert.ok(placed >= 6, `only ${placed}/${CATALOG.length} graphics fit a typical talking head`);
});

test("pickGraphic is deterministic for the same seed", () => {
  const contexts = [
    { safeArea: SAFE },
    { safeArea: SAFE, faceBox: FACE, durationSec: 2.0 },
    { safeArea: SAFE, faceBox: FACE, durationSec: 5.0 },
    { safeArea: SAFE, faceBox: FACE, durationSec: 30.0 },
  ];
  for (const intent of INTENTS) {
    for (const context of contexts) {
      for (const seed of [0, 1, 7, 42, 99]) {
        const first = g.pickGraphic(intent, context, seed);
        const second = g.pickGraphic(intent, context, seed);
        assert.equal(
          first?.id ?? null,
          second?.id ?? null,
          `${intent} seed ${seed} is not deterministic`,
        );
        const detailed = g.pickGraphicDetailed(intent, context, seed);
        assert.equal(detailed.spec?.id ?? null, first?.id ?? null);
      }
    }
  }
});

test("pickGraphic only ever returns a catalog id for that intent", () => {
  for (const intent of INTENTS) {
    const candidateIds = new Set(g.graphicsForIntent(intent).map((spec) => spec.id));
    for (let seed = 0; seed < 64; seed += 1) {
      const picked = g.pickGraphic(intent, { safeArea: SAFE, faceBox: FACE }, seed);
      assert.ok(picked, `${intent} returned null in a normal framing (seed ${seed})`);
      assert.ok(candidateIds.has(picked.id), `${intent} picked ${picked.id}, not a candidate`);
      assert.equal(g.graphicById(picked.id), picked);
    }
  }

  // The seed really does reorder eligible candidates: `name_tag` can be served
  // by either its pill or the lower third, and both are reachable.
  const nameTagPicks = new Set(
    Array.from({ length: 64 }, (_, seed) =>
      g.pickGraphic("name_tag", { safeArea: SAFE, faceBox: FACE }, seed)?.id,
    ),
  );
  assert.deepEqual([...nameTagPicks].sort(), ["gfx_lower_third", "gfx_name_tag"]);
});

test("pickGraphic returns null when nothing in the catalog fits", () => {
  // A face whose mouth box covers the whole frame: no band is legal.
  for (const intent of INTENTS) {
    assert.equal(
      g.pickGraphic(intent, { safeArea: SAFE, mouthBox: FULL }, 3),
      null,
      `${intent} improvised inside a full-frame mouth box`,
    );
  }

  // The derived mouth box of a face that fills the safe area blocks the lower
  // brands but never the top band, so the picker narrows instead of failing.
  const hugeFace = { x: 0, y: 0, w: 1, h: 1 };
  const hugeMouth = g.mouthBoxForFace(hugeFace);
  const stillFits = g.pickGraphic("hook", { safeArea: SAFE, mouthBox: hugeMouth }, 0);
  assert.ok(stillFits);

  // A degenerate safe area fits nothing.
  for (const intent of INTENTS) {
    assert.equal(
      g.pickGraphic(intent, { safeArea: { x: 0.5, y: 0.5, w: 0, h: 0 } }, 0),
      null,
    );
  }

  // The audit trail names why each candidate lost.
  const detailed = g.pickGraphicDetailed("stat", { safeArea: SAFE, mouthBox: FULL }, 0);
  assert.equal(detailed.spec, null);
  assert.ok(detailed.rejected.length >= 1);
  for (const row of detailed.rejected) {
    assert.equal(row.reason, "overlaps_mouth_box");
  }
});

test("duration, copy and allow-lists filter candidates before placement", () => {
  // A 30 second beat cannot hold a 1.2 s logo sting, and the end card's 3-10 s
  // range is out too, so the intent has nothing left.
  assert.equal(g.pickGraphic("logo_sting", { safeArea: SAFE, durationSec: 30 }, 0), null);
  // 0.9 s is inside the sting's range.
  assert.equal(
    g.pickGraphic("logo_sting", { safeArea: SAFE, durationSec: 0.9 }, 0)?.id,
    "gfx_logo_sting",
  );
  // 4 s is inside the end card's range and outside the sting's.
  assert.equal(
    g.pickGraphic("logo_sting", { safeArea: SAFE, durationSec: 4 }, 0)?.id,
    "gfx_end_card",
  );

  // Over-long copy disqualifies instead of being silently truncated.
  const hook = { safeArea: SAFE };
  assert.ok(g.pickGraphic("hook", { ...hook, text: ["a short line", "a short headline"] }, 0));
  assert.equal(
    g.pickGraphic("hook", { ...hook, text: ["a short line", "x".repeat(40)] }, 0),
    null,
  );
  const detailed = g.pickGraphicDetailed("hook", { ...hook, text: ["x".repeat(40)] }, 0);
  assert.equal(detailed.rejected[0].reason, "text_overflow");

  // Missing required copy is a rejection, not a guess.
  const missing = g.pickGraphicDetailed("quote", { ...hook, text: [] }, 0);
  assert.equal(missing.spec, null);
  assert.equal(missing.rejected[0].reason, "missing_text");

  // Allow / exclude lists narrow the closed set without inventing anything.
  assert.equal(
    g.pickGraphic("quote", { ...hook, excludeIds: ["gfx_quote_card"] }, 0),
    null,
  );
  assert.equal(
    g.pickGraphic("quote", { ...hook, allowIds: [], }, 0),
    null,
  );
  assert.equal(
    g.pickGraphic("quote", { ...hook, allowIds: ["gfx_quote_card"] }, 0)?.id,
    "gfx_quote_card",
  );

  // Determinism survives the filters: same seed, same answer.
  const a = g.pickGraphicDetailed("list", { ...hook, text: ["three things", "one", "two"] }, 11);
  const b = g.pickGraphicDetailed("list", { ...hook, text: ["three things", "one", "two"] }, 11);
  assert.equal(a.spec?.id, b.spec?.id);
});

test("motion specs stay inside their own beats", () => {
  for (const spec of CATALOG) {
    const { motion } = spec;
    assert.ok(["fade_in", "swipe_up", "swipe_down", "swipe_left", "swipe_right", "pop", "bounce_scale", "blur_scale", "slam_scale", "count_up", "type_on", "wipe_reveal"].includes(motion.in.anim));
    assert.ok(["fade_out", "blur_out", "swipe_up", "swipe_down", "swipe_left", "swipe_right", "scale_out", "wipe_out", "hold"].includes(motion.out.anim));
    assert.ok(motion.maxInMs + motion.out.durationMs <= spec.durationSec.minSec * 1000);
    if (motion.staggerPer === "none") assert.equal(motion.staggerMs, 0);

    const one = g.motionInMs(spec, 1);
    assert.equal(one, motion.in.durationMs);
    const three = g.motionInMs(spec, 3);
    assert.ok(three >= one);
    if (motion.staggerPer === "none") assert.equal(three, one);
    else assert.equal(three, motion.in.durationMs + motion.staggerMs * 2);
  }

  // Repeating graphics expose their item slots in order.
  const list = g.graphicById("gfx_list_reveal");
  assert.deepEqual(g.itemSlots(list).map((slot) => slot.id), ["item_1", "item_2", "item_3"]);
  assert.deepEqual(g.itemSlots(g.graphicById("gfx_hook_card")), []);
});
