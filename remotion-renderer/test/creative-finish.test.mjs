import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const bundle = await build({
  entryPoints: ["src/CreativeFinish.tsx"],
  platform: "node",
  format: "cjs",
  write: false,
  bundle: true,
  packages: "external",
});
const module = { exports: {} };
new Function("require", "module", bundle.outputFiles[0].text)(require, module);
const { soundPlan } = module.exports;
const cue = (sound, start = 1, end = 2) => ({ sound, start, end });

test("cue mix aligns transients and swaps takes without mutating the plan", () => {
  const plan = [cue("whoosh", 3, 4), cue("whoosh"), cue("pop", 1.01)];
  const tracks = soundPlan(plan, "full", 30, 120);
  assert.deepEqual(
    tracks.map((t) => t.file),
    ["foley/whoosh0.m4a", "foley/whoosh1.m4a"],
  );
  assert.equal(tracks[0].from, 24);
  assert.equal(plan[0].start, 3);
  assert.ok(soundPlan(plan, "soft", 30, 120)[0].gain < tracks[0].gain);
  assert.deepEqual(soundPlan(plan, "off", 30, 120), []);
});

test("bounds effects to actual clip and rejects untrusted paths and times", () => {
  const tracks = soundPlan(
    [
      cue("hit", 0, 0.1),
      cue("click", 0.9, 1.2),
      cue("../other"),
      cue("toString"),
      cue("pop", NaN),
    ],
    "full",
    30,
    30,
  );
  assert.equal(tracks.length, 2);
  assert.equal(tracks[0].count, 3);
  assert.equal(tracks[1].count, 3);
  assert.ok(
    tracks[1].gain <
      soundPlan([cue("click", 0.9, 1.2)], "full", 30, 30)[0].gain,
  );
});

test("all eight effects ship with two distinct original takes and Playfair has a license", () => {
  for (const s of [
    "rise",
    "tick",
    "click",
    "paper",
    "whoosh",
    "hit",
    "shutter",
    "pop",
  ]) {
    const tracks = soundPlan([cue(s), cue(s, 3, 4)], "full", 30, 120);
    assert.equal(tracks.length, 2);
    const data = tracks.map((t) => readFileSync("public/" + t.file));
    assert.notDeepEqual(data[0], data[1]);
  }
  assert.match(
    readFileSync("public/fonts/OFL-PlayfairDisplay.txt", "utf8"),
    /Open Font License/i,
  );
  assert.ok(
    readFileSync("public/fonts/PlayfairDisplay-Variable.ttf").length > 100000,
  );
});

test("speech ducks only the effects with smoothed attack and recovery", () => {
  const { speechGain } = module.exports;
  const speech = [{ start: 1, end: 2 }, { start: 2.03, end: 3 }];
  assert.equal(speechGain(1), 1);
  assert.equal(speechGain(0.5, speech), 1);
  assert.ok(Math.abs(speechGain(0.96, speech) - 0.8) < 1e-6);
  assert.equal(speechGain(1.5, speech), 0.6);
  assert.ok(speechGain(2.02, speech) < 0.65);
  assert.ok(Math.abs(speechGain(3.09, speech) - 0.8) < 1e-6);
  assert.equal(speechGain(3.2, speech), 1);
});
