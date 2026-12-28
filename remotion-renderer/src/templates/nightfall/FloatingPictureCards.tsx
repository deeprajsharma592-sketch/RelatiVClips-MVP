import React from "react";
import type { ResolvedMotionDesign } from "../tokens";
import { pictureIds, usePictureUrls } from "../PictureAssets";
import { SlideInPictureCard } from "./SlideInPictureCard";

/**
 * Four floating source-video stills arranged around the phone mockup in the
 * opening hero — the competitor-style "real videos around the device" layer.
 * Falls back to nothing when no picture cards were resolved for this run.
 */
export const FloatingPictureCards: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  start?: number;
}> = ({ design, t, start = 0.2 }) => {
  const urls = usePictureUrls();
  const ids = pictureIds(urls).slice(0, 4);
  if (ids.length === 0) return null;

  const slots = [
    { left: 34, top: 706, width: 212, height: 278, rotateY: 16, rotateX: 5, rotateZ: -2, fromX: -64, phase: 0.2 },
    { left: 834, top: 738, width: 208, height: 272, rotateY: -17, rotateX: 4, rotateZ: 1.6, fromX: 64, phase: 1.4 },
    { left: 44, top: 1150, width: 198, height: 256, rotateY: 14, rotateX: -5, rotateZ: 1.1, fromX: -54, phase: 2.5 },
    { left: 842, top: 1128, width: 200, height: 258, rotateY: -15, rotateX: -4, rotateZ: -1.4, fromX: 54, phase: 3.6 },
  ];

  return (
    <div data-nightfall-picture-cards style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      {ids.map((id, index) => {
        const slot = slots[index];
        return (
          <SlideInPictureCard
            key={`hero-pic-${id}`}
            design={design}
            src={urls[id]}
            t={t}
            start={start + index * 0.085}
            left={slot.left}
            top={slot.top}
            width={slot.width}
            height={slot.height}
            rotateY={slot.rotateY}
            rotateX={slot.rotateX}
            rotateZ={slot.rotateZ}
            translateZ={index % 2 === 0 ? 44 : 62}
            fromX={slot.fromX}
            fromY={34}
            phase={slot.phase}
            floatAmp={6}
            label={`Moment 0${index + 1}`}
          />
        );
      })}
    </div>
  );
};
