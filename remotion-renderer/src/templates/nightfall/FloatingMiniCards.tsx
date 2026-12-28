import React from "react";
import type { CSSProperties } from "react";
import type { ResolvedMotionDesign } from "../tokens";
import { withAlpha } from "../tokens";
import { clamp01 } from "../motion-math";
import { GlassSheen, MicroIcon, type MicroIconName } from "./MicroUI";
import { floatY, glassCardStyle, nfDisplay, nfNumeric, nfText, nightfallPalette } from "./theme";

export const FloatingMiniCard: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  left: number;
  top: number;
  width: number;
  rotateY: number;
  rotateX: number;
  rotateZ?: number;
  translateZ?: number;
  phase?: number;
  floatAmp?: number;
  enter?: number;
  children: React.ReactNode;
  style?: CSSProperties;
}> = ({
  design,
  t,
  left,
  top,
  width,
  rotateY,
  rotateX,
  rotateZ = 0,
  translateZ = 0,
  phase = 0,
  floatAmp = 7,
  enter = 1,
  children,
  style,
}) => {
  const p = nightfallPalette(design);
  const e = clamp01(enter);
  const float = floatY(t, phase, floatAmp, 0.88);
  const driftRot = Math.sin(Math.max(0, t) * 0.5 + phase) * 1.1;
  return (
    <div
      data-nightfall-mini-card
      style={{
        position: "absolute",
        left,
        top,
        width,
        perspective: 1100,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          ...glassCardStyle(24),
          position: "relative",
          padding: "16px 16px 15px",
          transformStyle: "preserve-3d",
          transform: `translate3d(0, ${((1 - e) * 30 + float).toFixed(2)}px, ${translateZ}px) rotateY(${(
            rotateY + driftRot
          ).toFixed(2)}deg) rotateX(${rotateX.toFixed(2)}deg) rotateZ(${rotateZ.toFixed(2)}deg) scale(${(
            0.92 +
            0.08 * e
          ).toFixed(4)})`,
          opacity: e,
          overflow: "hidden",
          ...style,
        }}
      >
        <GlassSheen accent={p.accent2} width="46%" />
        {children}
      </div>
    </div>
  );
};

const MiniCardHeader: React.FC<{
  design: ResolvedMotionDesign;
  icon: MicroIconName;
  label: string;
  tone?: "blue" | "gold" | "green";
}> = ({ design, icon, label, tone = "blue" }) => {
  const p = nightfallPalette(design);
  const toneColor = tone === "gold" ? p.accent : tone === "green" ? "#6BF0A8" : p.accent2;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <span
        style={{
          width: 32,
          height: 32,
          borderRadius: 10,
          flex: "0 0 auto",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          background: `linear-gradient(150deg, ${withAlpha(toneColor, 0.42)}, ${withAlpha(toneColor, 0.12)})`,
          border: `1px solid ${withAlpha(toneColor, 0.46)}`,
          color: tone === "gold" ? p.accent : tone === "green" ? "#B8FFD8" : "#E4EAFF",
          boxShadow: `inset 0 1px 0 rgba(255,255,255,0.25), 0 6px 14px rgba(0,0,0,0.28)`,
        }}
      >
        <MicroIcon name={icon} size={16} />
      </span>
      <span
        style={{
          ...nfText(design),
          fontSize: 16,
          lineHeight: 1.15,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: "rgba(226,233,255,0.82)",
          whiteSpace: "nowrap",
          overflow: "hidden",
          textOverflow: "ellipsis",
        }}
      >
        {label}
      </span>
    </div>
  );
};

/**
 * 4 floating glass mini cards arranged around the phone mockup in the opening
 * hero. Each card sits at its own depth (rotateY/rotateX/translateZ) with a
 * slow deterministic float loop and a subtle shadow.
 */
export const FloatingMiniCards: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  labels?: string[];
  enter?: number;
}> = ({ design, t, labels = [], enter = 1 }) => {
  const p = nightfallPalette(design);
  const label = (idx: number, fallback: string) => {
    const raw = labels[idx];
    return raw && raw.trim() ? raw.trim() : fallback;
  };
  const enterFor = (idx: number) => {
    // Stagger card entrances slightly behind the phone.
    return clamp01((enter - idx * 0.06) / 0.86);
  };

  return (
    <div data-nightfall-mini-cards style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      {/* A — left upper: promise kept card */}
      <FloatingMiniCard
        design={design}
        t={t}
        left={42}
        top={700}
        width={250}
        rotateY={16}
        rotateX={6}
        rotateZ={-1}
        translateZ={40}
        phase={0.2}
        enter={enterFor(0)}
      >
        <MiniCardHeader design={design} icon="check" label={label(0, "Promise ledger")} tone="blue" />
        <div style={{ marginTop: 13, display: "flex", alignItems: "baseline", gap: 8 }}>
          <span style={{ ...nfDisplay(design), fontSize: 24, lineHeight: 1, color: "#FFFFFF" }}>Order logged</span>
          <span style={{ ...nfText(design), fontSize: 15, color: "rgba(214,224,255,0.6)" }}>saved</span>
        </div>
        <div style={{ marginTop: 12, display: "flex", gap: 5 }}>
          {[0, 1, 2, 3, 4].map((i) => (
            <span
              key={`mini-a-${i}`}
              style={{
                flex: 1,
                height: 5,
                borderRadius: 999,
                background: i < 3 ? `linear-gradient(90deg, ${p.accent2}, #9BB0FF)` : "rgba(255,255,255,0.14)",
                boxShadow: i < 3 ? `0 0 8px ${withAlpha(p.accent2, 0.55)}` : undefined,
              }}
            />
          ))}
        </div>
      </FloatingMiniCard>

      {/* B — right upper: synced chip */}
      <FloatingMiniCard
        design={design}
        t={t}
        left={792}
        top={772}
        width={242}
        rotateY={-17}
        rotateX={5}
        rotateZ={1.2}
        translateZ={72}
        phase={1.4}
        enter={enterFor(1)}
      >
        <MiniCardHeader design={design} icon="layers" label={label(1, "Voice-first")} tone="blue" />
        <div style={{ marginTop: 13, display: "flex", alignItems: "center", gap: 8 }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "5px 9px",
              borderRadius: 999,
              background: "rgba(107,240,168,0.13)",
              border: "1px solid rgba(107,240,168,0.32)",
              ...nfText(design),
              fontSize: 12.5,
              color: "#A6FFD0",
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: 999,
                background: "#6BF0A8",
                boxShadow: "0 0 8px rgba(107,240,168,0.9)",
              }}
            />
            Privacy-first
          </span>
          <span style={{ display: "inline-flex", gap: 4 }}>
            {[0, 1, 2].map((i) => (
              <span
                key={`mini-b-${i}`}
                style={{ width: 5, height: 5, borderRadius: 999, background: "rgba(244,246,255,0.3)" }}
              />
            ))}
          </span>
        </div>
        <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ width: "86%", height: 6, borderRadius: 999, background: "rgba(255,255,255,0.16)" }} />
          <span style={{ width: "56%", height: 6, borderRadius: 999, background: "rgba(255,255,255,0.1)" }} />
        </div>
      </FloatingMiniCard>

      {/* C — left lower: time-like micro card */}
      <FloatingMiniCard
        design={design}
        t={t}
        left={60}
        top={1196}
        width={232}
        rotateY={14}
        rotateX={-5}
        rotateZ={1}
        translateZ={26}
        phase={2.5}
        enter={enterFor(2)}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <span style={{ ...nfText(design), fontSize: 13, letterSpacing: "0.14em", textTransform: "uppercase", color: "rgba(226,233,255,0.6)" }}>
            {label(2, "Delivery")}
          </span>
          <span
            style={{
              width: 26,
              height: 26,
              borderRadius: 8,
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent, 0.18),
              border: `1px solid ${withAlpha(p.accent, 0.34)}`,
              color: p.accent,
            }}
          >
            <MicroIcon name="clock" size={14} />
          </span>
        </div>
        <div style={{ marginTop: 8, ...nfNumeric(design), fontSize: 42, lineHeight: 1, color: "#FFFFFF", letterSpacing: "0.03em" }}>
          LOGGED
        </div>
        <div style={{ marginTop: 7, display: "flex", alignItems: "center", gap: 7 }}>
          <span style={{ width: 6, height: 6, borderRadius: 999, background: p.accent }} />
          <span style={{ ...nfText(design), fontSize: 15, color: "rgba(226,233,255,0.78)" }}>Delivery logged</span>
        </div>
      </FloatingMiniCard>

      {/* D — right lower: streak/signal micro card */}
      <FloatingMiniCard
        design={design}
        t={t}
        left={784}
        top={1148}
        width={246}
        rotateY={-15}
        rotateX={-6}
        rotateZ={-1.4}
        translateZ={94}
        phase={3.6}
        enter={enterFor(3)}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <span style={{ ...nfText(design), fontSize: 13, letterSpacing: "0.14em", textTransform: "uppercase", color: "rgba(226,233,255,0.6)" }}>
            {label(3, "Commitment")}
          </span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              ...nfText(design),
              fontSize: 12.5,
              color: p.accent,
            }}
          >
            <MicroIcon name="check" size={12} />
            open
          </span>
        </div>
        <div style={{ marginTop: 11, display: "flex", alignItems: "flex-end", gap: 5, height: 48 }}>
          {[18, 26, 22, 34, 30, 42, 48].map((h, i) => (
            <span
              key={`mini-d-${i}`}
              style={{
                flex: 1,
                height: h,
                borderRadius: 4,
                background:
                  i >= 5
                    ? `linear-gradient(180deg, ${p.accent}, ${withAlpha(p.accent, 0.45)})`
                    : `linear-gradient(180deg, ${withAlpha(p.accent2, 0.85)}, ${withAlpha(p.accent2, 0.22)})`,
                boxShadow: i >= 5 ? `0 0 12px ${withAlpha(p.accent, 0.35)}` : undefined,
              }}
            />
          ))}
        </div>
        <div style={{ marginTop: 9, ...nfDisplay(design), fontSize: 17, letterSpacing: "-0.01em", color: "rgba(240,244,255,0.9)" }}>
          Promise ledger
        </div>
      </FloatingMiniCard>
    </div>
  );
};
