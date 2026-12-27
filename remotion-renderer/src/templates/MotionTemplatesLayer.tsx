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

/**
 * Renders the motion v2 cues above the camera stage and below captions.
 * `caption_kinetic` cues are handled by the continuous CaptionKinetic lane.
 */
export const MotionTemplatesLayer: React.FC<{
  cues: EditMotionCue[];
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cues, design, t, fps }) => {
  if (!Array.isArray(cues) || cues.length === 0) return null;
  const active = cues
    .filter((cue) => {
      if (!cue || typeof cue !== "object") return false;
      const t0 = Number(cue.t0);
      const t1 = Number(cue.t1);
      if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) return false;
      if (cue.template === "caption_kinetic") return false;
      return t >= t0 - 0.001 && t < t1 + 0.001;
    })
    .sort((a, b) => Number(a.t0) - Number(b.t0) || String(a.id || "").localeCompare(String(b.id || "")));

  if (active.length === 0) return null;

  return (
    <>
      {active.map((cue, idx) => {
        const key = `motion-cue-${cue.id ?? idx}-${cue.t0}`;
        switch (cue.template) {
          case "hook_flash":
            return <HookFlash key={key} cue={cue} design={design} t={t} />;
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
          default:
            return <FullscreenScene key={key} cue={cue} design={design} t={t} fps={fps} />;
        }
      })}
    </>
  );
};
