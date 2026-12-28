import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const srcDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");

test("RelatiVEditComposition dispatches TH1, TH2, TH3 and Faceless compositions", () => {
  const rootSrc = readFileSync(path.join(srcDir, "RelatiVEditComposition.tsx"), "utf8");
  assert.match(rootSrc, /TH1Composition/);
  assert.match(rootSrc, /TH2Composition/);
  assert.match(rootSrc, /TH3Composition/);
  assert.match(rootSrc, /FacelessComposition/);

  const th2Src = readFileSync(path.join(srcDir, "TH2Composition.tsx"), "utf8");
  assert.match(th2Src, /#003BEE/);
  assert.match(th2Src, /Playfair Display/);

  const facelessSrc = readFileSync(path.join(srcDir, "FacelessComposition.tsx"), "utf8");
  assert.match(facelessSrc, /data-faceless-mode/);
  assert.match(facelessSrc, /dir=\{rtl \? "rtl" : "ltr"\}/);
});
