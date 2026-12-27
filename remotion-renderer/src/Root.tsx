import React from "react";
import { Composition } from "remotion";
import { RelatiVEditComposition } from "./RelatiVEditComposition";
import { STAGE_H, STAGE_W } from "./edit-math";
import type { RelatiVEditProps } from "./types";

const defaultProps: RelatiVEditProps = {
  doc: {
    clip_id: "sample",
    fps: 30,
    size: [STAGE_W, STAGE_H],
    duration: 5,
    style: "hormozi",
    layout_segments: [
      {
        t0: 0,
        t1: 5,
        type: "single_face",
        crops: [{ track_id: 0, keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }] }],
      },
    ],
    captions: [],
    matte_ranges: [],
    hero_text: [],
    fx: [],
    sfx: [],
  },
  sourceSrc: "",
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="RelatiVEdit"
      component={RelatiVEditComposition}
      durationInFrames={150}
      fps={30}
      width={STAGE_W}
      height={STAGE_H}
      defaultProps={defaultProps}
      calculateMetadata={({ props }) => {
        const p = props as RelatiVEditProps;
        const fps = Math.max(1, Math.min(120, Math.round(p.doc?.fps || 30)));
        const width = Math.max(2, Math.round(p.doc?.size?.[0] || STAGE_W));
        const height = Math.max(2, Math.round(p.doc?.size?.[1] || STAGE_H));
        const durationS = Math.max(0.1, Number(p.doc?.duration || 5));
        return {
          fps,
          width,
          height,
          durationInFrames: Math.max(1, Math.round(durationS * fps)),
        };
      }}
    />
  );
};
