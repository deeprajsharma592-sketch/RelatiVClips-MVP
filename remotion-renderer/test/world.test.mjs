import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { createRequire } from "node:module";
const bundle = await build({
  entryPoints: ["src/ExplainerWorld.tsx"],
  bundle: true,
  write: false,
  external: ["react"],
  platform: "node",
  format: "cjs",
});
const target = {};
new Function("module", "require", bundle.outputFiles[0].text)(
  target,
  createRequire(import.meta.url),
);
const { worldFor, paintWorld } = target.exports;
test("scene selection follows speech before fallback sequence", () => {
  assert.equal(worldFor("cell biology", 0), "helix");
  assert.equal(worldFor("CPU", 1), "processor");
  assert.equal(worldFor("अंतरिक्ष में ग्रह", 2), "orbit");
  assert.equal(new Set([0, 1, 2].map((i) => worldFor("open", i))).size, 3);
});
test("camera projects finite, repeatable geometry on arbitrary seeks", () => {
  function frame(world, p) {
    const ops = [];
    const canvas = new Proxy(
      {},
      {
        get:
          (_, key) =>
          (...args) => {
            for (const v of args)
              if (typeof v === "number") assert.ok(Number.isFinite(v));
            if (key === "arc") assert.ok(args[2] > 0);
            ops.push([key, ...args]);
            return { addColorStop() {} };
          },
      },
    );
    paintWorld(canvas, world, p, 122);
    return ops;
  }
  for (const world of ["helix", "orbit", "processor"]) {
    const last = frame(world, 1);
    assert.notDeepEqual(last, frame(world, 0));
    assert.deepEqual(last, frame(world, 1));
  }
});
