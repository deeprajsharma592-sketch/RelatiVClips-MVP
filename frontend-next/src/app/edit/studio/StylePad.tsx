"use client";

import { useState, type PointerEvent } from "react";
import css from "./StylePad.module.css";

const pace = ["Slow", "Relaxed", "Natural", "Brisk", "Fast"];
const detail = ["Minimal", "Subtle", "Balanced", "Expressive", "Bold"];
const level = (v: number) => Math.round(v / 25);
const clamp = (v: number) => Math.round(Math.min(100, Math.max(0, v)));

export default function StylePad({
  onChange,
  disabled,
}: {
  onChange: (instruction: string) => void;
  disabled: boolean;
}) {
  const [[x, y], setPoint] = useState([50, 50]);
  const style =
    y >= 65
      ? x >= 65
        ? "Hype"
        : "Cinematic"
      : y <= 35
        ? x >= 65
          ? "Jump cut"
          : "Clean"
        : x >= 65
          ? "Punchy"
          : x <= 35
            ? "Calm"
            : "Polished";

  function update(a: number, b: number) {
    if (disabled) return;
    setPoint([a, b]);
    onChange(
      `Use a ${pace[level(a)].toLowerCase()} pace (${a}/100, higher means quicker cuts) and ${detail[level(b)].toLowerCase()} effects (${b}/100, higher means more motion and emphasis).`,
    );
  }
  function point(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    update(
      clamp((100 * (event.clientX - box.left)) / box.width),
      clamp((100 * (box.bottom - event.clientY)) / box.height),
    );
  }

  return (
    <div
      role="group"
      aria-label="Edit style"
      className={css.card}
      aria-disabled={disabled}
    >
      <div className={css.heading}>
        Edit style <span>{style}</span>
      </div>
      <div className={css.pad}>
        <div className={css.ends}>
          <span>Cinematic</span>
          <span>Hype</span>
        </div>
        <div
          className={css.field}
          onPointerDown={(e) => {
            if (disabled || !e.isPrimary || e.button !== 0) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            point(e);
          }}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) point(e);
          }}
        >
          <div
            className={css.dots}
            aria-hidden="true"
            style={{
              maskImage: `radial-gradient(ellipse 31% 78% at ${x}% ${100 - y}%, black, transparent)`,
            }}
          />
          <span
            className={css.knob}
            aria-hidden="true"
            style={{ left: x + "%", bottom: y + "%" }}
          />
          <input
            type="range"
            aria-label="Pace"
            disabled={disabled}
            value={x}
            aria-valuetext={pace[level(x)] + " pace, " + x + "%"}
            onChange={(e) => update(e.target.valueAsNumber, y)}
          />
          <input
            type="range"
            aria-label="Effects intensity"
            disabled={disabled}
            value={y}
            aria-valuetext={detail[level(y)] + " effects, " + y + "%"}
            onChange={(e) => update(x, e.target.valueAsNumber)}
          />
        </div>
        <div className={css.ends}>
          <span>Podcast</span>
          <span>Jump cut</span>
        </div>
      </div>
      <div className={css.value}>
        <span>{pace[level(x)]} pace</span> ·{" "}
        <span>{detail[level(y)]} effects</span>
      </div>
    </div>
  );
}
