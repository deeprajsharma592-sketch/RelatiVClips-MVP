import React from "react";
import type { EditDocumentInput, EditGraphicEvent } from "../../types";
import type { BackdropSpec } from "../backdrops";
import { GRAPHIC_BRAND, toneHex } from "../catalog";
import { resolveBackdropGate, type ResolvedBackdropGate } from "./gate";
import {
  FONT_STACKS,
  evaluateGraphicLifecycle,
  revealedCharCount,
  sliceCodePoints,
} from "./motion";

export { resolveBackdropGate, type ResolvedBackdropGate };

export interface BackdropGraphicLayerProps {
  graphic: EditGraphicEvent;
  doc: EditDocumentInput;
  matteUrls?: Record<string, string>;
  frame: number;
  fps: number;
  stageW: number;
  stageH: number;
  lowMotion?: boolean;
  accentColor?: string;
  selected?: boolean;
  isInteractive?: boolean;
  onSelect?: (id: string) => void;
}

function fitWordFontSizePx(word: string, boxWidthPx: number, boxHeightPx: number): number {
  const count = Math.max(1, Array.from(word).length);
  const byWidth = Math.floor((boxWidthPx * 0.94) / (count * 0.64));
  const byHeight = Math.floor(boxHeightPx * 0.78);
  return Math.max(36, Math.min(260, byWidth, byHeight));
}

function plateBackgroundStyle(spec: BackdropSpec): React.CSSProperties {
  const tones = spec.plate.tones.map((t) => toneHex(t));
  const primary = tones[0] || GRAPHIC_BRAND.ink;
  const secondary = tones[1] || GRAPHIC_BRAND.ink;

  switch (spec.plate.fill) {
    case "paper_ink_gradient":
      // Keep upper head zone within luma 0.74..0.86 (never pure paper/white glare).
      return {
        background: `linear-gradient(180deg, #E8E3D8 0%, #D9D3C7 56%, ${secondary} 100%)`,
      };
    case "accent_gradient":
      // Darkened behind head_anchor so silhouette rim stays crisp.
      return {
        background: `radial-gradient(ellipse 85% 60% at 50% 38%, rgba(20,21,25,0.88) 0%, #162463 55%, ${primary} 100%)`,
      };
    case "repeated_mark":
      // Soft diagonal bands strictly <= 2 cycles across width (under 3-cycle cap).
      return {
        background: `repeating-linear-gradient(125deg, #BDB7AB 0%, #BDB7AB 25%, #A59F94 25%, #A59F94 50%)`,
      };
    case "chapter_band":
      return {
        background: `radial-gradient(ellipse 95% 65% at 50% 35%, #1D2029 0%, ${GRAPHIC_BRAND.ink} 72%, #0D0E12 100%)`,
      };
    case "source_filter":
      return {
        background: `radial-gradient(ellipse 90% 65% at 50% 36%, rgba(16,18,24,0.42) 0%, rgba(14,15,19,0.78) 100%)`,
      };
    case "type":
    default:
      // Near-ink field obeying headZone.luma 0.06..0.22 and maxPlateLuma 0.26.
      return {
        background: `radial-gradient(ellipse 95% 70% at 50% 34%, #22252E 0%, ${GRAPHIC_BRAND.ink} 68%, #0E1014 100%)`,
      };
  }
}

export const BackdropGraphicLayer: React.FC<BackdropGraphicLayerProps> = ({
  graphic,
  doc,
  matteUrls,
  frame,
  fps,
  stageW,
  stageH,
  lowMotion = false,
  accentColor,
  selected = false,
  isInteractive = false,
  onSelect,
}) => {
  const accent = accentColor || GRAPHIC_BRAND.accent;
  const startFrame =
    typeof graphic.start_frame === "number"
      ? graphic.start_frame
      : Math.round(graphic.t0 * fps);
  const endFrame =
    typeof graphic.end_frame === "number"
      ? graphic.end_frame
      : Math.round(graphic.t1 * fps);

  if (frame < startFrame || frame >= endFrame) return null;

  const gate = resolveBackdropGate(graphic, doc, matteUrls);
  if (!gate) return null;

  const { spec } = gate;
  const totalMs = Math.max(100, ((endFrame - startFrame) / Math.max(1, fps)) * 1000);
  const localMs = Math.max(0, ((frame - startFrame + 1) / Math.max(1, fps)) * 1000);
  const lifecycle = evaluateGraphicLifecycle(spec.motion, localMs, totalMs, lowMotion);
  const s = Math.min(stageW / 1080, stageH / 1920);

  return (
    <div
      data-backdrop-id={graphic.id}
      data-spec-id={spec.id}
      {...(isInteractive && onSelect
        ? {
            role: "button" as const,
            tabIndex: 0,
            "aria-label": `Select backdrop ${graphic.id}`,
            onClick: (event: React.MouseEvent) => {
              event.stopPropagation();
              onSelect(graphic.id);
            },
            onKeyDown: (event: React.KeyboardEvent) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                event.stopPropagation();
                onSelect(graphic.id);
              }
            },
          }
        : {})}
      style={{
        position: "absolute",
        inset: 0,
        zIndex: 10,
        pointerEvents: isInteractive ? "auto" : "none",
        cursor: isInteractive ? "pointer" : undefined,
        overflow: "hidden",
        opacity: lifecycle.opacity,
        clipPath: lifecycle.clipPath,
        outline: selected ? `${Math.max(3, Math.round(4 * s))}px inset ${accent}` : undefined,
        ...plateBackgroundStyle(spec),
      }}
    >
      {/* Subtle accent hairline for chapter plates outside headZone */}
      {spec.id === "bd_chapter_plate" && (
        <div
          style={{
            position: "absolute",
            left: Math.round(stageW * 0.06),
            top: Math.round(stageH * 0.64),
            width: Math.round(stageW * 0.14),
            height: Math.max(4, Math.round(6 * s)),
            background: accent,
          }}
        />
      )}

      {/* Copy zones are authored strictly outside headZone.box */}
      {spec.copyZones.map((zone) => {
        const rawText = (graphic.slots?.[zone.id] || "").trim();
        if (!rawText) return null;

        const left = Math.round(zone.rect.x * stageW);
        const top = Math.round(zone.rect.y * stageH);
        const width = Math.round(zone.rect.w * stageW);
        const height = Math.round(zone.rect.h * stageH);

        const isTypeOn = spec.motion.in.anim === "type_on" && !lowMotion;
        const typeInMs = Math.min(spec.motion.maxInMs, 700);
        const shownText = isTypeOn
          ? sliceCodePoints(
              rawText,
              revealedCharCount(rawText, localMs / Math.max(100, typeInMs)),
            )
          : rawText;

        const fontSize =
          zone.role === "display"
            ? fitWordFontSizePx(rawText, width, height)
            : zone.id === "number"
              ? Math.round(88 * s)
              : Math.round(48 * s);

        return (
          <div
            key={`${graphic.id}-zone-${zone.id}`}
            style={{
              position: "absolute",
              left,
              top,
              width,
              height,
              display: "flex",
              alignItems: "center",
              justifyContent:
                zone.align === "left"
                  ? "flex-start"
                  : zone.align === "right"
                    ? "flex-end"
                    : "center",
              transform: `translate3d(${lifecycle.x.toFixed(1)}px, ${lifecycle.y.toFixed(1)}px, 0)`,
            }}
          >
            <span
              style={{
                fontFamily: zone.id === "number" ? FONT_STACKS.numeric : FONT_STACKS.display,
                fontVariantNumeric: zone.id === "number" ? "tabular-nums" : undefined,
                fontWeight: 800,
                fontSize,
                lineHeight: 0.96,
                letterSpacing: zone.role === "display" ? "-0.03em" : "-0.015em",
                color: GRAPHIC_BRAND.paper,
                textAlign: zone.align,
                whiteSpace: zone.role === "display" ? "nowrap" : "normal",
                maxWidth: "100%",
                overflow: "hidden",
                textShadow: "0 10px 30px rgba(0, 0, 0, 0.35)",
              }}
            >
              {shownText}
            </span>
          </div>
        );
      })}
    </div>
  );
};
