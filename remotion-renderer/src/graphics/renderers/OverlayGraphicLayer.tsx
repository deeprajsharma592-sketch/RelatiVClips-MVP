import React from "react";
import type { EditGraphicEvent, NormalizedRectTuple } from "../../types";
import { GRAPHIC_BRAND, toneHex } from "../catalog";
import { resolveOverlayPlacement } from "./gate";
import {
  FONT_STACKS,
  clamp01,
  evaluateGraphicLifecycle,
  formatCountUpStat,
  resolveListRevealStates,
} from "./motion";

export { resolveOverlayPlacement };

export interface OverlayGraphicLayerProps {
  graphic: EditGraphicEvent;
  frame: number;
  fps: number;
  stageW: number;
  stageH: number;
  faceBox: NormalizedRectTuple | null;
  mouthBox: NormalizedRectTuple | null;
  lowMotion?: boolean;
  accentColor?: string;
  selected?: boolean;
  isInteractive?: boolean;
  onSelect?: (id: string) => void;
}

function extractListItems(graphic: EditGraphicEvent): string[] {
  const fromAnchors = (graphic.anchors || [])
    .map((anchor) => anchor.text.trim())
    .filter(Boolean);
  if (fromAnchors.length > 0) return fromAnchors.slice(0, 3);

  const items: string[] = [];
  for (let i = 1; i <= 3; i += 1) {
    const val = graphic.slots?.[`item_${i}`];
    if (typeof val === "string" && val.trim()) {
      items.push(val.trim());
    }
  }
  return items;
}

export const OverlayGraphicLayer: React.FC<OverlayGraphicLayerProps> = ({
  graphic,
  frame,
  fps,
  stageW,
  stageH,
  faceBox,
  mouthBox,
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

  const resolved = resolveOverlayPlacement(graphic, stageW, stageH, faceBox, mouthBox);
  if (!resolved) return null;

  const { spec, box } = resolved;
  const s = Math.min(stageW / 1080, stageH / 1920);
  const left = Math.round(box.x * stageW);
  const top = Math.round(box.y * stageH);
  const width = Math.round(box.w * stageW);
  const height = Math.round(box.h * stageH);

  const totalMs = Math.max(100, ((endFrame - startFrame) / Math.max(1, fps)) * 1000);
  const localMs = Math.max(0, ((frame - startFrame + 1) / Math.max(1, fps)) * 1000);
  const lifecycle = evaluateGraphicLifecycle(spec.motion, localMs, totalMs, lowMotion);

  const bg = toneHex(spec.style.tone);
  const fg = toneHex(spec.style.textTone);
  const fontFamily = FONT_STACKS[spec.style.fontRole];
  const radius = Math.round(spec.style.cornerRadiusPx * s);

  const interactiveProps =
    isInteractive && onSelect
      ? {
          role: "button" as const,
          tabIndex: 0,
          "aria-label": `Select graphic ${graphic.id}`,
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
      : {};

  const shellStyle: React.CSSProperties = {
    position: "absolute",
    left,
    top,
    width,
    height,
    boxSizing: "border-box",
    zIndex: 25,
    pointerEvents: isInteractive ? "auto" : "none",
    cursor: isInteractive ? "pointer" : undefined,
    display: "flex",
    flexDirection: "column",
    justifyContent: spec.placement.anchor === "top" ? "flex-start" : spec.placement.anchor === "bottom" ? "flex-end" : "center",
    alignItems:
      spec.style.align === "left"
        ? "flex-start"
        : spec.style.align === "right"
          ? "flex-end"
          : "center",
    outline: selected ? `${Math.max(2, Math.round(3 * s))}px solid ${accent}` : undefined,
    outlineOffset: selected ? Math.round(4 * s) : undefined,
    borderRadius: selected ? radius + Math.round(4 * s) : undefined,
  };

  const surfaceShadow =
    "0 18px 42px rgba(14, 16, 22, 0.24), 0 2px 8px rgba(14, 16, 22, 0.12)";

  // ----------------------------------------------------------------------- //
  // Flagship 1: gfx_list_reveal
  // ----------------------------------------------------------------------- //
  if (spec.id === "gfx_list_reveal") {
    const items = extractListItems(graphic);
    const title = (graphic.slots?.title || "").trim();
    const rowStates = resolveListRevealStates(
      items.length,
      frame,
      fps,
      startFrame,
      spec.motion,
      graphic.anchors,
      lowMotion,
    );
    const padX = Math.round(28 * s);
    const padY = Math.round(16 * s);
    const accentBarW = Math.round(6 * s);
    const outDur = spec.motion.out.anim === "hold" ? 0 : Math.min(spec.motion.out.durationMs, totalMs * 0.35);
    const isExiting = outDur > 0 && localMs > totalMs - outDur;
    const cardOpacity = isExiting ? lifecycle.opacity : clamp01(localMs / 100);

    return (
      <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} {...interactiveProps}>
        <div
          style={{
            position: "relative",
            width: "100%",
            maxHeight: "100%",
            boxSizing: "border-box",
            overflow: "hidden",
            borderRadius: radius,
            background: GRAPHIC_BRAND.paper,
            border: "1.5px solid rgba(20, 21, 25, 0.14)",
            boxShadow: surfaceShadow,
            padding: `${padY}px ${padX}px ${padY}px ${padX + accentBarW}px`,
            opacity: cardOpacity,
            filter: lifecycle.blurPx > 0.1 ? `blur(${lifecycle.blurPx.toFixed(1)}px)` : undefined,
          }}
        >
          {/* Left brand rule */}
          <div
            style={{
              position: "absolute",
              left: 0,
              top: 0,
              bottom: 0,
              width: accentBarW,
              background: accent,
            }}
          />

          {title && (
            <div
              style={{
                fontFamily: FONT_STACKS.display,
                fontSize: Math.round(24 * s),
                fontWeight: 600,
                letterSpacing: "-0.01em",
                color: "rgba(20, 21, 25, 0.62)",
                marginBottom: Math.round(10 * s),
                paddingBottom: Math.round(8 * s),
                borderBottom: "1px solid rgba(20, 21, 25, 0.1)",
              }}
            >
              {title}
            </div>
          )}

          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: Math.round(6 * s),
            }}
          >
            {items.map((itemText, idx) => {
              const row = rowStates[idx];
              const isLast = idx === items.length - 1;
              return (
                <div
                  key={`${graphic.id}-row-${idx}`}
                  data-revealed={row.visible ? "true" : "false"}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: Math.round(16 * s),
                    padding: `${Math.round(9 * s)}px ${Math.round(14 * s)}px`,
                    borderRadius: Math.round(8 * s),
                    background: row.active ? `${accent}14` : "transparent",
                    borderBottom:
                      !isLast && !row.active
                        ? "1px solid rgba(20, 21, 25, 0.08)"
                        : "1px solid transparent",
                    opacity: row.visible ? row.opacity : 0,
                    transform: `translate3d(${row.x.toFixed(1)}px, ${row.y.toFixed(1)}px, 0)`,
                  }}
                >
                  <span
                    style={{
                      fontFamily: FONT_STACKS.numeric,
                      fontVariantNumeric: "tabular-nums",
                      fontSize: Math.round(28 * s),
                      fontWeight: 700,
                      letterSpacing: "-0.02em",
                      color: row.active ? accent : `${accent}AD`,
                      minWidth: Math.round(44 * s),
                      lineHeight: 1,
                    }}
                  >
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  <span
                    style={{
                      fontFamily,
                      fontSize: Math.round(38 * s),
                      fontWeight: row.active ? 700 : 600,
                      lineHeight: 1.12,
                      letterSpacing: "-0.02em",
                      color: GRAPHIC_BRAND.ink,
                      flex: 1,
                      minWidth: 0,
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {itemText}
                  </span>
                  {row.active && (
                    <span
                      style={{
                        width: Math.round(10 * s),
                        height: Math.round(10 * s),
                        borderRadius: 999,
                        background: accent,
                        flexShrink: 0,
                      }}
                    />
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // ----------------------------------------------------------------------- //
  // Flagship 2: gfx_kinetic_stat
  // ----------------------------------------------------------------------- //
  if (spec.id === "gfx_kinetic_stat") {
    const rawValue = (graphic.slots?.value || "").trim();
    if (!rawValue) return null;
    const label = (graphic.slots?.label || "").trim();
    const displayValue = lowMotion
      ? rawValue
      : formatCountUpStat(rawValue, lifecycle.revealFraction);
    const labelDelayMs = spec.motion.staggerMs || 90;
    const labelAlpha = clamp01((localMs - labelDelayMs) / 220) * lifecycle.opacity;

    return (
      <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} {...interactiveProps}>
        <div
          style={{
            display: "inline-flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            maxWidth: "100%",
            maxHeight: "100%",
            boxSizing: "border-box",
            padding: `${Math.round(24 * s)}px ${Math.round(42 * s)}px`,
            borderRadius: Math.round(14 * s),
            background: GRAPHIC_BRAND.paper,
            border: "1.5px solid rgba(20, 21, 25, 0.14)",
            boxShadow: surfaceShadow,
            opacity: lifecycle.opacity,
            transform: `translate3d(${lifecycle.x.toFixed(1)}px, ${lifecycle.y.toFixed(1)}px, 0) scale(${lifecycle.scale.toFixed(4)})`,
            textAlign: "center",
          }}
        >
          <div
            style={{
              fontFamily: FONT_STACKS.numeric,
              fontVariantNumeric: "tabular-nums",
              fontSize: Math.round(112 * s),
              fontWeight: 800,
              lineHeight: 0.96,
              letterSpacing: "-0.03em",
              color: accent,
              whiteSpace: "nowrap",
            }}
          >
            {displayValue}
          </div>
          {label && (
            <div
              style={{
                marginTop: Math.round(10 * s),
                fontFamily: FONT_STACKS.ui,
                fontSize: Math.round(30 * s),
                fontWeight: 600,
                lineHeight: 1.2,
                letterSpacing: "-0.01em",
                color: GRAPHIC_BRAND.ink,
                opacity: labelAlpha,
                maxWidth: width - Math.round(80 * s),
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
            >
              {label}
            </div>
          )}
        </div>
      </div>
    );
  }

  // ----------------------------------------------------------------------- //
  // gfx_progress_bar
  // ----------------------------------------------------------------------- //
  if (spec.id === "gfx_progress_bar") {
    const label = (graphic.slots?.label || "").trim();
    const fillPct =
      typeof graphic.progress === "number"
        ? clamp01(graphic.progress) * 100
        : clamp01(localMs / totalMs) * 100;
    return (
      <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} {...interactiveProps}>
        <div
          style={{
            width: "100%",
            opacity: lifecycle.opacity,
            display: "flex",
            flexDirection: "column",
            gap: Math.round(6 * s),
          }}
        >
          {label && (
            <span
              style={{
                fontFamily: FONT_STACKS.ui,
                fontSize: Math.round(20 * s),
                fontWeight: 600,
                color: GRAPHIC_BRAND.paper,
                textShadow: "0 2px 6px rgba(0,0,0,0.6)",
              }}
            >
              {label}
            </span>
          )}
          <div
            style={{
              width: "100%",
              height: Math.max(4, Math.round(10 * s)),
              borderRadius: 999,
              background: "rgba(250, 248, 243, 0.28)",
              overflow: "hidden",
            }}
          >
            <div
              style={{
                width: `${fillPct.toFixed(1)}%`,
                height: "100%",
                background: accent,
                borderRadius: 999,
              }}
            />
          </div>
        </div>
      </div>
    );
  }

  // ----------------------------------------------------------------------- //
  // gfx_callout_arrow (screen-detail focus pointer)
  // ----------------------------------------------------------------------- //
  if (spec.id === "gfx_callout_arrow") {
    const label = (graphic.slots?.label || "").trim();
    if (!label) return null;
    return (
      <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} {...interactiveProps}>
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: Math.round(10 * s),
            padding: `${Math.round(10 * s)}px ${Math.round(18 * s)}px`,
            borderRadius: Math.round(8 * s),
            background: accent,
            color: GRAPHIC_BRAND.paper,
            boxShadow: surfaceShadow,
            fontFamily,
            fontSize: Math.round(28 * s),
            fontWeight: 700,
            opacity: lifecycle.opacity,
            transform: `translate3d(${lifecycle.x.toFixed(1)}px, ${lifecycle.y.toFixed(1)}px, 0)`,
          }}
        >
          <span>{label}</span>
          <span aria-hidden="true">↙</span>
        </div>
      </div>
    );
  }

  // ----------------------------------------------------------------------- //
  // Two-state comparison treatment within closed overlay specs
  // ----------------------------------------------------------------------- //
  const beforeLabel = (graphic.slots?.before || "").trim();
  const afterLabel = (graphic.slots?.after || "").trim();
  if (
    (spec.id === "gfx_quote_card" || spec.id === "gfx_hook_card") &&
    ((beforeLabel && afterLabel) || graphic.variant === "comparison") &&
    beforeLabel &&
    afterLabel
  ) {
    return (
      <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} data-variant="comparison" {...interactiveProps}>
        <div
          style={{
            width: "100%",
            boxSizing: "border-box",
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: Math.round(14 * s),
            padding: Math.round(16 * s),
            borderRadius: radius,
            background: GRAPHIC_BRAND.paper,
            border: "1.5px solid rgba(20, 21, 25, 0.14)",
            boxShadow: surfaceShadow,
            opacity: lifecycle.opacity,
            transform: `translate3d(${lifecycle.x.toFixed(1)}px, ${lifecycle.y.toFixed(1)}px, 0) scale(${lifecycle.scale.toFixed(4)})`,
          }}
        >
          <div
            style={{
              padding: `${Math.round(14 * s)}px ${Math.round(18 * s)}px`,
              borderRadius: Math.round(8 * s),
              background: "rgba(20, 21, 25, 0.05)",
              borderLeft: `${Math.max(3, Math.round(4 * s))}px solid rgba(20, 21, 25, 0.28)`,
            }}
          >
            <div style={{ fontFamily: FONT_STACKS.ui, fontSize: Math.round(18 * s), fontWeight: 600, color: "rgba(20, 21, 25, 0.56)", marginBottom: Math.round(4 * s) }}>
              Before
            </div>
            <div style={{ fontFamily, fontSize: Math.round(30 * s), fontWeight: 600, color: GRAPHIC_BRAND.ink, lineHeight: 1.15 }}>
              {beforeLabel}
            </div>
          </div>
          <div
            style={{
              padding: `${Math.round(14 * s)}px ${Math.round(18 * s)}px`,
              borderRadius: Math.round(8 * s),
              background: `${accent}12`,
              borderLeft: `${Math.max(3, Math.round(4 * s))}px solid ${accent}`,
            }}
          >
            <div style={{ fontFamily: FONT_STACKS.ui, fontSize: Math.round(18 * s), fontWeight: 600, color: accent, marginBottom: Math.round(4 * s) }}>
              After
            </div>
            <div style={{ fontFamily, fontSize: Math.round(30 * s), fontWeight: 700, color: GRAPHIC_BRAND.ink, lineHeight: 1.15 }}>
              {afterLabel}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // ----------------------------------------------------------------------- //
  // Remaining catalog overlays (data-driven surface, tone, typography, motion)
  // ----------------------------------------------------------------------- //
  const orderedSlotValues = spec.slots
    .filter((slot) => slot.kind !== "asset")
    .map((slot) => ({ slot, value: (graphic.slots?.[slot.id] || "").trim() }))
    .filter((entry) => entry.value.length > 0);

  if (orderedSlotValues.length === 0) return null;

  const isPanel = spec.style.surface === "panel" || spec.style.surface === "band";
  const isPill = spec.style.surface === "pill";
  const baseFontSize =
    spec.id === "gfx_hook_card"
      ? 52
      : spec.id === "gfx_quote_card"
        ? 44
        : spec.id === "gfx_chapter_card"
          ? 42
          : spec.id === "gfx_transition_wipe"
            ? 58
            : spec.id === "gfx_end_card"
              ? 44
              : spec.id === "gfx_lower_third"
                ? 34
                : 30;

  return (
    <div style={shellStyle} data-graphic-id={graphic.id} data-spec-id={spec.id} {...interactiveProps}>
      <div
        style={{
          position: "relative",
          maxWidth: "100%",
          width: spec.style.surface === "band" || spec.id === "gfx_hook_card" || spec.id === "gfx_quote_card" || spec.id === "gfx_end_card" ? "100%" : undefined,
          maxHeight: "100%",
          boxSizing: "border-box",
          overflow: "hidden",
          borderRadius: isPill ? 999 : radius,
          background:
            spec.style.surface === "none" ? "rgba(250, 248, 243, 0.92)" : bg,
          color: spec.style.surface === "none" ? GRAPHIC_BRAND.ink : fg,
          border:
            spec.style.tone === "paper" || spec.style.tone === "paper_alt"
              ? "1.5px solid rgba(20, 21, 25, 0.14)"
              : "1px solid rgba(255, 255, 255, 0.14)",
          boxShadow: surfaceShadow,
          padding: isPill
            ? `${Math.round(14 * s)}px ${Math.round(28 * s)}px`
            : `${Math.round(26 * s)}px ${Math.round(34 * s)}px`,
          textAlign: spec.style.align,
          opacity: lifecycle.opacity,
          clipPath: lifecycle.clipPath,
          filter: lifecycle.blurPx > 0.1 ? `blur(${lifecycle.blurPx.toFixed(1)}px)` : undefined,
          transform: `translate3d(${lifecycle.x.toFixed(1)}px, ${lifecycle.y.toFixed(1)}px, 0) scale(${lifecycle.scale.toFixed(4)})`,
        }}
      >
        {spec.style.accentRule && isPanel && (
          <div
            style={{
              position: "absolute",
              left: 0,
              top: 0,
              bottom: spec.style.align === "center" ? undefined : 0,
              right: spec.style.align === "center" ? 0 : undefined,
              width: spec.style.align === "center" ? "100%" : Math.round(6 * s),
              height: spec.style.align === "center" ? Math.round(6 * s) : "100%",
              background:
                spec.style.tone === "accent" ? GRAPHIC_BRAND.paper : accent,
            }}
          />
        )}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: Math.round(8 * s),
          }}
        >
          {orderedSlotValues.map(({ slot, value }, idx) => {
            const isPrimary = idx === 0 && (slot.id !== "kicker" || orderedSlotValues.length === 1);
            const isSecondaryKicker = idx === 0 && slot.id === "kicker" && orderedSlotValues.length > 1;
            const size = isSecondaryKicker
              ? Math.round(24 * s)
              : isPrimary || (idx === 1 && orderedSlotValues[0]?.slot.id === "kicker")
                ? Math.round(baseFontSize * s)
                : Math.round(baseFontSize * 0.62 * s);
            return (
              <div
                key={`${graphic.id}-slot-${slot.id}`}
                style={{
                  fontFamily: slot.kind === "numeric" ? FONT_STACKS.numeric : fontFamily,
                  fontVariantNumeric: slot.kind === "numeric" ? "tabular-nums" : undefined,
                  fontSize: size,
                  fontWeight: isSecondaryKicker ? 600 : isPrimary ? spec.style.fontWeight : 500,
                  lineHeight: spec.style.lineHeight,
                  letterSpacing: `${spec.style.trackingEm}em`,
                  opacity: isSecondaryKicker ? 0.72 : idx > 0 && slot.id !== "headline" ? 0.82 : 1,
                }}
              >
                {value}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
