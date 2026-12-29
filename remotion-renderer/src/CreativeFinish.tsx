import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  cancelRender,
  continueRender,
  delayRender,
  staticFile,
  useVideoConfig,
} from "remotion";

import type { EditStyleOverrides, LibraryCue } from "./types";

type Cue = Pick<LibraryCue, "start" | "end" | "sound">;
type Speech = readonly { start: number; end: number }[];
type Props = {
  creative: NonNullable<EditStyleOverrides["creative"]>;
  cues: readonly Cue[];
  muted: boolean;
  speech?: Speech;
};

// Ramp down over 80 ms and recover over 180 ms. Leave the voice track untouched.
export function speechGain(seconds: number, speech?: Speech) {
  let gain = 1;
  for (const { start, end } of speech ?? []) {
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue;
    const ramp = Math.max(0, (start - seconds) / 0.08, (seconds - end) / 0.18);
    gain = Math.min(gain, 0.6 + 0.4 * ramp);
    if (!ramp) break;
  }
  return gain;
}

// [seconds, peak lead, trim]. Each pair of locally synthesized one-shots has
// headroom for the dialogue mix. Align a sweep's peak with the visual landing.
const foley = {
  whoosh: [0.36, 0.19, 0.23],
  hit: [0.29, 0, 0.15],
  paper: [0.32, 0.065, 0.2],
  click: [0.11, 0, 0.17],
  tick: [0.09, 0, 0.12],
  shutter: [0.28, 0.03, 0.16],
  pop: [0.16, 0, 0.13],
  rise: [0.5, 0.41, 0.22],
};
export function soundPlan(
  cues: readonly Cue[],
  level: string | undefined,
  fps: number,
  frames: number,
) {
  const tracks: { file: string; from: number; count: number; gain: number }[] =
    [];
  if (level !== "soft" && level !== "full") return tracks;
  const variants = new Map<string, number>();
  let last = -Infinity;
  for (const cue of [...cues].sort((a, b) => a.start - b.start)) {
    if (
      !Object.hasOwn(foley, cue.sound) ||
      !Number.isFinite(cue.start) ||
      !Number.isFinite(cue.end) ||
      cue.start < 0 ||
      cue.end <= cue.start ||
      cue.start * fps >= frames
    )
      continue;
    const [seconds, lead, trim] = foley[cue.sound as keyof typeof foley];
    const from = Math.max(0, Math.round((cue.start - lead) * fps));
    const count = Math.min(
      frames - from,
      Math.ceil(seconds * fps),
      Math.ceil(cue.end * fps) - from,
    );
    // Suppress clutter near rapid cuts and attenuate closely spaced accents.
    const gap = (from - last) / fps;
    if (gap < 0.55 || count < 2) continue;
    const variant = variants.get(cue.sound) ?? 0;
    tracks.push({
      file: "foley/" + cue.sound + variant + ".m4a",
      from,
      count,
      gain: trim * (level === "soft" ? 0.48 : 1) * (gap < 1.2 ? 0.72 : 1),
    });
    variants.set(cue.sound, 1 - variant);
    last = from;
  }
  return tracks;
}

const headline = {
  modern: "Inter",
  editorial: "Playfair Display",
  display: "Anton",
};
function Typography({ font }: { font?: string }) {
  const [handle] = useState(() => delayRender("Load editorial face"));
  useEffect(() => {
    document.fonts
      .load('700 48px "Playfair Display"')
      .then(() => continueRender(handle), cancelRender);
  }, [handle]);
  const family =
    font && Object.hasOwn(headline, font)
      ? headline[font as keyof typeof headline]
      : undefined;
  // Only override large titles. Preserve supporting text and language-specific stacks.
  const scope =
    '[data-riv-finish="true"]:has(> [data-title-face="' + family + '"])';
  return (
    <>
      <style>{`@font-face{font-family:"Playfair Display";src:url("${staticFile("fonts/PlayfairDisplay-Variable.ttf")}") format("truetype");font-weight:400 900;font-display:block;}
      ${family ? `${scope} [data-riv-title] {font-family:"${family}",Inter,sans-serif!important;}` : ""}`}</style>
      <span hidden data-title-face={family} />
    </>
  );
}

export function CreativeFinish({ creative, cues, muted, speech }: Props) {
  const { fps, durationInFrames, width } = useVideoConfig();
  const paper = creative.texture === "paper";
  const grid = creative.texture === "grid";
  const grain = creative.texture === "grain";
  const step = width / 18;
  const tracks = muted
    ? []
    : soundPlan(cues, creative.sound, fps, durationInFrames);
  return (
    <>
      <Typography font={creative.font} />
      {(paper || grid || grain) && (
        <AbsoluteFill
          style={{
            pointerEvents: "none",
            zIndex: 100,
            // The grain tile already carries 9% alpha. Normal blending also
            // leaves a visible weave on solid black and white plates.
            opacity: grid ? 0.17 : paper ? 0.45 : 0.52,
            backgroundImage: grid
              ? "linear-gradient(#9099ac 1px,transparent 1px),linear-gradient(90deg,#9099ac 1px,transparent 1px)"
              : (paper
                  ? "repeating-linear-gradient(6deg,#b7793818 0 1px,transparent 1px 3px),"
                  : "") +
                'url("' +
                staticFile("assets/motion/textures/grain_noise_256.png") +
                '")',
            backgroundSize: grid
              ? step + "px " + step + "px"
              : width * (paper ? 0.35 : 0.21) + "px",
            backgroundColor: paper ? "#e3d3af31" : undefined,
          }}
        />
      )}
      {tracks.map(({ from, file, gain, count }) => (
        <Sequence key={from} from={from} durationInFrames={count} layout="none">
          <Audio
            src={staticFile(file)}
            volume={(frame) =>
              gain * speechGain((from + frame) / fps, speech) *
              Math.min(1, Math.max(0, (count - frame) / 2))
            }
          />
        </Sequence>
      ))}
    </>
  );
}
