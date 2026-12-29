import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { createRequire } from "node:module";
const bundle = await build({
  entryPoints: ["src/EditorialCollage.tsx"],
  bundle: true,
  write: false,
  external: ["react", "remotion"],
  platform: "node",
  format: "cjs",
});
const target = {};
new Function("module", "require", bundle.outputFiles[0].text)(
  target,
  createRequire(import.meta.url),
);
const { illustration } = target.exports;
test("editorial art uses spoken proportions and never invents a missing share", () => {
  assert.deepEqual(illustration("Save 25.5% of your time"), {
    type: "share",
    value: 25.5,
  });
  for (const text of ["200% growth", "-50%", "No data"])
    assert.notEqual(illustration(text, "animated_chart").type, "share");
  assert.equal(illustration("Your money").type, "coins");
  assert.equal(illustration("Your time").type, "clock");
  assert.equal(illustration("A line", "highlighter_quote").type, "quote");
});
