import React from "react";
import { Graphic, families, type Family } from "./Graphic";

export type AccentProps = {
  id: string;
  text: string;
  frame: number;
  fps: number;
  duration: number;
  color: string;
};
const clamp = (n: number) => Math.max(0, Math.min(1, n));
const ease = (n: number) => 1 - (1 - clamp(n)) ** 3;
const motions = ["trace", "drift", "fold", "snap", "iris"];

/** Input frames are local to this cue. No clocks, network requests or random state. */
export function MotionAccent({
  id,
  text,
  frame,
  fps,
  duration,
  color,
}: AccentProps) {
  if (
    typeof id !== "string" ||
    typeof text !== "string" ||
    ![frame, fps, duration].every(Number.isFinite) ||
    fps <= 0 ||
    frame < 0 ||
    frame >= duration
  )
    return null;
  const [family, motion, ...extra] = id.split("-");
  if (
    extra.length ||
    !families.includes(family as Family) ||
    !motions.includes(motion)
  )
    return null;
  const accent = /^#[0-9a-f]{6}$/i.test(color) ? color : "#7d9aff";
  const t = frame / fps;
  const entry = clamp(frame / Math.min(0.5 * fps, 0.38 * duration));
  const p = ease(entry),
    leaving =
      1 - clamp((duration - frame) / Math.min(0.25 * fps, duration * 0.24));
  const out = leaving ** 2;
  const arrival = 1 - Math.exp(-6.2 * entry) * Math.cos(10 * entry);
  const fold = motion === "fold",
    trace = motion === "trace",
    snap = motion === "snap",
    iris = motion === "iris",
    drift = motion === "drift";
  const name = text.trim().replace(/\s+/gu, " ");
  const compact = Array.from(name);
  const label =
    compact.length > 24 ? compact.slice(0, 22).join("") + "…" : name;
  const ink = fold || snap ? "#151723" : "#fafbff";
  const card: React.CSSProperties = {
    boxSizing: "border-box",
    display: "flex",
    alignItems: "center",
    gap: 19,
    height: 146,
    maxWidth: 740,
    padding: "0 36px 0 24px",
    borderRadius: iris ? 90 : fold ? 4 : snap ? 22 : 14,
    color: ink,
    background: fold
      ? "linear-gradient(96deg,#e3ded0,#fffaf1 29%,#ebe6dc 30%,#fffaf1 35%)"
      : snap
        ? "#fcfaf3"
        : iris
          ? "radial-gradient(ellipse at left," +
            accent +
            "55, transparent 75%), #10131f"
          : "linear-gradient(135deg,#252c3af7,#0c101bf5)",
    border: snap ? "4px solid #171927" : "2px solid #ffffff33",
    boxShadow: snap ? "7px 9px 0 " + accent : "0 10px 28px #0004",
    overflow: "hidden",
    position: "relative",
    transformOrigin: "left center",
    transform: fold
      ? `perspective(1200px) rotateY(${-82 * (1 - p)}deg) rotate(-1.2deg)`
      : snap
        ? `scale(${0.64 + arrival * 0.36}) rotate(${(arrival - 1) * 12}deg)`
        : "none",
    clipPath: iris ? `circle(${p * 66}% at 50% 50%)` : "none",
  };
  return (
    <div
      aria-hidden
      data-motion-accent={id}
      style={{
        position: "absolute",
        pointerEvents: "none",
        left: 0,
        top: 1155,
        width: 1080,
        height: 146,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        opacity: clamp(entry * 4) * (1 - out),
        transform: `translate(${drift ? -420 * (1 - p) + out * 160 : 0}px,${(trace ? 32 * (1 - p) : 0) + out * 28}px)`,
      }}
    >
      <div style={{ position: "relative" }}>
        {drift &&
          [2, 1].map((i) => (
            <div
              key={i}
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: 14,
                background: accent,
                opacity: 0.6 / i,
                transform: `translate(${-i * (9 + 58 * (1 - p))}px,${i * 6}px)`,
              }}
            />
          ))}
        <div style={card}>
          <div
            style={{
              display: "flex",
              transform: snap ? `rotate(${(arrival - 1) * 90}deg)` : undefined,
            }}
          >
            <Graphic
              family={family as Family}
              label={name}
              time={t}
              accent={accent}
              p={trace ? clamp(entry * 1.12) : p}
            />
          </div>
          {label && (
            <span
              dir="auto"
              style={{
                fontFamily: fold
                  ? '"Playfair Display", Georgia, serif'
                  : "Inter, sans-serif",
                fontWeight: fold ? 700 : 800,
                letterSpacing: "-0.035em",
                fontSize: Math.max(30, Math.min(58, 650 / compact.length)),
                maxWidth: 514,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
                opacity: ease((entry - 0.14) * 2),
                transform: `translateY(${snap ? (1 - arrival) * 76 : (1 - p) * 22}px)`,
              }}
            >
              {label}
            </span>
          )}
          {trace && (
            <div
              style={{
                position: "absolute",
                bottom: 0,
                left: 0,
                height: 5,
                width: 100 * entry + "%",
                background: accent,
                boxShadow: "0 0 15px " + accent,
              }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
