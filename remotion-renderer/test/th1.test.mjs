import assert from "node:assert/strict";
import test from "node:test";
import {build} from "esbuild";
import {fileURLToPath} from "node:url";

const bundle = await build({
  entryPoints: [fileURLToPath(new URL("../src/th1-math.ts", import.meta.url))],
  bundle: true, write: false, format: "esm", platform: "node",
});
const {th1Shot, th1Captions, titleLines, easeOut, th1Sprite, th1SpriteFrame} = await import(
  "data:text/javascript;base64," + Buffer.from(bundle.outputFiles[0].text).toString("base64")
);

const plan = {
  runs: [
    {layout: "split", t0: 0, t1: 1.51, beats: [{t: 0, asset: "screen"}]},
    {layout: "bubble", t0: 1.51, t1: 3, beats: [{t: 1.51, asset: "screen"}, {t: 2.35, asset: "photo"}]},
    {layout: "insert", t0: 3, t1: 4, beats: [{t: 3, asset: "screen"}]},
    {layout: "face", t0: 4, t1: 5, beats: [{t: 4, asset: null}]},
  ],
  words: [
    {text: "The", start: 0, end: .1}, {text: "promise.", start: .11, end: .5},
    {text: "Now", start: .55, end: 1}, {text: "see", start: 1.45, end: 1.51},
    {text: "this", start: 1.51, end: 2},
  ],
};
const urls = {screen: "/capture.mp4", photo: "/demo.png"};

test("TH1 rounds absolute boundaries and keeps playback continuous during a layout change", () => {
  assert.equal(th1Shot(plan, 44, 30, urls).layout, "split");
  const bubble = th1Shot(plan, 45, 30, urls);
  assert.equal(bubble.layout, "bubble");
  assert.equal(bubble.from, 0);
  assert.equal(th1Shot(plan, 71, 30, urls).src, "/demo.png");
  assert.equal(th1Shot(plan, 92, 30, urls).from, 90);
  assert.equal(th1Shot(plan, 120, 30, urls).layout, "face");
  assert.equal(th1Shot(plan, 150, 30, urls), null);
});

test("TH1 refuses missing and inherited media references", () => {
  for (const map of [undefined, {}, Object.create(urls)]) {
    for (const frame of [1, 56, 98]) {
      assert.equal(th1Shot(plan, frame, 30, map).layout, "face");
      assert.ok(!th1Shot(plan, frame, 30, map).src);
    }
  }
});

test("TH1 respects punctuation, pauses and shot boundaries without losing words", () => {
  const groups = th1Captions(plan);
  assert.deepEqual(groups.map(c => c.text), ["The promise.", "Now", "see", "this"]);
  assert.equal(groups[0].end, .55);
  assert.ok(groups[1].end < 1.45);
  assert.equal(groups[2].end, groups[3].start);
  assert.equal(plan.words[0].text, "The");
});

test("TH1 resolves an intact headline and decelerates to rest", () => {
  const text = "When a message becomes a promise";
  assert.equal(titleLines(text).join(" "), text);
  assert.deepEqual(titleLines("Promise"), ["", "Promise"]);
  assert.equal(easeOut(-1), 0);
  assert.equal(easeOut(2), 1);
  assert.ok(easeOut(.5) > .8);
});

test("TH1 picks grounded 3D icons and a deterministic rotation frame", () => {
  assert.equal(th1Sprite("Paper records", "pipeline", "How small shops keep track"), "paper");
  assert.equal(th1Sprite("Phone calls", "pipeline", "How small shops keep track"), "phone");
  assert.equal(th1Sprite("Memory", "pipeline", "How small shops keep track"), "brain");
  assert.equal(th1Sprite("YETA", "pipeline", "A voice-first delivery ledger"), "ledger");
  assert.equal(th1Sprite("Privacy", "pipeline", "A voice-first delivery ledger"), "shield");
  assert.equal(th1Sprite("Voice input", "pipeline", "A voice-first delivery ledger"), "voice");
  assert.equal(th1Sprite("Customers", "audience"), "person");
  assert.equal(th1Sprite("Forgotten order", "chapters", "One clear promise"), "warning");
  assert.equal(th1Sprite("Trust", "chapters"), "shield");
  assert.equal(th1Sprite("Ask for feedback", "chapters", "One clear promise"), "chat");
  assert.equal(th1SpriteFrame(-1), 0);
  assert.equal(th1SpriteFrame(0), 0);
  assert.equal(th1SpriteFrame(.82), 19);
  assert.equal(th1SpriteFrame(3), 19);
  let previous = -1;
  for (let elapsed = 0; elapsed <= 1; elapsed += .05) {
    const frame = th1SpriteFrame(elapsed);
    assert.ok(frame >= previous && frame <= 19);
    previous = frame;
  }
});
