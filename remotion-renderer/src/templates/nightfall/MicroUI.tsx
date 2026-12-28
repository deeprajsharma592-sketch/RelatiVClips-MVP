import React from "react";
import type { CSSProperties } from "react";
import type { ResolvedMotionDesign } from "../tokens";
import { displayFontCss, textFontCss, withAlpha } from "../tokens";
import { clamp01 } from "../motion-math";
import { glassChipStyle, nfDisplay, nfText, nightfallPalette, overlineStyle } from "./theme";

export type MicroIconName =
  | "spark"
  | "check"
  | "x"
  | "arrow"
  | "chevron"
  | "bolt"
  | "play"
  | "clock"
  | "bell"
  | "layers"
  | "grid"
  | "dot"
  | "ring"
  | "quote";

const ICON_PATHS: Record<MicroIconName, React.ReactNode> = {
  spark: (
    <path d="M12 2.6 L14.4 9.6 L21.4 12 L14.4 14.4 L12 21.4 L9.6 14.4 L2.6 12 L9.6 9.6 Z" fill="currentColor" stroke="none" />
  ),
  check: (
    <path d="M4.5 12.6 L9.7 17.8 L19.6 6.8" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
  ),
  x: (
    <path d="M6 6 L18 18 M18 6 L6 18" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
  ),
  arrow: (
    <path d="M4.5 12 H19.5 M19.5 12 L13.4 5.9 M19.5 12 L13.4 18.1" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
  ),
  chevron: (
    <path d="M9 5.5 L15.5 12 L9 18.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
  ),
  bolt: (
    <path d="M13.2 2.5 L5 13.4 H11 L10 21.5 L18.8 10.2 H12.6 Z" fill="currentColor" stroke="none" />
  ),
  play: (
    <path d="M8.4 5.4 L19 12 L8.4 18.6 Z" fill="currentColor" stroke="none" />
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.4" fill="none" stroke="currentColor" strokeWidth="2.2" />
      <path d="M12 7.4 V12.4 L15.6 14.6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  bell: (
    <path d="M6.2 17.2 H17.8 L16.4 14.8 V10.4 C16.4 7.6 14.5 5.4 12 5.4 C9.5 5.4 7.6 7.6 7.6 10.4 V14.8 Z M10.4 19.4 C10.8 20.4 11.4 20.8 12 20.8 C12.6 20.8 13.2 20.4 13.6 19.4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  ),
  layers: (
    <path d="M12 3.6 L20.4 8 L12 12.4 L3.6 8 Z M4.4 12.4 L12 16.4 L19.6 12.4 M4.4 16.2 L12 20.2 L19.6 16.2" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
  ),
  grid: (
    <>
      <rect x="4" y="4" width="6.2" height="6.2" rx="1.6" fill="currentColor" />
      <rect x="13.8" y="4" width="6.2" height="6.2" rx="1.6" fill="currentColor" opacity="0.55" />
      <rect x="4" y="13.8" width="6.2" height="6.2" rx="1.6" fill="currentColor" opacity="0.55" />
      <rect x="13.8" y="13.8" width="6.2" height="6.2" rx="1.6" fill="currentColor" />
    </>
  ),
  dot: <circle cx="12" cy="12" r="4.2" fill="currentColor" stroke="none" />,
  ring: (
    <>
      <circle cx="12" cy="12" r="8.2" fill="none" stroke="currentColor" strokeWidth="2.2" opacity="0.28" />
      <path d="M12 3.8 A8.2 8.2 0 0 1 20.2 12" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
    </>
  ),
  quote: (
    <path d="M9.4 6 C5.6 8 3.8 11.3 3.8 15.6 C3.8 18.4 5.4 20.2 7.8 20.2 C10 20.2 11.6 18.6 11.6 16.5 C11.6 14.5 10.1 13 8.2 13 C7.8 13 7.4 13.1 7.1 13.2 C7.7 10.9 9.3 9.1 11.6 7.9 Z M20.2 6 C16.4 8 14.6 11.3 14.6 15.6 C14.6 18.4 16.2 20.2 18.6 20.2 C20.8 20.2 22.4 18.6 22.4 16.5 Z" fill="currentColor" stroke="none" />
  ),
};

export const MicroIcon: React.FC<{
  name: MicroIconName;
  size?: number;
  color?: string;
  style?: CSSProperties;
}> = ({ name, size = 20, color = "currentColor", style }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    aria-hidden
    style={{ display: "block", color, flex: "0 0 auto", ...style }}
  >
    {ICON_PATHS[name]}
  </svg>
);

/** Glass eyebrow pill: small icon tile + overline text. */
export const EyebrowPill: React.FC<{
  design: ResolvedMotionDesign;
  label: string;
  icon?: MicroIconName;
  tone?: "glass" | "blue" | "gold";
  style?: CSSProperties;
}> = ({ design, label, icon = "spark", tone = "glass", style }) => {
  const p = nightfallPalette(design);
  const toneColor = tone === "gold" ? p.accent : p.accent2;
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 12,
        padding: "9px 20px 9px 10px",
        ...glassChipStyle(999),
        ...style,
      }}
    >
      <span
        style={{
          width: 30,
          height: 30,
          borderRadius: 999,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          background:
            tone === "gold"
              ? `linear-gradient(150deg, ${withAlpha(p.accent, 0.32)}, ${withAlpha(p.accent, 0.12)})`
              : `linear-gradient(150deg, ${withAlpha(p.accent2, 0.42)}, ${withAlpha(p.accent2, 0.14)})`,
          border: `1px solid ${withAlpha(toneColor, 0.45)}`,
          color: tone === "gold" ? p.accent : "#DCE4FF",
          flex: "0 0 auto",
        }}
      >
        <MicroIcon name={icon} size={16} />
      </span>
      <span style={{ ...overlineStyle(design, "rgba(244,246,255,0.86)"), fontSize: 19, whiteSpace: "nowrap" }}>
        {label}
      </span>
    </div>
  );
};

/** Tiny RelatiV brand tile: dark rounded square with R + red play dot. */
export const BrandMark: React.FC<{
  design: ResolvedMotionDesign;
  size?: number;
  style?: CSSProperties;
}> = ({ design, size = 30, style }) => {
  const dot = Math.round(size * 0.34);
  return (
    <div
      style={{
        position: "relative",
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.3),
        background: "linear-gradient(150deg, #243066 0%, #0D1430 62%, #070B1A 100%)",
        border: `1px solid ${withAlpha("#FFFFFF", 0.2)}`,
        boxShadow: `0 8px 20px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.16)`,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        flex: "0 0 auto",
        overflow: "hidden",
        ...style,
      }}
    >
      <span
        style={{
          position: "absolute",
          left: Math.round(size * 0.15),
          top: "50%",
          transform: "translateY(-50%)",
          fontFamily: displayFontCss(design),
          fontWeight: 400,
          fontSize: Math.round(size * 0.52),
          lineHeight: 1,
          color: "#F4F6FF",
          letterSpacing: "-0.04em",
        }}
      >
        R
      </span>
      <span
        style={{
          position: "absolute",
          right: Math.round(size * 0.13),
          top: "50%",
          width: dot,
          height: dot,
          transform: "translateY(-50%)",
          borderRadius: 999,
          background: "linear-gradient(150deg, #FF6B6B, #FF3B4E)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          boxShadow: "0 2px 6px rgba(255,59,78,0.45)",
          border: `1px solid rgba(255,255,255,0.28)`,
        }}
      >
        <span
          style={{
            width: 0,
            height: 0,
            marginLeft: 1,
            borderTop: `${dot * 0.2}px solid transparent`,
            borderBottom: `${dot * 0.2}px solid transparent`,
            borderLeft: `${dot * 0.32}px solid #FFFFFF`,
          }}
        />
      </span>
      <span
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 0,
          height: "46%",
          background: "linear-gradient(180deg, rgba(255,255,255,0.1), rgba(255,255,255,0))",
          pointerEvents: "none",
        }}
      />
    </div>
  );
};

export interface RevealTiming {
  t: number;
  start: number;
  stagger?: number;
  duration?: number;
  ease: (p: number) => number;
}

/** Line-masked reveal: each line rises out of a clip mask. */
export const MaskedLines: React.FC<
  RevealTiming & {
    lines: string[];
    style?: CSSProperties;
    lineStyle?: CSSProperties;
    align?: "left" | "center" | "right";
    lineHeight?: number;
  }
> = ({
  t,
  start,
  stagger = 0.075,
  duration = 0.34,
  ease,
  lines,
  style,
  lineStyle,
  align = "left",
  lineHeight = 1.08,
}) => (
  <div style={{ display: "flex", flexDirection: "column", alignItems: align === "center" ? "center" : align === "right" ? "flex-end" : "flex-start", ...style }}>
    {lines.map((line, idx) => {
      const p = ease(clamp01((t - (start + idx * stagger)) / Math.max(0.01, duration)));
      return (
        <span
          key={`mask-line-${idx}-${line}`}
          style={{
            display: "block",
            overflow: "hidden",
            paddingBottom: "0.1em",
            marginBottom: "-0.1em",
            maxWidth: "100%",
            ...lineStyle,
          }}
        >
          <span
            style={{
              display: "block",
              lineHeight,
              transform: `translate3d(0, ${((1 - p) * 116).toFixed(2)}%, 0)`,
              opacity: p <= 0.001 ? 0 : clamp01(p * 1.7),
              willChange: "transform",
            }}
          >
            {line}
          </span>
        </span>
      );
    })}
  </div>
);

/** Word-anchored reveal: each word rises out of its own mask. */
export const MaskedWords: React.FC<
  RevealTiming & {
    words: string[];
    style?: CSSProperties;
    wordStyle?: CSSProperties;
    justify?: "flex-start" | "center" | "flex-end";
    rowGap?: number;
  }
> = ({
  t,
  start,
  stagger = 0.06,
  duration = 0.32,
  ease,
  words,
  style,
  wordStyle,
  justify = "flex-start",
  rowGap = 0.02,
}) => (
  <div
    style={{
      display: "flex",
      flexWrap: "wrap",
      justifyContent: justify,
      alignItems: "flex-end",
      columnGap: "0.23em",
      rowGap: `${rowGap}em`,
      ...style,
    }}
  >
    {words.map((word, idx) => {
      const p = ease(clamp01((t - (start + idx * stagger)) / Math.max(0.01, duration)));
      return (
        <span
          key={`mask-word-${idx}-${word}`}
          style={{
            display: "inline-flex",
            overflow: "hidden",
            paddingBottom: "0.1em",
            marginBottom: "-0.1em",
            verticalAlign: "top",
          }}
        >
          <span
            style={{
              display: "inline-block",
              transform: `translate3d(0, ${((1 - p) * 116).toFixed(2)}%, 0)`,
              opacity: p <= 0.001 ? 0 : clamp01(p * 1.6),
              whiteSpace: "pre",
              ...wordStyle,
            }}
          >
            {word}
          </span>
        </span>
      );
    })}
  </div>
);

/** Tiny progress/index ticks used in footers and micro rows. */
export const IndexTicks: React.FC<{
  count?: number;
  active?: number;
  accent?: string;
  inactive?: string;
  style?: CSSProperties;
}> = ({ count = 4, active = 0, accent = "#FFC857", inactive = "rgba(244,246,255,0.22)", style }) => (
  <div style={{ display: "inline-flex", alignItems: "center", gap: 6, ...style }}>
    {Array.from({ length: count }).map((_, idx) => (
      <span
        key={`tick-${idx}`}
        style={{
          width: idx === active ? 26 : 11,
          height: 4,
          borderRadius: 999,
          background: idx === active ? accent : inactive,
          display: "inline-block",
          boxShadow: idx === active ? `0 0 10px ${accent}` : undefined,
        }}
      />
    ))}
  </div>
);

/** Faint dot matrix decoration. */
export const DotGrid: React.FC<{
  cols?: number;
  rows?: number;
  gap?: number;
  color?: string;
  opacity?: number;
  style?: CSSProperties;
}> = ({ cols = 6, rows = 4, gap = 14, color = "rgba(111,139,255,0.6)", opacity = 0.6, style }) => (
  <div
    style={{
      display: "grid",
      gridTemplateColumns: `repeat(${cols}, 4px)`,
      gridTemplateRows: `repeat(${rows}, 4px)`,
      gap: gap - 4,
      opacity,
      ...style,
    }}
  >
    {Array.from({ length: cols * rows }).map((_, idx) => (
      <span key={`dg-${idx}`} style={{ width: 4, height: 4, borderRadius: 999, background: color }} />
    ))}
  </div>
);

/** Subtle top sheen line for glass cards. */
export const GlassSheen: React.FC<{ accent?: string; width?: number | string; style?: CSSProperties }> = ({
  accent = "#6F8BFF",
  width = "42%",
  style,
}) => (
  <span
    style={{
      position: "absolute",
      top: 0,
      left: "8%",
      width,
      height: 1,
      background: `linear-gradient(90deg, rgba(255,255,255,0) 0%, ${withAlpha(accent, 0.85)} 50%, rgba(255,255,255,0) 100%)`,
      opacity: 0.75,
      pointerEvents: "none",
      ...style,
    }}
  />
);

/** Micro label row (overline) with optional leading rule/dot. */
export const MicroTag: React.FC<{
  design: ResolvedMotionDesign;
  children: React.ReactNode;
  color?: string;
  dotColor?: string;
  style?: CSSProperties;
}> = ({ design, children, color = "#8E9AC2", dotColor, style }) => {
  const p = nightfallPalette(design);
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        ...overlineStyle(design, color),
        ...style,
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: 999,
          background: dotColor || p.accent,
          display: "inline-block",
          flex: "0 0 auto",
          boxShadow: `0 0 10px ${withAlpha(dotColor || p.accent, 0.8)}`,
        }}
      />
      <span>{children}</span>
    </div>
  );
};

/** Shared mini card body used by floating cards & list rows. */
export const MiniRowSkeleton: React.FC<{
  width: number | string;
  height?: number;
  color?: string;
  opacity?: number;
  style?: CSSProperties;
}> = ({ width, height = 8, color = "#FFFFFF", opacity = 0.16, style }) => (
  <span
    style={{
      display: "block",
      width,
      height,
      borderRadius: 999,
      background: color,
      opacity,
      ...style,
    }}
  />
);

export { nfDisplay, nfText, textFontCss };
