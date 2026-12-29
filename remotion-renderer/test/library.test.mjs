import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import React from "react";

const catalog = JSON.parse(
  readFileSync(new URL("../../shared/edit-library.json", import.meta.url)),
);
const { outputFiles } = await build({
  entryPoints: ["src/library/index.tsx"],
  bundle: true,
  write: false,
  external: ["react"],
  platform: "node",
  format: "cjs",
});
const target = {};
new Function("module", "require", outputFiles[0].text)(
  target,
  createRequire(import.meta.url),
);
const { MotionAccent } = target.exports;
const render = (id, frame, text = "Growth") =>
  renderToStaticMarkup(
    React.createElement(MotionAccent, {
      id,
      frame,
      fps: 30,
      duration: 60,
      color: "#23aeef",
      text,
    }),
  );
test("100 catalog treatments are supported, animated and seekable", () => {
  const frames = new Set();
  for (const { id } of catalog) {
    const a = render(id, 7),
      b = render(id, 17);
    assert.match(a, /<svg/);
    assert.doesNotMatch(a, /NaN|Infinity/);
    assert.notEqual(a, b);
    assert.equal(a, render(id, 7));
    frames.add(a.replace(/data-motion-accent="[^"]*"/, ""));
  }
  assert.equal(frames.size, 100);
});
test("invalid or inactive cues render nothing", () => {
  for (const frame of [-1, 60, NaN])
    assert.equal(render("chat-fold", frame), "");
  for (const id of ["", "chat-test", "chat-iris-1", "unknown-iris"])
    assert.equal(render(id, 12), "");
});

test("chart accents follow the supplied phrase", () => {
  assert.match(
    render("donut-iris", 22, "Market share 12.5%"),
    /stroke-dasharray="0.125 1"/,
  );
  assert.match(render("trend-fold", 22, "Sales declined"), /scale\(1 -1\)/);
});
