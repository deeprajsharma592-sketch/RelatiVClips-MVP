import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const adapterBundle = await build({
  entryPoints: [path.join(rootDir, "src", "fixture-adapter.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const adapter = await import(
  `data:text/javascript;base64,${Buffer.from(adapterBundle.outputFiles[0].text).toString("base64")}`
);

const measBundle = await build({
  entryPoints: [path.join(rootDir, "src", "measurements.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const meas = await import(
  `data:text/javascript;base64,${Buffer.from(measBundle.outputFiles[0].text).toString("base64")}`
);

const fixtureDir = path.resolve(rootDir, "..", "tests", "fixtures", "relativ-edit");
const fixtureRawText = readFileSync(path.join(fixtureDir, "edit.json"), "utf8");
const fixtureDoc = JSON.parse(fixtureRawText);
const fixtureExpected = JSON.parse(readFileSync(path.join(fixtureDir, "expected.json"), "utf8"));
const fixtureCases = JSON.parse(readFileSync(path.join(fixtureDir, "cases.json"), "utf8"));

test("pure SHA-256 matches Node crypto across ASCII and UTF-8 Devanagari", () => {
  for (const sample of ["", "abc", "relativ-edit-v1", "नमस्ते creators 🚀"]) {
    assert.equal(
      meas.sha256Hex(sample),
      createHash("sha256").update(sample, "utf8").digest("hex"),
    );
  }
});

test("buildMeasurementSidecar emits valid evidence boxes inside safe area with deterministic hash", () => {
  const { props } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: fixtureExpected,
    sourceSrc: "source.mp4",
    brollUrls: { proof: "proof.mp4" },
  });

  const s1 = meas.buildMeasurementSidecar(props);
  const s2 = meas.buildMeasurementSidecar(props);
  assert.deepEqual(s1, s2);
  assert.equal(s1.schema_version, 1);
  assert.deepEqual(s1.canvas, [1080, 1920]);
  assert.equal(s1.fps, 30);
  assert.equal(s1.frame_count, 360);
  assert.equal(Object.keys(s1.overlay_boxes).includes("list-1"), true);
  assert.equal(Object.keys(s1.overlay_boxes).includes("captions[0]"), true);

  // Check every caption and overlay sits strictly inside the platform safe area
  const sa = s1.safe_area;
  for (const [id, [x, y, w, h]] of Object.entries(s1.overlay_boxes)) {
    assert.ok(x >= sa.x - 1e-4, `${id} x=${x} < safe.x=${sa.x}`);
    assert.ok(y >= sa.y - 1e-4, `${id} y=${y} < safe.y=${sa.y}`);
    assert.ok(x + w <= sa.x + sa.w + 1e-4, `${id} right=${x + w} > safe.right=${sa.x + sa.w}`);
    assert.ok(y + h <= sa.y + sa.h + 1e-4, `${id} bottom=${y + h} > safe.bottom=${sa.y + sa.h}`);
  }

  // Missing proof asset must record fallback reason
  const { props: fallbackProps } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: fixtureExpected,
    sourceSrc: "source.mp4",
    brollUrls: {},
  });
  const sFallback = meas.buildMeasurementSidecar({
    ...fallbackProps,
    brollCutaways: undefined,
    doc: {
      ...fallbackProps.doc,
      meta: fixtureDoc.meta,
    },
    brollUrls: {},
  });
  assert.equal(
    sFallback.fallback_reasons.some((r) => r.id === "proof" && r.reason === "missing_asset_fallback_speaker"),
    true,
  );
});

test("buildMeasurementSidecar gates backdrops out of overlay_boxes and logs partial matte fallback", () => {
  const { props } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: {
      ...fixtureExpected,
      graphics: [
        {
          id: "bd-partial",
          spec_id: "bd_word_behind",
          kind: "backdrop",
          scene_id: "list",
          slots: { word: "FOCUS" },
        },
      ],
      mattes: [
        // Partial coverage: covers 2.0..4.0s while list spans 2.0..6.0s
        { t0: 2, t1: 4, enabled: true, cutout_path: "cut.webm", qc: { accepted: true } },
      ],
    },
    sourceSrc: "source.mp4",
    matteUrls: { "cut.webm": "http://127.0.0.1/cut.webm" },
  });

  const sidecar = meas.buildMeasurementSidecar(props);
  assert.equal("bd-partial" in sidecar.overlay_boxes, false);
  assert.equal(sidecar.backdrop_boxes["bd-partial"].matte_covered, false);
  assert.equal(
    sidecar.fallback_reasons.some(
      (r) => r.id === "bd-partial" && r.reason === "backdrop_missing_whole_span_matte",
    ),
    true,
  );
});

test("hashRawJsonDocument matches Python document_hash on canonical tests/fixtures/relativ-edit/edit.json", () => {
  // Python: hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
  assert.equal(
    meas.hashRawJsonDocument(fixtureRawText),
    "c9dd8e7a88bc32eaadd0c4f6dc46adce131f879797525d4477e8e4226092b348",
  );
  const wrapped = `{\n  "sourceSrc": "x.mp4",\n  "doc": ${fixtureRawText}\n}`;
  const extracted = meas.extractRawFieldJson(wrapped, "doc");
  assert.ok(extracted);
  assert.equal(
    meas.hashRawJsonDocument(extracted),
    "c9dd8e7a88bc32eaadd0c4f6dc46adce131f879797525d4477e8e4226092b348",
  );
});

test("buildMeasurementSidecar validates Hinglish Devanagari & long names across vertical and landscape canvases", () => {
  const [labelA, labelB] = fixtureCases.typography.labels;
  for (const [w, h] of fixtureCases.typography.canvases) {
    const doc = {
      ...fixtureDoc,
      size: [w, h],
      captions: [
        {
          t0: 0,
          t1: 3,
          anim: "pop",
          emphasis: [0],
          words: labelA.split(" ").map((word, idx) => ({ w: word, t0: idx * 0.5, t1: idx * 0.5 + 0.5 })),
        },
        {
          t0: 3,
          t1: 6,
          anim: "pop",
          emphasis: [],
          words: labelB.split(" ").map((word, idx) => ({ w: word, t0: 3 + idx * 0.5, t1: 3 + idx * 0.5 + 0.5 })),
        },
      ],
    };
    const { props } = adapter.adaptFixtureToEditProps({
      doc,
      expected: fixtureExpected,
      sourceSrc: "source.mp4",
    });
    const low = meas.buildMeasurementSidecar({ ...props, lowMotion: true });
    const std = meas.buildMeasurementSidecar({ ...props, lowMotion: false });
    assert.deepEqual(low.overlay_boxes, std.overlay_boxes);
    assert.deepEqual(low.canvas, [w, h]);
    const sa = low.safe_area;
    for (const [id, [x, y, bw, bh]] of Object.entries(low.overlay_boxes)) {
      assert.ok(x >= sa.x - 1e-6 && y >= sa.y - 1e-6, `${w}x${h} ${id} top-left breach`);
      assert.ok(x + bw <= sa.x + sa.w + 1e-6 && y + bh <= sa.y + sa.h + 1e-6, `${w}x${h} ${id} bottom-right breach`);
    }
  }
});

test("canonical cues replace duplicate callouts and reject moving mouth collisions", () => {
  const cue = {id: "directed", spec_id: "gfx_kinetic_stat", slots: {value: "32%"},
    t0: 2, t1: 5, box: {x: 0.1, y: 0.61, w: 0.8, h: 0.24}, reveals: [{slot: "value", t: 2.5}]};
  const doc = {...fixtureDoc, meta: {style_overrides: {graphics: [cue],
    director_overlays: [{kind: "stat_callout", text: "32%", t0: 2, t1: 5}]}}};
  const measure = (doc) => meas.buildMeasurementSidecar({doc, sourceSrc: "source.mp4"});
  const result = measure(doc);
  const [, y, , h] = result.overlay_boxes.directed;
  assert.ok(y + h <= 0.78 + 1/1920);
  assert.ok(!result.overlay_boxes["director-overlay-0"]);
  assert.ok(result.keyframe_measurements.find(f => f.frame === 75).active_overlays.directed);
  const late = measure({...doc, face_tracks: [{track_id: 1, t0: 4.8, t1: 5.3,
    face_box: [0.35, 0.4, 0.3, 0.3], mouth_box: [0.4, 0.61, 0.1, 0.04]}]});
  assert.equal(late.overlay_boxes.directed, undefined);
  assert.ok(late.fallback_reasons.some(f => f.id === "directed" && f.reason === "mouth_overlap"));
  for (const studio_look of ["quiet", "original"]) {
    const hidden = measure({...doc, meta: {style_overrides: {...doc.meta.style_overrides, studio_look}}});
    assert.equal(hidden.overlay_boxes.directed, undefined);
  }
});

test("sidecars never claim a backdrop or cutaway that the renderer suppressed", () => {
  const doc = {...fixtureDoc,
    graphics: [{id:"bd", kind:"backdrop", spec_id:"bd_word_behind", t0:2, t1:4, slots:{word:"TEST"}}],
    matte_ranges: [{t0:2, t1:4, enabled:true, cutout_path:"cut.webm", qc:{accepted:true}}],
    scenes: [{id:"proof", frames:[180,270]}],
  };
  const props = {doc, sourceSrc:"source.mp4"};
  const missing = meas.buildMeasurementSidecar(props);
  assert.equal(missing.backdrop_boxes.bd.matte_covered, false);
  assert.ok(missing.fallback_reasons.some(r => r.reason === "matte_url_missing"));
  assert.equal(missing.keyframe_measurements.find(k => k.frame === 180).active_cutaway_id, null);
  const blocked = meas.buildMeasurementSidecar({...props, matteUrls:{"cut.webm":"blob:cut"},
    doc:{...doc,meta:{...doc.meta,hand_occlusion:true}}});
  assert.equal(blocked.backdrop_boxes.bd.matte_covered, false);
  assert.ok(blocked.fallback_reasons.some(r => r.reason === "backdrop_safety_gate"));
});
