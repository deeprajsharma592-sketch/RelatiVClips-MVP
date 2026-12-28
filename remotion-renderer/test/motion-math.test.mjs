import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const bundled = await build({
  entryPoints: [path.join(rootDir, "src", "templates", "motion-math.ts")],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
});
const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
const m = await import(modUrl);

test("parseNumericValue counts up while preserving exact prefix and unit suffix", () => {
  const bags = m.parseNumericValue("8 bags");
  assert.equal(bags.numeric, true);
  assert.equal(bags.formatAt(0), "0 bags");
  assert.equal(bags.formatAt(0.5), "4 bags");
  assert.equal(bags.formatAt(1), "8 bags");

  const pct = m.parseNumericValue("90%");
  assert.equal(pct.formatAt(0.5), "45%");
  assert.equal(pct.formatAt(1), "90%");

  const money = m.parseNumericValue("$1,200");
  assert.equal(money.formatAt(0.5), "$600");
  assert.equal(money.formatAt(1), "$1,200");

  const decimal = m.parseNumericValue("3.5x");
  assert.equal(decimal.formatAt(1), "3.5x");
  assert.equal(decimal.formatAt(0.5), "1.8x");

  const word = m.parseNumericValue("DOUBLE");
  assert.equal(word.numeric, false);
  assert.equal(word.formatAt(0.3), "DOUBLE");
});

test("splitBalancedLines wraps quotes into predictable lines", () => {
  const lines = m.splitBalancedLines("you do not have a distribution problem", 24);
  assert.ok(lines.length >= 2);
  assert.equal(lines.join(" "), "you do not have a distribution problem");
  for (const line of lines) assert.ok(line.length <= 28);
  assert.deepEqual(m.splitBalancedLines("", 24), []);
});

test("itemEntries reads cue.items, slot labels and reveal times", () => {
  const cue = {
    id: "c1",
    template: "list_reveal",
    t0: 2,
    t1: 6,
    slots: { title: "three things", item_1: "one", item_2: "two", item_3: "three" },
    items: [
      { slot: "item_1", label: "one", t: 2.0 },
      { slot: "item_2", label: "two", t: 3.1, emphasis: true },
      { slot: "item_3", label: "three", t: 4.2 },
    ],
    reveals: [{ slot: "item_3", word_id: "w9", t: 4.25 }],
  };
  const fromItems = m.itemEntries(cue, 0.085);
  assert.equal(fromItems.length, 3);
  assert.deepEqual(fromItems.map((x) => x.label), ["one", "two", "three"]);
  assert.equal(fromItems[1].emphasis, true);
  assert.equal(fromItems[2].t, 4.2);

  const fromSlots = m.itemEntries(
    { id: "c2", template: "list_reveal", t0: 1, t1: 4, slots: cue.slots, reveals: cue.reveals },
    0.1,
  );
  assert.equal(fromSlots.length, 3);
  assert.equal(fromSlots[0].t, 1);
  assert.equal(fromSlots[1].t, 1.1);
  assert.equal(fromSlots[2].t, 4.25);
});

test("revealTimeFor matches case-insensitively and falls back", () => {
  const cue = {
    t0: 1,
    t1: 5,
    reveals: [{ slot: "left_value", t: 1.25 }],
    items: [{ slot: "right", label: "b", t: 2.5 }],
  };
  assert.equal(m.revealTimeFor(cue, ["LEFT_VALUE"], 0), 1.25);
  assert.equal(m.revealTimeFor(cue, ["right_value", "right"], 0), 2.5);
  assert.equal(m.revealTimeFor(cue, ["missing"], 3.3), 3.3);
});

test("withAlpha and fitDisplayFontSize stay in safe ranges", () => {
  assert.equal(m.withAlpha("#FFD233", 0.5), "rgba(255, 210, 51, 0.5)");
  assert.equal(m.withAlpha("#fff", 1), "rgba(255, 255, 255, 1)");
  const size = m.fitDisplayFontSize("the commitment", 372, 106, 46);
  assert.ok(size >= 46 && size <= 106);
  assert.equal(m.fitDisplayFontSize("90%", 840, 196, 96), 196);
});
