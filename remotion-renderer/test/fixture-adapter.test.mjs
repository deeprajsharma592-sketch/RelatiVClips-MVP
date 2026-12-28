import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const bundled = await build({
  entryPoints: [path.join(rootDir, "src", "fixture-adapter.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const adapter = await import(
  `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`
);

const fixtureDir = path.resolve(rootDir, "..", "tests", "fixtures", "relativ-edit");
const fixtureDoc = JSON.parse(readFileSync(path.join(fixtureDir, "edit.json"), "utf8"));
const fixtureExpected = JSON.parse(readFileSync(path.join(fixtureDir, "expected.json"), "utf8"));
const fixtureCases = JSON.parse(readFileSync(path.join(fixtureDir, "cases.json"), "utf8"));

test("adapts Deepraj 12s fixture into 360 frames, exact half-open scenes, and reveal anchors [60, 100, 150]", () => {
  const { props, fallbacks, meta } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: fixtureExpected,
    sourceSrc: "source.mp4",
    brollUrls: { proof: "proof.mp4" },
  });

  assert.equal(meta.frameCount, 360);
  assert.equal(meta.fps, 30);
  assert.equal(fallbacks.length, 0);
  assert.equal(props.doc.graphics.length, 1);
  assert.equal(props.doc.graphics[0].spec_id, "gfx_list_reveal");
  assert.deepEqual(
    props.doc.graphics[0].anchors.map((a) => a.frame),
    [60, 100, 150],
  );
  assert.deepEqual(
    [
      props.doc.graphics[0].slots.item_1,
      props.doc.graphics[0].slots.item_2,
      props.doc.graphics[0].slots.item_3,
    ],
    ["Claim", "Proof", "Cut"],
  );

  // Half-open [f0, f1) scene lookup
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 0)?.id, "intro");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 59)?.id, "intro");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 60)?.id, "list");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 179)?.id, "list");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 180)?.id, "proof");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 269)?.id, "proof");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 270)?.id, "return");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 359)?.id, "return");
  assert.equal(adapter.resolveSceneAtFrame(meta.scenes, 360), null);
});

test("missing proof cutaway falls back cleanly to speaker A-roll and records reason", () => {
  const { props, fallbacks } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: fixtureExpected,
    sourceSrc: "source.mp4",
    brollUrls: {},
  });

  assert.equal(props.brollCutaways.length, 0);
  assert.equal(props.doc.meta.style_overrides.broll_cutaways.length, 0);
  assert.equal(fallbacks.length, 1);
  assert.deepEqual(fallbacks[0], {
    id: "proof",
    reason: "missing_asset_fallback_speaker",
    frames: [180, 270],
  });
});

test("preserves exact word_id anchor frames across repeated verbs, deleted middle phrases, and fractional fps", () => {
  const fps = 29.97;
  const repeatedExpected = {
    ...fixtureExpected,
    frame_count: 360,
    graphic: {
      id: "list-repeat",
      spec_id: "gfx_list_reveal",
      kind: "overlay",
      scene_id: "list",
      anchors: [
        { word_id: "w_ship_1", text: "Ship", source_seconds: 2.002, frame: adapter.secondsToFrame(2.002, fps) },
        // middle phrase deleted — second "Ship" anchors later with explicit word_id
        { word_id: "w_ship_2", text: "Ship", source_seconds: 4.5045, frame: adapter.secondsToFrame(4.5045, fps) },
        { word_id: "w_learn", text: "Learn", source_seconds: 5.3387, frame: adapter.secondsToFrame(5.3387, fps) },
      ],
    },
  };

  const { props } = adapter.adaptFixtureToEditProps({
    doc: { ...fixtureDoc, fps },
    expected: repeatedExpected,
    sourceSrc: "source.mp4",
  });

  const anchors = props.doc.graphics[0].anchors;
  assert.deepEqual(
    anchors.map((a) => a.word_id),
    ["w_ship_1", "w_ship_2", "w_learn"],
  );
  assert.deepEqual(
    anchors.map((a) => a.frame),
    [60, 135, 160],
  );
  // Zero drift round-trip check
  assert.ok(Math.abs(adapter.frameToSeconds(60, fps) - 2.002) < 0.001);
});

test("applyLookToProps switches original / quiet / illustrated non-destructively", () => {
  const { props } = adapter.adaptFixtureToEditProps({
    doc: fixtureDoc,
    expected: fixtureExpected,
    sourceSrc: "source.mp4",
    brollUrls: { proof: "proof.mp4" },
  });

  const original = adapter.applyLookToProps(props, "original");
  const quiet = adapter.applyLookToProps(props, "quiet");
  const illustrated = adapter.applyLookToProps(props, "illustrated");

  for (const variant of [original, quiet, illustrated]) {
    assert.equal(variant.sourceSrc, props.sourceSrc);
    assert.equal(variant.doc.duration, props.doc.duration);
    assert.equal(variant.doc.fps, props.doc.fps);
    assert.equal(variant.doc.captions.length, props.doc.captions.length);
  }

  assert.equal(original.studioLayers.captions, false);
  assert.equal(original.studioLayers.graphics, false);
  assert.equal(original.studioLayers.broll, false);

  assert.equal(quiet.studioLayers.captions, true);
  assert.equal(quiet.styleId, "p3");
  assert.equal(quiet.studioLayers.graphics, false);
  assert.equal(quiet.studioLayers.backdrops, false);
  assert.equal(quiet.studioLayers.broll, false);

  assert.equal(illustrated.studioLayers.captions, true);
  assert.equal(illustrated.studioLayers.graphics, true);
  assert.equal(illustrated.studioLayers.backdrops, true);
  assert.equal(illustrated.studioLayers.broll, true);
});

test("exact rational cut mapping matches canonical cases.json vectors (30000/1001 fps)", () => {
  const cut = fixtureCases.cut;
  const mapped = adapter.mapWordsThroughCuts(cut.words, cut.keep_ms, cut.fps);
  for (let i = 0; i < cut.words.length; i += 1) {
    assert.equal(mapped[i].frame, cut.words[i].frame, `word ${cut.words[i].id}`);
    assert.equal(mapped[i].source_ms, cut.words[i].source_ms);
    assert.equal(
      adapter.mapSourceMsToFrame(cut.words[i].source_ms, cut.keep_ms, cut.fps),
      cut.words[i].frame,
    );
  }
  const anchorWord = mapped.find((w) => w.id === cut.anchor);
  assert.equal(anchorWord?.frame, cut.expected_reveal);

  // Deleted middle span returns null; partial span maps cleanly across cut
  assert.equal(adapter.mapSourceIntervalToFrames(1000, 2000, cut.keep_ms, cut.fps), null);
  assert.deepEqual(adapter.mapSourceIntervalToFrames(0, 3000, cut.keep_ms, cut.fps), [0, 60]);
});
