import { useEffect, useState } from "react";
import { continueRender, delayRender, staticFile } from "remotion";
import type { ResolvedMotionDesign } from "./tokens";

/**
 * Embeds the two RelatiV motion fonts (Anton display + Inter text) from
 * `public/fonts` and blocks rendering until the headless browser has them.
 * This keeps Linux server renders on Anton/Inter instead of a system fallback.
 */

interface FontFaceSpec {
  family: string;
  file: string;
  weight: string;
}

const EMBEDDED_FILES = new Set(["Anton-Regular.ttf", "Inter-ExtraBold.ttf", "Inter-Bold.ttf"]);
const STYLE_ID = "relativ-motion-fonts";

function basename(filePath: string): string {
  const parts = String(filePath || "").split(/[\\/]/);
  return parts[parts.length - 1] || "";
}

function resolveEmbeddedFile(family: string, requested: string, fallback: string): string {
  const base = basename(requested);
  if (EMBEDDED_FILES.has(base)) return base;
  const norm = family.toLowerCase();
  if (norm.includes("anton")) return "Anton-Regular.ttf";
  if (norm.includes("inter")) return fallback.includes("Inter") ? basename(fallback) : "Inter-ExtraBold.ttf";
  return base && EMBEDDED_FILES.has(base) ? base : "Anton-Regular.ttf";
}

export function motionFontSpecs(design: ResolvedMotionDesign): FontFaceSpec[] {
  const displayFamily = design.fonts.display;
  const textFamily = design.fonts.text;
  const displayFile = resolveEmbeddedFile(
    displayFamily,
    design.fonts.display_file,
    "Anton-Regular.ttf",
  );
  const textFile = resolveEmbeddedFile(textFamily, design.fonts.text_file, "Inter-ExtraBold.ttf");
  const specs: FontFaceSpec[] = [
    { family: displayFamily, file: displayFile, weight: "400" },
    { family: textFamily, file: textFile, weight: "800" },
  ];
  if (textFamily.toLowerCase().includes("inter")) {
    specs.push({ family: textFamily, file: "Inter-Bold.ttf", weight: "700" });
  }
  return specs;
}

function ensureFontStyles(design: ResolvedMotionDesign): void {
  if (typeof document === "undefined") return;
  const existing = document.getElementById(STYLE_ID);
  if (existing) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = motionFontSpecs(design)
    .map(
      (spec) =>
        `@font-face{font-family:"${spec.family}";src:url("${staticFile(
          `fonts/${spec.file}`,
        )}") format("truetype");font-weight:${spec.weight};font-style:normal;font-display:block;}`,
    )
    .join("\n");
  document.head.appendChild(style);
}

export function useMotionFonts(design: ResolvedMotionDesign, enabled: boolean): void {
  const [handle] = useState<number | null>(() =>
    enabled ? delayRender("RelatiV motion fonts") : null,
  );
  const fontKey = `${design.fonts.display}|${design.fonts.text}|${design.fonts.display_file}|${design.fonts.text_file}`;

  useEffect(() => {
    if (!enabled || handle === null) return;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      continueRender(handle);
    };
    try {
      ensureFontStyles(design);
      if (typeof document === "undefined" || !document.fonts) {
        finish();
        return;
      }
      const specs = motionFontSpecs(design);
      const loads = specs.map((spec) =>
        document.fonts.load(`${spec.weight} 32px "${spec.family}"`, "RELATIV 0123456789"),
      );
      Promise.all(loads)
        .then(() => document.fonts.ready)
        .then(finish)
        .catch(finish);
    } catch {
      finish();
    }
    // fontKey captures the only design fields this hook depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, handle, fontKey]);
}
