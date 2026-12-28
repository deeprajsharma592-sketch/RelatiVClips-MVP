import { cpSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const outDir = path.resolve(process.env.REMOTION_BUNDLE_DIR || path.join(rootDir, ".bundle"));
const entryPoint = path.join(rootDir, "src", "index.ts");

if (!existsSync(entryPoint)) {
  throw new Error(`Missing Remotion entry point: ${entryPoint}`);
}

// Sync the hidden server-side motion asset library into the Remotion public
// folder so templates can reference textures/icons via staticFile().
const motionAssetsSrc = path.resolve(rootDir, "..", "assets", "motion");
const motionAssetsDest = path.join(rootDir, "public", "assets", "motion");
if (existsSync(motionAssetsSrc)) {
  cpSync(motionAssetsSrc, motionAssetsDest, { recursive: true });
  console.log(`[remotion] synced motion assets -> ${motionAssetsDest}`);
}

console.log(`[remotion] bundling ${entryPoint} -> ${outDir}`);
await bundle({
  entryPoint,
  outDir,
  webpackOverride: (config) => config,
});
console.log("[remotion] bundle ready");
