/**
 * Backdrop catalog tests (node:test) — charter §3.1, layer law.
 *
 * Proves the second graphic class is data the pipeline can trust:
 * - exactly six backdrops, ids unique and disjoint from the twelve overlays
 * - every spec requires the matte, and declares a head zone, low-frequency
 *   plate, copy in negative space, motion and an edge-contrast floor
 * - copy never lands in the head box, and a real framing that hits it is
 *   refused rather than printed through a cheek
 * - the boundary check refuses a plate that does not separate from the matte
 * - the JSON snapshot the Python side reads is stable across two invocations
 *
 * Bundles `src/graphics/index.ts` with esbuild like `graphics.test.mjs`, so the
 * test exercises the same barrel the renderer imports.
 */

import assert from "node:assert/strict";
import test from "node:test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rendererDir = path.resolve(__dirname, "..");
const repoDir = path.resolve(rendererDir, "..");
const scriptPath = path.join(rendererDir, "scripts", "catalog-json.mjs");
const snapshotPath = path.join(
  repoDir,
  "frontend-next",
  "src",
  "lib",
  "edit-graphics",
  "catalog.json",
);

const bundled = await build({
  entryPoints: [path.join(rendererDir, "src", "graphics", "index.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
const g = await import(modUrl);

// The same 9:16 platform safe area the overlay tests use.
const SAFE = { x: 0.06, y: 0.1, w: 0.88, h: 0.8 };
// A head that clears the bottom copy band, i.e. a framing a backdrop can serve.
const HEAD = { x: 0.28, y: 0.08, w: 0.44, h: 0.48 };
// A typical tracked talking head: fills the frame, chin near 82%.
const WIDE_FACE = { x: 0.12, y: 0.16, w: 0.76, h: 0.66 };

const BACKDROPS = g.BACKDROPS;

function runSnapshot() {
  execFileSync(process.execPath, [scriptPath], {
    cwd: rendererDir,
    stdio: "pipe",
    encoding: "utf8",
  });
  return readFileSync(snapshotPath, "utf8");
}

test("ships exactly six backdrops with ids disjoint from the overlays", () => {
  assert.equal(BACKDROPS.length, 6);
  assert.equal(g.CATALOG.length, 12);

  const issues = g.backdropCatalogIssues();
  assert.deepEqual(issues, [], `backdrop issues:\n${issues.join("\n")}`);

  const ids = BACKDROPS.map((spec) => spec.id);
  assert.equal(new Set(ids).size, ids.length, "backdrop ids repeat");

  const overlayIds = new Set(g.CATALOG.map((spec) => spec.id));
  for (const id of ids) {
    assert.match(id, g.GRAPHIC_ID_PATTERN);
    assert.match(id, /^bd_/, `${id} is not namespaced as a backdrop`);
    assert.equal(overlayIds.has(id), false, `${id} collides with an overlay`);
    assert.equal(g.backdropById(id), BACKDROPS.find((spec) => spec.id === id));
    assert.equal(g.graphicById(id), null, `${id} is reachable as an overlay`);
  }
  assert.equal(g.backdropById("bd_does_not_exist"), null);

  // Every declared intent exists in the shared closed set, and the intent
  // lookup returns the specs that serve it in catalog order.
  for (const spec of BACKDROPS) {
    assert.ok(g.GRAPHIC_INTENTS.includes(spec.intent), `${spec.id} intent is unknown`);
    const served = g.backdropsForIntent(spec.intent);
    assert.ok(served.includes(spec), `${spec.id} is missing from its own intent list`);
  }
});

test("every backdrop requires the matte and declares the plate contract", () => {
  for (const spec of BACKDROPS) {
    assert.deepEqual(g.validateBackdropSpec(spec), [], `${spec.id} is malformed`);
    assert.equal(spec.kind, "backdrop");
    assert.equal(spec.requiresMatte, true, `${spec.id} can render over an uncut face`);
    assert.equal(spec.headZone.copyExclusion, true);

    const { box, luma, maxPlateLuma } = spec.headZone;
    assert.ok(box.w > 0 && box.h > 0, `${spec.id} has a degenerate head box`);
    assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.w <= 1 && box.y + box.h <= 1);
    assert.ok(luma.min >= 0 && luma.max <= 1 && luma.max >= luma.min);
    assert.ok(
      maxPlateLuma <= g.MAX_PLATE_LUMA,
      `${spec.id} allows a full-bleed white plate`,
    );
    assert.ok(luma.max <= maxPlateLuma + 1e-9);

    assert.ok(spec.edgeContrastMin > 0, `${spec.id} has no boundary floor`);
    assert.ok(
      spec.plate.patternCyclesBehindHead <= g.MAX_PATTERN_CYCLES_BEHIND_HEAD,
      `${spec.id} puts a high-frequency pattern behind a face`,
    );
    assert.ok(spec.plate.tones.length > 0);

    // Motion: entrance plus exit must fit the shortest allowed hold.
    assert.ok(spec.motion.maxInMs >= spec.motion.in.durationMs);
    assert.ok(
      spec.motion.maxInMs + spec.motion.out.durationMs <= spec.durationSec.minSec * 1000,
      `${spec.id} outruns its own beat`,
    );
    const envelope = g.DURATION_CLASSES[spec.durationClass];
    assert.ok(spec.durationSec.minSec >= envelope.minSec - 1e-9);
    assert.ok(spec.durationSec.maxSec <= envelope.maxSec + 1e-9);
  }

  // The validator is not a rubber stamp.
  const clone = (mutate) => {
    const copy = structuredClone(BACKDROPS[0]);
    mutate(copy);
    return g.validateBackdropSpec(copy);
  };
  assert.ok(g.validateBackdropSpec({}).length > 0);
  assert.ok(clone((spec) => { spec.requiresMatte = false; }).length > 0);
  assert.ok(clone((spec) => { spec.kind = "overlay"; }).length > 0);
  assert.ok(clone((spec) => { spec.headZone.maxPlateLuma = 1; }).length > 0);
  assert.ok(clone((spec) => { spec.headZone.copyExclusion = false; }).length > 0);
  assert.ok(clone((spec) => { spec.headZone.luma = { min: 0, max: 1 }; }).length > 0);
  assert.ok(clone((spec) => { spec.plate.patternCyclesBehindHead = 12; }).length > 0);
  assert.ok(clone((spec) => { spec.plate.tones = ["#FAF8F3"]; }).length > 0);
  assert.ok(clone((spec) => { spec.edgeContrastMin = 0; }).length > 0);
  assert.ok(clone((spec) => { spec.motion = {}; }).length > 0);
  assert.ok(
    clone((spec) => {
      spec.slots = [{ id: "word", kind: "text", required: true, maxChars: 8, maxLines: 1, placeholder: "x" }];
    }).length > 0,
    "a slot without a copy zone must be rejected",
  );
  assert.ok(
    clone((spec) => {
      spec.copyZones = [
        { id: "a", rect: { x: 0.2, y: 0.2, w: 0.4, h: 0.2 }, anchor: "top", align: "left", role: "supporting" },
      ];
    }).length > 0,
    "a copy zone with no slot must be rejected",
  );
});

test("copy lives in negative space and is refused over a real face", () => {
  for (const spec of BACKDROPS) {
    const zoneIds = spec.copyZones.map((zone) => zone.id);
    const slotIds = spec.slots.map((slot) => slot.id);

    // Authored law: no copy rect may touch the head box.
    for (const zone of spec.copyZones) {
      assert.equal(
        g.rectsOverlap(spec.headZone.box, zone.rect),
        false,
        `${spec.id}.${zone.id} sits behind the head`,
      );
      assert.ok(
        g.rectContains(g.BACKDROP_NOMINAL_SAFE_AREA, zone.rect),
        `${spec.id}.${zone.id} leaves the nominal safe area`,
      );
    }

    // Every slot has exactly one place to live, and vice versa.
    assert.deepEqual(zoneIds, slotIds, `${spec.id} slots and copy zones diverge`);
    assert.deepEqual(g.copyZoneBoxes(spec), spec.copyZones.map((zone) => zone.rect));
  }

  const wordBehind = g.backdropById("bd_word_behind");
  assert.equal(wordBehind.copyZones.length, 1);
  assert.equal(wordBehind.copyZones[0].role, "display");

  // No face: nothing to collide with (the matte gate is separate).
  assert.deepEqual(g.validateBackdropCopy(wordBehind, null), {
    ok: true,
    reason: null,
    blocked: [],
  });
  // A framing whose head clears the bottom band: the word can render.
  assert.equal(g.validateBackdropCopy(wordBehind, HEAD).ok, true);

  // A big centered talking head lands on the word. Refuse, degrade to overlay.
  const blocked = g.validateBackdropCopy(wordBehind, WIDE_FACE);
  assert.equal(blocked.ok, false);
  assert.equal(blocked.reason, "copy_overlaps_face");
  assert.deepEqual(blocked.blocked, ["word"]);

  // Same for the chapter plate: it survives a high head, not a wide one.
  const chapter = g.backdropById("bd_chapter_plate");
  assert.equal(g.validateBackdropCopy(chapter, HEAD).ok, true);
  assert.equal(g.validateBackdropCopy(chapter, WIDE_FACE).ok, false);

  // A copy rect pushed outside the safe area is a designer bug, not a face hit.
  const broken = structuredClone(chapter);
  broken.copyZones[0].rect = { x: 0.9, y: 0.66, w: 0.3, h: 0.1 };
  assert.equal(g.validateBackdropCopy(broken, null).reason, "copy_outside_safe_area");
});

test("edge contrast rejects a plate that does not separate from the matte", () => {
  const wash = g.backdropById("bd_brand_wash");
  const band = wash.headZone.luma;

  // A plate barely darker than the subject at the silhouette edge: the cutout
  // would read as a smear, so the check fails.
  const low = g.checkEdgeContrast(wash, 0.8, 0.78);
  assert.equal(low.ok, false);
  assert.equal(low.reason, "edge_contrast_low");
  assert.ok(Math.abs(low.delta - 0.02) < 1e-9);

  // Same plate against a darker subject edge clears the floor.
  const good = g.checkEdgeContrast(wash, 0.4, 0.82);
  assert.equal(good.ok, true);
  assert.equal(good.reason, null);

  // Glare is refused before contrast is even measured.
  assert.equal(g.checkEdgeContrast(wash, 0.2, 1).reason, "plate_too_bright");
  assert.equal(g.checkEdgeContrast(wash, 0.2, 0.93).reason, "plate_too_bright");

  // A plate outside the declared head-zone band is refused too.
  assert.equal(
    g.checkEdgeContrast(wash, 0.2, band.min - 0.05).reason,
    "plate_outside_head_zone_band",
  );

  // Unusable measurements are an error, not a pass.
  assert.equal(g.checkEdgeContrast(wash, Number.NaN, 0.8).reason, "luma_invalid");
  assert.equal(g.checkEdgeContrast(wash, 0.5, -0.1).reason, "luma_invalid");

  // Every spec has at least one physically reachable separating pair, and its
  // own band/floor reject the midpoint.
  for (const spec of BACKDROPS) {
    const { min, max } = spec.headZone.luma;
    const separated = Math.min(1, min + spec.edgeContrastMin + 0.05);
    assert.ok(separated <= 1, `${spec.id} cannot be separated from any subject`);
    const pass = g.checkEdgeContrast(spec, separated, min);
    assert.equal(pass.ok, true, `${spec.id} refused a separated plate`);
    assert.ok(pass.delta >= spec.edgeContrastMin - 1e-9);

    const midpoint = min + spec.edgeContrastMin / 2;
    if (midpoint <= max + 1e-9) {
      assert.equal(
        g.checkEdgeContrast(spec, midpoint, min).reason,
        "edge_contrast_low",
        `${spec.id} accepted a low-contrast plate`,
      );
    }
  }
});

test("the JSON snapshot is byte-identical across two invocations", () => {
  const before = readFileSync(snapshotPath, "utf8");
  const first = runSnapshot();
  const second = runSnapshot();

  assert.equal(first, second, "snapshot output is not deterministic");
  assert.equal(
    before,
    first,
    "snapshot on disk is stale; run node scripts/catalog-json.mjs",
  );

  // No wall-clock and no run-specific noise anywhere in the payload.
  assert.equal(/generatedAt|timestamp|createdAt/.test(first), false);

  const snapshot = JSON.parse(first);
  assert.equal(snapshot.schema, 1);
  assert.equal(snapshot.classes.overlay.count, 12);
  assert.equal(snapshot.classes.backdrop.count, 6);
  assert.deepEqual(
    snapshot.ids,
    [...snapshot.ids].sort(),
    "snapshot ids must be sorted",
  );
  assert.deepEqual(
    snapshot.ids,
    [...snapshot.classes.overlay.ids, ...snapshot.classes.backdrop.ids].sort(),
  );

  // The snapshot is the same closed set the renderer holds, not a copy that
  // drifted: every id resolves, and every backdrop keeps its matte law.
  for (const id of snapshot.ids) {
    const overlay = g.graphicById(id);
    const backdrop = g.backdropById(id);
    assert.ok(overlay || backdrop, `${id} in the snapshot is not in the catalog`);
    assert.equal(Boolean(overlay) && Boolean(backdrop), false, `${id} is in both classes`);
    if (backdrop) {
      const entry = snapshot.classes.backdrop.specs[id];
      assert.equal(entry.kind, "backdrop");
      assert.equal(entry.requiresMatte, true);
    }
    if (overlay) {
      assert.equal(snapshot.classes.overlay.specs[id].kind, "overlay");
    }
  }

  // `--check` is the CI form: it verifies without touching the file.
  const checked = execFileSync(process.execPath, [scriptPath, "--check"], {
    cwd: rendererDir,
    encoding: "utf8",
  });
  assert.match(checked, /12 overlays \+ 6 backdrops/);
  assert.equal(readFileSync(snapshotPath, "utf8"), first);
});
