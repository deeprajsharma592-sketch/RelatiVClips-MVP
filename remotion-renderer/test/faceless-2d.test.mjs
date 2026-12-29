import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const rendererDir = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
const srcDir = path.join(rendererDir, "src");

const readSrc = (relPath) => readFileSync(path.join(rendererDir, relPath), "utf8");

test("FacelessComposition uses pure 2D and never imports or renders ExplainerWorld", () => {
  const facelessSrc = readSrc("src/FacelessComposition.tsx");
  assert.doesNotMatch(facelessSrc, /ExplainerWorld/);
  assert.match(facelessSrc, /data-faceless-mode/);
  assert.match(facelessSrc, /dir=\{rtl \? "rtl" : "ltr"\}/);
  assert.match(facelessSrc, /"noir_thriller"/);
  assert.match(facelessSrc, /"cutaway_explainer"/);
  assert.match(facelessSrc, /"editorial_collage"/);

  for (const field of [
    "visual_bible",
    "keyframes",
    "crop",
    "focus",
    "overlay",
    "choice_card",
    "is_punch_in",
  ]) {
    assert.match(facelessSrc, new RegExp(`\\b${field}\\??:`), `missing ${field}`);
  }

  assert.match(facelessSrc, /mode === "cutaway_explainer" \|\| mode === "3d_explainer"/);
  assert.match(facelessSrc, /return "noir_thriller"/);
  assert.match(facelessSrc, /data-active-word/);
  assert.match(facelessSrc, /#FFE537/);
  assert.match(facelessSrc, /#2546D8/);
});

test("PhotoScene supports pure-2D crop, overlays, choice cards, and safe stagedPhoto lookup", () => {
  const photoSrc = readSrc("src/PhotoScene.tsx");
  assert.match(photoSrc, /Object\.hasOwn\(urls, asset\)/);
  assert.match(photoSrc, /https\?:/);
  assert.match(photoSrc, /data:/);
  assert.match(photoSrc, /blob:/);
  assert.match(photoSrc, /file:/);

  for (const prop of [
    "styleMode",
    "crop",
    "focus",
    "cameraMove",
    "overlay",
    "choiceCard",
    "accentColor",
    "highlightColor",
  ]) {
    assert.match(photoSrc, new RegExp(`\\b${prop}\\??:`), `missing prop ${prop}`);
  }

  for (const move of [
    "push_in",
    "pull_out",
    "pan_left",
    "pan_right",
    "drift_up",
    "punch_in",
  ]) {
    assert.match(photoSrc, new RegExp(`case "${move}"`), `missing move ${move}`);
  }

  for (const kind of ["stamp", "stat", "pointer", "quote"]) {
    assert.match(photoSrc, new RegExp(`"${kind}"`), `missing overlay kind ${kind}`);
  }

  assert.match(photoSrc, /grain_noise_256\.png/);
  assert.match(photoSrc, /data-riv-choice-card/);
  assert.match(photoSrc, /data-photo-mode="editorial_collage"/);
  assert.match(photoSrc, /data-photo-mode=\{effectiveMode\}/);
});

test("render.mjs allows optional sourceSrc for audio-only or still-based Faceless renders", () => {
  const renderSrc = readSrc("scripts/render.mjs");
  assert.match(renderSrc, /if \(rawProps\.sourceSrc\)/);
  assert.match(renderSrc, /sourceSrc:\s*sourceToken\s*\?\s*resolveTokenUrl\(sourceToken\)\s*:\s*""/);
  assert.match(renderSrc, /if \(!sourceToken\) throw new Error/);
});

test("Faceless renderer files have zero Three.js or WebGL imports", () => {
  for (const relPath of [
    "src/FacelessComposition.tsx",
    "src/PhotoScene.tsx",
    "src/EditorialCollage.tsx",
  ]) {
    const content = readSrc(relPath);
    assert.doesNotMatch(content, /from\s+["']three(?:\/|["'])/i, relPath);
    assert.doesNotMatch(content, /require\(\s*["']three(?:\/|["'])/i, relPath);
    assert.doesNotMatch(content, /\bTHREE\b/, relPath);
  }
  assert.ok(readFileSync(path.join(srcDir, "ExplainerWorld.tsx"), "utf8").length > 0);
});
