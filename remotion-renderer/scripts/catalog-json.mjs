#!/usr/bin/env node
/**
 * Snapshot the closed graphics catalogs to JSON for the other languages.
 *
 * Two classes live in `src/graphics/`: the twelve overlays (`catalog.ts`) and
 * the six backdrops (`backdrops.ts`, charter §3.1). The renderer owns them; the
 * frontend picker and `backend/pipeline/graphics_catalog.py` read this file
 * instead of re-typing ids and geometry.
 *
 * Contract:
 * - runs `catalogIssues()` over BOTH classes and exits non-zero if either
 *   reports a problem (a broken catalog is never published);
 * - output is byte-identical on every run: object keys are deep-sorted, ids are
 *   sorted, no timestamps, no paths, no counts of non-deterministic things;
 * - writes to `frontend-next/src/lib/edit-graphics/catalog.json`, creating
 *   directories as needed.
 *
 * Usage: node scripts/catalog-json.mjs [--check]
 *   --check  verify the file on disk is current, write nothing.
 */

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rendererDir = path.resolve(__dirname, "..");
const repoDir = path.resolve(rendererDir, "..");
const OUTPUT_PATH = path.join(
  repoDir,
  "frontend-next",
  "src",
  "lib",
  "edit-graphics",
  "catalog.json",
);

/** Bumped only when the snapshot shape changes; Python checks it. */
const SCHEMA_VERSION = 1;

const checkOnly = process.argv.includes("--check");

// Bundle the TS barrel once, exactly like the tests do, so this script needs no
// build step and exercises the modules the renderer imports.
const bundled = await build({
  entryPoints: [path.join(rendererDir, "src", "graphics", "index.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const moduleUrl = `data:text/javascript;base64,${Buffer.from(
  bundled.outputFiles[0].text,
).toString("base64")}`;
const graphics = await import(moduleUrl);

const issues = [
  ...graphics.catalogIssues().map((issue) => `overlay: ${issue}`),
  ...graphics.backdropCatalogIssues().map((issue) => `backdrop: ${issue}`),
];

if (issues.length > 0) {
  process.stderr.write(
    `graphics catalog has ${issues.length} issue(s); snapshot not written:\n`,
  );
  for (const issue of issues) process.stderr.write(`  ${issue}\n`);
  process.exitCode = 1;
} else {
  writeSnapshot();
}

function writeSnapshot() {
  /**
   * Deep-sort every object key and normalise numbers so two runs on two
   * machines produce the same bytes. Arrays keep their authored order (it is
   * meaningful: catalog order is the picker's tiebreak order).
   */
  function normalise(value) {
    if (Array.isArray(value)) return value.map(normalise);
    if (value === null) return null;
    if (typeof value === "object") {
      const out = {};
      for (const key of Object.keys(value).sort()) out[key] = normalise(value[key]);
      return out;
    }
    if (typeof value === "number") {
      if (!Number.isFinite(value)) {
        throw new Error(`catalog contains a non-finite number: ${String(value)}`);
      }
      return Object.is(value, -0) ? 0 : value;
    }
    if (typeof value === "string" || typeof value === "boolean") return value;
    throw new Error(`catalog contains an unserialisable value: ${typeof value}`);
  }

  function classBlock(kind, specs) {
    const byId = {};
    for (const spec of specs) byId[spec.id] = spec;
    return {
      kind,
      count: specs.length,
      ids: specs.map((spec) => spec.id).sort(),
      specs: byId,
    };
  }

  /**
   * Overlay specs predate the `kind` discriminant (§3.1 added it for backdrops),
   * so the snapshot stamps it on both classes. Consumers then get one
   * discriminated shape instead of two, without editing the overlay catalog.
   */
  function discriminate(specs, kind) {
    return specs.map((spec) => ({ ...spec, kind }));
  }

  const overlays = classBlock("overlay", discriminate(graphics.CATALOG, "overlay"));
  const backdrops = classBlock("backdrop", discriminate(graphics.BACKDROPS, "backdrop"));

  const snapshot = normalise({
    schema: SCHEMA_VERSION,
    // The closed-set facts a Python caller needs without re-deriving them.
    intents: [...graphics.GRAPHIC_INTENTS],
    nominalSafeArea: graphics.BACKDROP_NOMINAL_SAFE_AREA,
    maxPlateLuma: graphics.MAX_PLATE_LUMA,
    maxPatternCyclesBehindHead: graphics.MAX_PATTERN_CYCLES_BEHIND_HEAD,
    reference: graphics.GRAPHIC_BRAND.referenceSize,
    classes: { backdrop: backdrops, overlay: overlays },
    ids: [...overlays.ids, ...backdrops.ids].sort(),
  });

  const text = `${JSON.stringify(snapshot, null, 2)}\n`;

  if (checkOnly) {
    let current = null;
    try {
      current = readFileSync(OUTPUT_PATH, "utf8");
    } catch {
      current = null;
    }
    if (current !== text) {
      process.stderr.write(
        `catalog snapshot is stale: ${path.relative(repoDir, OUTPUT_PATH)}\n`,
      );
      process.exitCode = 1;
      return;
    }
    process.stdout.write(
      `catalog snapshot is current: ${overlays.count} overlays + ${backdrops.count} backdrops\n`,
    );
    return;
  }

  mkdirSync(path.dirname(OUTPUT_PATH), { recursive: true });
  writeFileSync(OUTPUT_PATH, text, "utf8");
  process.stdout.write(
    `wrote ${path.relative(repoDir, OUTPUT_PATH)}: ` +
      `${overlays.count} overlays + ${backdrops.count} backdrops, ` +
      `${Buffer.byteLength(text, "utf8")} bytes\n`,
  );
}
