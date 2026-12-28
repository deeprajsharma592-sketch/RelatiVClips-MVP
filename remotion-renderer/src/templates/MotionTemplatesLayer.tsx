import React from "react";
import type { EditMotionCue } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import { HookFlash } from "./HookFlash";
import { BigNumber } from "./BigNumber";
import { ListReveal } from "./ListReveal";
import { ComparisonFullscreen } from "./ComparisonFullscreen";
import { FullscreenScene } from "./FullscreenScene";
import { QuoteTagline } from "./QuoteTagline";
import { EndCardCta } from "./EndCardCta";
import { BehindHead } from "./BehindHead";
import { CalloutAnnotation } from "./CalloutAnnotation";
import { IdentityPlate } from "./IdentityPlate";
import { ProgressRail } from "./ProgressRail";
import { SceneTransition } from "./SceneTransition";
import { BrandSting } from "./BrandSting";
import { PictureUrlsContext } from "./PictureAssets";

function isActiveCue(cue: EditMotionCue, t: number): boolean {
  if (!cue || typeof cue !== "object") return false;
  const t0 = Number(cue.t0);
  const t1 = Number(cue.t1);
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) return false;
  if (cue.template === "caption_kinetic") return false;
  return t >= t0 - 0.001 && t < t1 + 0.001;
}

/**
 * Renders the motion v2/v3 cues. `overlay` (default) draws above the camera
 * stage and below captions; `stage` draws matte-gated `behind_head` backdrops
 * inside the camera stage below the speaker cutout.
 */
export const MotionTemplatesLayer: React.FC<{
  cues: EditMotionCue[];
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
  mode?: "overlay" | "stage";
  imageUrls?: Record<string, string>;
}> = ({ cues, design, t, fps, mode = "overlay", imageUrls = {} }) => {
  if (!Array.isArray(cues) || cues.length === 0) return null;
  const active = cues
    .filter((cue) => {
      if (!isActiveCue(cue, t)) return false;
      if (mode === "stage") {
        return cue.template === "behind_head" && String(cue.placement || "") === "behind_head";
      }
      // Overlay renders everything else; behind_head cues reach overlay only
      // when no speaker matte is available (full-screen typographic fallback).
      return true;
    })
    .sort((a, b) => Number(a.t0) - Number(b.t0) || String(a.id || "").localeCompare(String(b.id || "")));

  if (active.length === 0) return null;

  return (
    <PictureUrlsContext.Provider value={imageUrls}>
      {active.map((cue, idx) => {
        const key = `motion-cue-${mode}-${cue.id ?? idx}-${cue.t0}`;
        switch (cue.template) {
          case "hook_flash":
            return <HookFlash key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "big_number":
            return <BigNumber key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "list_reveal":
            return <ListReveal key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "comparison_fullscreen":
            return <ComparisonFullscreen key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "fullscreen_scene":
          case "chapter_card":
            return <FullscreenScene key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "quote_tagline":
            return <QuoteTagline key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "end_card_cta":
            return <EndCardCta key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "behind_head":
            return (
              <BehindHead
                key={key}
                cue={cue}
                design={design}
                t={t}
                fps={fps}
                mode={mode === "stage" ? "behind" : "fullscreen"}
              />
            );
          case "callout_annotation":
            return <CalloutAnnotation key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "identity_plate":
            return <IdentityPlate key={key} cue={cue} design={design} t={t} />;
          case "progress_rail":
            return <ProgressRail key={key} cue={cue} design={design} t={t} />;
          case "scene_transition":
            return <SceneTransition key={key} cue={cue} design={design} t={t} fps={fps} />;
          case "brand_sting":
            return <BrandSting key={key} cue={cue} design={design} t={t} fps={fps} />;
          default:
            return <FullscreenScene key={key} cue={cue} design={design} t={t} fps={fps} />;
        }
      })}
    </PictureUrlsContext.Provider>
  );
};
