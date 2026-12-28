import React from "react";
import { Img, staticFile } from "remotion";
import type { TH1Beat, TH1Run, TH1Sprite } from "./th1-math";
import {
  TH1_SPRITE_COLS, TH1_SPRITE_FRAMES, th1Sprite, th1SpriteFrame,
} from "./th1-math";

// One drawing surface, evaluated entirely from source time (including reverse seeks).
const range = (length: number) => Array.from({ length }, (_, i) => i);
const clamp = (x: number) => Math.max(0, Math.min(1, x));
const arrive = (x: number) => 1 - (1 - clamp(x)) ** 4;
const ease = (x: number) => clamp(x) ** 2 * (3 - 2 * clamp(x));
const red = "#eb233c";

const hex = (h: string) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const mix = (a: string, b: string, f: number) => {
  const A = hex(a), B = hex(b), k = clamp(f);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * k)).join(",")})`;
};

type Node = { label: string; at: number };
type Board = { kind: string; start: number; end: number; nodes: Node[]; cues: TH1Beat[] };
type Scene = { vector: React.ReactNode; icons?: React.ReactNode };
type Focus = { w: number; since: number; current: boolean };

// Reserve all final positions before the first reveal so earlier labels don't
// jump when the next word arrives. A callback can highlight an existing node.
function boards(run: TH1Run) {
  const result: Board[] = [];
  let board: Board | undefined;
  for (const beat of run.beats) {
    if (beat.action === "clear" || beat.asset) {
      if (board) board.end = beat.t;
      board = undefined;
      continue;
    }
    if (beat.action === "hold") continue;
    if (!board || beat.kind !== board.kind || beat.action === "transform") {
      if (board) board.end = beat.t;
      board = { kind: beat.kind, start: beat.t, end: run.t1, nodes: [], cues: [] };
      result.push(board);
    }
    board.cues.push(beat);
    const prior = board.nodes;
    const labels = beat.labels.map(l => l.trim()).filter(Boolean);
    let offset = 0;
    for (const label of labels) {
      if (!prior.some(n => n.label === label)) prior.push({ label, at: beat.t + offset++ * 0.12 });
    }
  }
  return result;
}

// Smoothly cross-fade focus between nodes instead of snapping the active state.
function focusWeights(nodes: Node[], cues: TH1Beat[], t: number): Focus[] {
  let current = -1, currentSince = 0, prev = -1, prevSince = 0;
  for (const cue of cues) {
    if (cue.t > t) break;
    const label = cue.labels.at(-1)?.trim();
    const idx = label ? nodes.findIndex(n => n.label === label) : -1;
    if (idx >= 0 && idx !== current) {
      prev = current;
      prevSince = currentSince;
      current = idx;
      currentSince = cue.t;
    }
  }
  const prevBase = prev >= 0 ? arrive((currentSince - prevSince) / .34) : 0;
  return nodes.map((_, i) => {
    if (i === current) return { w: arrive((t - currentSince) / .34), since: currentSince, current: true };
    if (i === prev) return { w: prevBase * (1 - ease((t - currentSince) / .3)), since: prevSince, current: false };
    return { w: 0, since: 0, current: false };
  });
}

function caption(label: string, y: number, width: number, size = 43) {
  const units = Array.from(label).reduce((sum, c) => sum + (/[ilr1 .,]/.test(c) ? 0.36 : /[MW@]/.test(c) ? 0.98 : 0.68), 0);
  return <text x="0" y={y} fill="currentColor" textAnchor="middle" fontSize={Math.min(size, width / Math.max(1, units))}
    fontWeight="750" letterSpacing="-0.035em">{label}</text>;
}

function TH1SpriteImg({ name, frame, size }: { name: TH1Sprite; frame: number; size: number }) {
  const f = Math.max(0, Math.min(TH1_SPRITE_FRAMES - 1, Math.round(frame)));
  const col = f % TH1_SPRITE_COLS;
  const row = Math.floor(f / TH1_SPRITE_COLS);
  const scale = size / 320;
  return <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
    <Img src={staticFile(`th1/${name}.webp`)} style={{
      position: "absolute", left: -col * 320 * scale, top: -row * 320 * scale,
      width: 1600 * scale, height: 1280 * scale, maxWidth: "none", display: "block",
    }}/>
  </div>;
}

function Star({ x, y, size, color, opacity = 1, t = 0, phase = 0 }: {
  x: number; y: number; size: number; color: string; opacity?: number; t?: number; phase?: number;
}) {
  const twinkle = 0.72 + 0.28 * Math.sin(t * 2.3 + phase);
  const rotate = 10 * Math.sin(t * 0.85 + phase);
  return <div style={{ position: "absolute", left: x - size / 2, top: y - size / 2, width: size, height: size,
    opacity: opacity * twinkle, transform: `rotate(${rotate}deg)`, pointerEvents: "none" }}>
    <svg width={size} height={size} viewBox="-16 -16 32 32" style={{ display: "block", overflow: "visible" }}>
      <path d="M0 -15 Q2.1 -2.1 15 0 Q2.1 2.1 0 15 Q-2.1 2.1 -15 0 Q-2.1 -2.1 0 -15Z" fill={color}/>
    </svg>
  </div>;
}

function IconStage({ name, frame, x, y, scale = 1, opacity = 1, light, focus = 0,
  pulseSince = 0, pulseOn = false, t, size, radius, floatPhase = 0 }: {
  name: TH1Sprite; frame: number; x: number; y: number; scale?: number; opacity?: number; light: boolean;
  focus?: number; pulseSince?: number; pulseOn?: boolean; t: number; size: number; radius: number; floatPhase?: number;
}) {
  const pulseP = pulseOn ? clamp((t - pulseSince) / 0.85) : 1;
  const pulseE = 1 - (1 - pulseP) ** 3;
  const pulseSize = radius * 2 + 150 * pulseE;
  const disc = light
    ? "linear-gradient(145deg,#ffffff 0%,#f4f1ea 46%,#ddd8cc 100%)"
    : "linear-gradient(145deg,#3b3c47 0%,#25262e 48%,#111218 100%)";
  const rim = light ? "rgba(20,21,25,.09)" : "rgba(255,255,255,.1)";
  const star = light ? "#eb233c" : "#ff6270";
  const starAlt = light ? "#ff8a94" : "#ffffff";
  return <div style={{ position: "absolute", left: 0, top: 0, width: 0, height: 0, opacity,
    transform: `translate(${x}px, ${y}px) scale(${scale})`, pointerEvents: "none" }}>
    <div style={{ position: "absolute", left: -radius * 2.1, top: -radius * 2.1, width: radius * 4.2, height: radius * 4.2,
      borderRadius: "50%", background: `radial-gradient(circle, rgba(235,35,60,${light ? .16 : .3}), transparent 64%)`, opacity: focus }}/>
    {pulseP < 1 && <div style={{ position: "absolute", left: -pulseSize / 2, top: -pulseSize / 2, width: pulseSize, height: pulseSize,
      borderRadius: "50%", border: `2.5px solid rgba(235,35,60,${(1 - pulseP) * .5})` }}/>}
    {focus > .01 && <div style={{ position: "absolute", left: -radius, top: -radius, width: radius * 2, height: radius * 2, borderRadius: "50%",
      boxShadow: `0 0 0 3px rgba(235,35,60,${.95 * focus}), 0 0 0 9px rgba(235,35,60,${.15 * focus})` }}/>}
    <div style={{ position: "absolute", left: -radius, top: -radius, width: radius * 2, height: radius * 2, borderRadius: "50%",
      background: disc, boxShadow: [
        `0 ${light ? 18 : 26}px ${light ? 30 : 44}px -16px rgba(0,0,0,${light ? .42 : .8})`,
        `0 0 0 1.5px ${rim}`,
        `inset 0 2px 0 rgba(255,255,255,${light ? .95 : .14})`,
        `inset 0 -12px 22px rgba(0,0,0,${light ? .08 : .34})`,
      ].join(", ") }}>
      <div style={{ position: "absolute", inset: 9, borderRadius: "50%", border: `1px solid ${rim}` }}/>
      <div style={{ position: "absolute", left: (radius * 2 - size) / 2,
        top: (radius * 2 - size) / 2 - radius * .12 + 2.4 * Math.sin(t * 1.35 + floatPhase),
        width: size, height: size, transform: `scale(${1 + .055 * focus})`, transformOrigin: "50% 55%",
        filter: `drop-shadow(0 ${light ? 9 : 13}px ${light ? 10 : 14}px rgba(0,0,0,${light ? .3 : .5})) drop-shadow(0 2px 2px rgba(0,0,0,${light ? .12 : .3}))` }}>
        <TH1SpriteImg name={name} frame={frame} size={size}/>
      </div>
    </div>
    {focus > .01 && <>
      <Star x={radius * .84} y={-radius * .98} size={Math.max(24, radius * .44)} color={star} opacity={focus} t={t} phase={floatPhase}/>
      <Star x={-radius * .8} y={-radius * .64} size={Math.max(13, radius * .22)} color={starAlt} opacity={focus * .9} t={t} phase={floatPhase + 1.7}/>
      <div style={{ position: "absolute", left: -radius * 1.0, top: radius * .45, width: Math.max(7, radius * .1),
        height: Math.max(7, radius * .1), borderRadius: "50%", background: star,
        opacity: focus * (.55 + .35 * Math.sin(t * 2.1 + floatPhase)) }}/>
    </>}
  </div>;
}

export function BoardBackdrop({ light }: { light: boolean }) {
  const dot = light ? "rgba(20,21,25,.15)" : "rgba(255,255,255,.16)";
  const line = light ? "rgba(20,21,25,.06)" : "rgba(255,255,255,.06)";
  const rib = light ? "rgba(20,21,25,.026)" : "rgba(255,255,255,.032)";
  const fade = "linear-gradient(to bottom, black 0%, black 64%, transparent 96%)";
  const dotsMask = "radial-gradient(86% 66% at 50% 36%, black 22%, transparent 100%)";
  const bottomFade = "linear-gradient(to bottom, #000 0%, #000 58%, transparent 68%)";
  return <div aria-hidden style={{ position: "absolute", inset: 0, pointerEvents: "none",
    maskImage: bottomFade, WebkitMaskImage: bottomFade }}>
    <div style={{ position: "absolute", inset: 0, background: light
      ? "radial-gradient(115% 62% at 50% 4%, #fffdf8 0%, rgba(255,253,248,0) 64%), radial-gradient(58% 34% at 50% 58%, rgba(235,35,60,.06), transparent 72%)"
      : "radial-gradient(110% 58% at 50% 6%, #17181f 0%, rgba(23,24,31,0) 66%), radial-gradient(58% 34% at 50% 58%, rgba(235,35,60,.15), transparent 72%)" }}/>
    <div style={{ position: "absolute", inset: 0,
      backgroundImage: `linear-gradient(to right, ${line} 1px, transparent 1px), linear-gradient(to bottom, ${line} 1px, transparent 1px)`,
      backgroundSize: "108px 108px", backgroundPosition: "0 18px",
      maskImage: fade, WebkitMaskImage: fade }}/>
    <div style={{ position: "absolute", inset: 0,
      backgroundImage: `radial-gradient(circle, ${dot} 1.45px, transparent 1.85px)`,
      backgroundSize: "18px 18px", backgroundPosition: "9px 9px",
      maskImage: dotsMask, WebkitMaskImage: dotsMask }}/>
    <div style={{ position: "absolute", inset: 0,
      backgroundImage: `repeating-linear-gradient(90deg, ${rib} 0 1px, transparent 1px 9px)`,
      maskImage: "linear-gradient(to bottom, black 0%, transparent 80%)",
      WebkitMaskImage: "linear-gradient(to bottom, black 0%, transparent 80%)" }}/>
  </div>;
}

function BoardMotif({ light, t }: { light: boolean; t: number }) {
  const cx = 540, cy = 726;
  const ink = light ? "#141519" : "#ffffff";
  const ticks = range(72).map(i => {
    const a = i * Math.PI * 2 / 72;
    const major = i % 6 === 0;
    const r1 = 404, r2 = major ? 424 : 414;
    return <line key={i} x1={cx + Math.cos(a) * r1} y1={cy + Math.sin(a) * r1}
      x2={cx + Math.cos(a) * r2} y2={cy + Math.sin(a) * r2}
      stroke={i % 18 === 0 ? red : ink} strokeWidth={i % 18 === 0 ? 3 : 2}
      opacity={i % 18 === 0 ? .55 : (light ? .16 : .2)} strokeLinecap="round"/>;
  });
  return <svg viewBox="0 0 1080 1920" width="1080" height="1920" aria-hidden
    style={{ position: "absolute", inset: 0, pointerEvents: "none", overflow: "hidden" }}>
    <g opacity={light ? .8 : .9}>
      <circle cx={cx} cy={cy} r="398" fill="none" stroke={ink} strokeWidth="1.5" opacity={light ? .14 : .16}
        strokeDasharray="1 9" strokeLinecap="round"/>
      <circle cx={cx} cy={cy} r="448" fill="none" stroke={ink} strokeWidth="1.5" opacity={light ? .08 : .1}/>
      <g transform={`rotate(${(t * 1.4) % 360} ${cx} ${cy})`}>{ticks}</g>
    </g>
  </svg>;
}

function defs(light: boolean) {
  return <>
    <linearGradient id="th1-base" x1="0" y1="0" x2=".3" y2="1">
      <stop stopColor={light ? "#ffffff" : "#33343d"}/>
      <stop offset="1" stopColor={light ? "#e7e3da" : "#121318"}/>
    </linearGradient>
    <linearGradient id="th1-card-active" x1="0" y1="0" x2=".85" y2="1">
      <stop stopColor={light ? "#24252d" : "#2b2c35"}/>
      <stop offset="1" stopColor={light ? "#111217" : "#131419"}/>
    </linearGradient>
    <linearGradient id="th1-red" x1=".1" y1="0" x2=".85" y2="1">
      <stop stopColor="#ff5a66"/><stop offset=".55" stopColor="#de1730"/><stop offset="1" stopColor="#a1051e"/>
    </linearGradient>
    <radialGradient id="th1-spot">
      <stop stopColor="#eb233c" stopOpacity={light ? ".13" : ".26"}/>
      <stop offset=".55" stopColor="#eb233c" stopOpacity={light ? ".045" : ".09"}/>
      <stop offset="1" stopColor="#eb233c" stopOpacity="0"/>
    </radialGradient>
    <radialGradient id="th1-warm">
      <stop stopColor={light ? "#ffd9a3" : "#ffb36b"} stopOpacity={light ? ".2" : ".1"}/>
      <stop offset="1" stopColor={light ? "#ffd9a3" : "#ffb36b"} stopOpacity="0"/>
    </radialGradient>
    <linearGradient id="th1-kraft" x1="0" x2=".86" y1="0" y2="1">
      <stop stopColor="#ffe8bd"/><stop offset=".48" stopColor="#dfb67c"/><stop offset="1" stopColor="#c69456"/>
    </linearGradient>
    <filter id="th1-shadow" x="-25%" y="-40%" width="150%" height="200%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" floodColor="#000000" floodOpacity={light ? ".16" : ".5"}/>
    </filter>
    <filter id="th1-shadow-sm" x="-30%" y="-50%" width="160%" height="220%">
      <feDropShadow dx="0" dy="5" stdDeviation="6" floodColor="#000000" floodOpacity={light ? ".18" : ".55"}/>
    </filter>
    <filter id="th1-blur" x="-30%" y="-60%" width="160%" height="220%">
      <feGaussianBlur stdDeviation="16"/>
    </filter>
  </>;
}

function chapterRows(allNodes: Node[], offset: number, t: number, light: boolean, kind: string,
  cues: TH1Beat[], title: string): Scene {
  const nodes = allNodes.slice(offset, offset + 6);
  const focus = focusWeights(allNodes, cues, t);
  const step = Math.min(152, 790 / nodes.length);
  const isCopy = kind === "script" || kind === "prompt" || kind === "cta";
  const rows = nodes.map(({ label, at }, j) => {
    const p = arrive((t - at) / .43);
    const f = focus[offset + j] ?? { w: 0, since: 0, current: false };
    const y = 748 + (j - (nodes.length - 1) / 2) * step;
    const h = step * .81;
    const x0 = 540 + 58 * (1 - p);
    return { label, at, p, w: f.w, f, y, h, x0 };
  });
  const vector = rows.map(({ label, p, w, y, h, x0 }, j) => {
    const size = Math.min(52, h * .43);
    const textColor = mix(light ? "#141519" : "#fafaf8", "#fafaf8", w);
    return <g key={j} transform={`translate(${x0} ${y})`} opacity={p}>
      <rect x="-407" y={-h / 2 - 6} width="814" height={h + 12} rx="26" fill={red} opacity={.16 * w} filter="url(#th1-blur)"/>
      <rect x="-401" y={-h / 2} width="802" height={h} rx="22" fill="url(#th1-base)"
        stroke={light ? "#d0cbc1" : "#4b4c56"} strokeWidth="2" filter="url(#th1-shadow)"/>
      <rect x="-401" y={-h / 2} width="802" height={h} rx="22" fill="url(#th1-card-active)"
        stroke="#ff5563" strokeWidth="2.5" opacity={w}/>
      <rect x="-401" y={-h / 2} width="802" height={h} rx="22" fill="none"
        stroke="#ffffff" strokeOpacity={light ? .55 : .08} strokeWidth="1.5" opacity={1 - w}/>
      <rect x={-401 + 14} y={-h / 2 + 16} width="7" height={h - 32} rx="3.5" fill="url(#th1-red)" opacity={w}/>
      <rect x={-382} y={-h / 2 + 2} width="764" height="1.6" rx=".8" fill="#fff" opacity={light ? .85 - .65 * w : .12}/>
      <g transform={`translate(${isCopy ? 0 : 34} 0)`} color={textColor}>
        {caption(label, size * .34, isCopy ? 730 : 590, size)}
      </g>
    </g>;
  });
  const icons = rows.map(({ label, at, p, w, f, y, h, x0 }, j) => {
    const mark = w > .01
      ? <Star x={x0 + 356} y={y - 2} size={24} color={light ? "#eb233c" : "#ff6270"} opacity={p * w} t={t} phase={j}/>
      : null;
    if (isCopy) return <React.Fragment key={j}>{mark}</React.Fragment>;
    const radius = Math.min(46, h * .33);
    const size = Math.min(140, h * 1.12);
    return <React.Fragment key={j}>
      <IconStage name={th1Sprite(label, kind, title)} frame={th1SpriteFrame(t - at)}
        x={x0 - 320} y={y} opacity={p} light={light}
        focus={w} pulseSince={f.since} pulseOn={f.current} t={t} size={size} radius={radius} floatPhase={j * 1.4}/>
      {mark}
    </React.Fragment>;
  });
  return { vector, icons };
}

function crowd(node: Node, start: number, t: number, light: boolean): Scene {
  const elapsed = t - start;
  const p = arrive(elapsed / .46);
  const wave = clamp((t - node.at) / .83);
  const vector = <g transform="translate(540 712)">
    {range(6).map(ring => {
      const radius = 146 + 42 * ring;
      const n = 22 + 7 * ring;
      const a = arrive((elapsed - ring * .053) / .54);
      return <g key={ring} opacity={a}>
        {range(n).map(i => {
          const angle = (i + ring * .5) * 2 * Math.PI / n;
          const r = radius * (.77 + .23 * a);
          const lit = wave > (ring + i / n) / 6;
          return <path key={i} transform={`translate(${(r * Math.cos(angle)).toFixed(2)} ${(r * Math.sin(angle)).toFixed(2)})`}
            d="M-4.6 -5.5a4.6 4.6 0 1 0 9.2 0a4.6 4.6 0 1 0 -9.2 0M-9.2 9.2q0-8.2 9.2-8.2t9.2 8.2Z"
            fill={lit ? red : "currentColor"} opacity={lit ? 1 - ring * .1 : light ? .2 : .24}/>;
        })}
      </g>;
    })}
    <circle r={372 * arrive(elapsed / .85)} fill="none" stroke="currentColor" opacity={light ? .22 : .3}
      strokeWidth="2" strokeDasharray="2 8" strokeLinecap="round"/>
    {caption(node.label, 440, 835, 57)}
  </g>;
  const icons = <IconStage name={th1Sprite(node.label, "audience")} frame={th1SpriteFrame(elapsed)}
    x={540} y={712} scale={.84 + .16 * p} opacity={p} light={light}
    focus={1} pulseSince={start} pulseOn={true} t={t} size={262} radius={112} floatPhase={.8}/>;
  return { vector, icons };
}

function flow(board: Board, runTitle: string, t: number, variant: string, light: boolean): Scene {
  const { nodes, kind } = board;
  const radial = kind === "radial";
  const count = nodes.length;
  const radialLayout = radial && count >= 3;
  const points: [number, number][] = nodes.map((_, i) => {
    if (count === 1) return [540, 672];
    if (count === 2) return i ? [773, 887] : [307, 562];
    if (radialLayout) {
      if (!i) return [540, 700];
      const leaves = count - 1;
      const angles = leaves === 2 ? [Math.PI, 0]
        : leaves === 3 ? [Math.PI, -0.86, 0.86]
        : [-2.4, -0.74, 0.74, 2.4];
      const rx = leaves === 3 ? 326 : 318;
      const ry = leaves === 2 ? 0 : leaves === 3 ? 236 : 230;
      const a = angles[i - 1];
      return [540 + rx * Math.cos(a), 700 + ry * Math.sin(a)];
    }
    return [261 + 558 * i / (count - 1), 489 + 496 * i / (count - 1)];
  });
  const radiusAt = (i: number) => count === 1 ? 124 : count === 2 ? 100 : radialLayout ? (i === 0 ? 98 : 78) : 96;
  const iconSizeAt = (i: number) => count === 1 ? 286 : count === 2 ? 240 : radialLayout ? (i === 0 ? 236 : 198) : 236;
  const labelAt = (i: number) => {
    if (count === 1) return { offset: 196, width: 815, size: 64 };
    if (count === 2) return { offset: 160, width: 417, size: 47 };
    if (radialLayout) return i === 0
      ? { offset: 162, width: 300, size: 42 }
      : { offset: 138, width: 236, size: 38 };
    return { offset: 158, width: 344, size: 40 };
  };
  const focus = focusWeights(nodes, board.cues, t);

  const paths = nodes.map((_, i) => {
    if (!i) return "";
    const from = radialLayout ? 0 : i - 1;
    const [x1, y1] = points[from];
    const [x2, y2] = points[i];
    const r1 = radiusAt(from), r2 = radiusAt(i);
    if (radialLayout) {
      const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
      const ux = dx / len, uy = dy / len;
      const sx = x1 + ux * (r1 + 12), sy = y1 + uy * (r1 + 12);
      const ex = x2 - ux * (r2 + 12), ey = y2 - uy * (r2 + 12);
      const bend = 18 * (i % 2 ? 1 : -1);
      const mx = (sx + ex) / 2 - uy * bend, my = (sy + ey) / 2 + ux * bend;
      return `M${sx.toFixed(1)} ${sy.toFixed(1)} Q${mx.toFixed(1)} ${my.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
    }
    const sx = x1 + r1 + 14, sy = y1;
    const ex = x2, ey = y2 - r2 - 14;
    const hx = Math.abs(ex - sx), vy = Math.abs(ey - sy);
    const q = Math.min(72, hx * 0.52, vy * 0.52);
    if (hx < 40 || vy < 40) return `M${sx} ${sy} L${ex} ${ey}`;
    return `M${sx} ${sy} H${(ex - q).toFixed(1)} Q${ex} ${sy} ${ex} ${(sy + q).toFixed(1)} V${ey}`;
  });

  const singleRise = count === 1 ? arrive((t - nodes[0].at) / .7) : 1;
  const vector = <>
    {count === 1 && <g transform={`translate(${points[0][0]} ${points[0][1]}) scale(${.82 + .18 * singleRise})`}
      fill="none" stroke="currentColor">
      <circle r="178" strokeWidth="2" opacity={.18 * singleRise}/>
      <circle r="194" strokeWidth="10" strokeDasharray="2 15.2" strokeLinecap="round" opacity={.26 * singleRise}/>
    </g>}
    {nodes.map((node, i) => {
      if (!i) return null;
      const p = ease((t - node.at + .14) / .52);
      const w = focus[i].w;
      return <g key={`c${i}`} fill="none" strokeLinecap="round">
        <path d={paths[i]} stroke="currentColor" opacity={.2 * p} strokeWidth="3.5"/>
        {w > .01 && p > 0 && <path d={paths[i]} stroke={red} opacity={.16 * w} strokeWidth="15"
          pathLength="1" strokeDasharray="1" strokeDashoffset={1 - p}/>}
        <path d={paths[i]} stroke={w > .01 ? "url(#th1-red)" : "currentColor"} opacity={.42 + .58 * w}
          strokeWidth={3.5 + 1.4 * w} pathLength="1" strokeDasharray="1" strokeDashoffset={1 - p}/>
        {w > .01 && p > .98 && <path d={paths[i]} stroke="#fff" opacity={.8 * w} strokeWidth="3.4"
          pathLength="100" strokeDasharray="9 91" strokeDashoffset={-(((t - focus[i].since) * 46) % 100)}/>}
      </g>;
    })}
    {nodes.map((_, i) => <circle key={`s${i}`} cx={points[i][0]} cy={points[i][1]} r={radiusAt(i) * 3}
      fill="url(#th1-spot)" opacity={focus[i].w}/>)}
    {nodes.map(({ label, at }, i) => {
      const [x, y] = points[i];
      const delay = i && variant !== "B" ? .12 : 0;
      const rise = arrive((t - at - delay) / .44);
      const p = variant === "B" && i ? .33 * arrive((t - at + .12) / .2) + .67 * arrive((t - at - .12) / .36) : rise;
      const { offset, width, size } = labelAt(i);
      return <g key={i} transform={`translate(${x} ${y + 39 * (1 - rise)}) scale(${.94 + .06 * rise})`} opacity={p}>
        {caption(label, offset, width, size)}
      </g>;
    })}
  </>;

  const icons = nodes.map(({ label, at }, i) => {
    const [x, y] = points[i];
    const delay = i && variant !== "B" ? .12 : 0;
    const rise = arrive((t - at - delay) / .44);
    const p = variant === "B" && i ? .33 * arrive((t - at + .12) / .2) + .67 * arrive((t - at - .12) / .36) : rise;
    const f = focus[i];
    return <IconStage key={i} name={th1Sprite(label, board.kind, runTitle)} frame={th1SpriteFrame(t - at - delay)}
      x={x} y={y + 39 * (1 - rise)} scale={.94 + .06 * rise} opacity={p} light={light}
      focus={f.w} pulseSince={f.since} pulseOn={f.current} t={t} size={iconSizeAt(i)} radius={radiusAt(i)} floatPhase={i * 1.6}/>;
  });

  return { vector, icons };
}

// Quantities come only from the plan. One object per bag means that the
// audience can verify the shortfall before its label even appears.
function orderGrid(nodes: Node[], t: number, light: boolean): Scene | null {
  if (!/^\d+ ordered$/i.test(nodes[0].label) || nodes.length > 3) return null;
  const [, delivered, missing] = nodes;
  if (delivered && !/^\d+ delivered$/i.test(delivered.label)) return null;
  if (missing && !/^\d+ pending$/i.test(missing.label)) return null;
  const total = parseInt(nodes[0].label, 10);
  const done = delivered ? parseInt(delivered.label, 10) : 0;
  if (total < 1 || total > 12 || done > total ||
      (missing && done + parseInt(missing.label, 10) !== total)) return null;
  const columns = Math.min(4, total);
  const rows = Math.ceil(total / columns);
  const pitch = Math.min(258, 696 / rows);
  const vector = <>
    <ellipse cx="540" cy="636" rx="470" ry="330" fill="url(#th1-warm)"/>
    {range(total).map(i => {
      const p = arrive((t - nodes[0].at - i * .052) / .43);
      const ok = delivered && i < done ? arrive((t - delivered.at - i * .061) / .31) : 0;
      const pending = missing && i >= done ? arrive((t - missing.at - (i - done) * .09) / .31) : 0;
      const x = 540 + ((i % columns) - (columns - 1) / 2) * 213;
      const y = 656 + (Math.floor(i / columns) - (rows - 1) / 2) * pitch;
      return <g key={i} transform={`translate(${x} ${y + 65 * (1 - p) - 9 * pending}) scale(${(.88 + .12 * p) * pitch / 258})`} opacity={p}>
        <ellipse rx="83" ry="10" cy="90" fill="#000" opacity={light ? .11 : .6}/>
        <g opacity={1 - .83 * pending}>
          <path d="M-15 -43V-68a26 26 0 0 1 52 0V-43" stroke="#a57444" fill="none" strokeWidth="6"/>
          <path d="M-61 -47L-44 -60H61L74 73 54 85Z" fill="#af7942"/>
          <path d="M61 -60L59 66 72 73Z" fill="#7d4e2f"/>
          <path d="M-61 -47H49L55 85H-70Z" fill="url(#th1-kraft)" stroke="#f0d5a8" strokeWidth="1.2"/>
          <path d="M-68 69L-51 53H37L54 69M-60 -44H48" fill="none" stroke="#835427" opacity=".26"/>
          <path d="M-33 -28V-59a26 26 0 0 1 52 0V-28" stroke="#694223" fill="none" strokeWidth="6" strokeLinecap="round"/>
          <path d="M-33 -30V-60a26 26 0 0 1 52 0V-30" stroke="#fff0ce" fill="none" strokeWidth="3"/>
        </g>
        <g opacity={ok} transform={`translate(42 59) scale(${.72 + .28 * ok})`}>
          <circle r="30" fill="#0b9a63" stroke="#d7fce5" strokeWidth="2"/>
          <path d="M-14 -1L-4 10 15 -10" pathLength="1" strokeDasharray="1" strokeDashoffset={1 - ok}
            strokeLinecap="round" strokeLinejoin="round" stroke="#fff" strokeWidth="6" fill="none"/>
        </g>
        <g opacity={pending}>
          <rect x="-89" y="-116" width="178" height="222" rx="24" fill="none" stroke={red} strokeWidth="4" strokeDasharray="10 9"/>
          <circle cy="6" r="28" fill="url(#th1-red)"/>
          <path d="M-11 6H11" stroke="#fff" strokeWidth="5" strokeLinecap="round"/>
        </g>
      </g>;
    })}
    {nodes.slice(0, 3).map((n, i) => {
      const p = arrive((t - n.at) / .38);
      const hot = i === 2;
      const y = 1042 + 23 * (1 - p);
      return <g key={i} transform={`translate(${540 + (i - (nodes.length - 1) / 2) * 289} ${y})`} opacity={p}>
        {hot && <rect x="-137" y="-47" width="274" height="94" rx="47" fill="url(#th1-red)" filter="url(#th1-shadow-sm)"/>}
        {!hot && <rect x="-137" y="-47" width="274" height="94" rx="47" fill="url(#th1-base)"
          stroke={light ? "#cbc6bc" : "#4b4c56"} strokeWidth="2" filter="url(#th1-shadow-sm)"/>}
        <rect x="-121" y="-38" width="242" height="1.6" rx=".8" fill="#fff" opacity={hot ? .42 : light ? .9 : .14}/>
        <g color={hot ? "#fff" : undefined}>{caption(n.label, 13, 244, 42)}</g>
      </g>;
    })}
  </>;
  let icons: React.ReactNode = null;
  if (nodes.length >= 3) {
    const mark = nodes[2];
    const markP = arrive((t - mark.at) / .4);
    if (markP > .01) {
      const markX = 540 + (2 - (nodes.length - 1) / 2) * 289;
      const markY = 1042 + 23 * (1 - markP);
      icons = <Star x={markX + 122} y={markY - 40} size={26} color={light ? "#eb233c" : "#ff6270"}
        opacity={markP} t={t} phase={.6}/>;
    }
  }
  return { vector, icons };
}

function art(board: Board, runTitle: string, t: number, light: boolean, variant: string): Scene | null {
  const { kind, nodes, start } = board;
  const latest = nodes.filter(n => n.at <= t).at(-1);
  if (!latest) return null;
  if (kind === "chapters") {
    const grid = orderGrid(nodes, t, light);
    if (grid) return grid;
  }
  if (kind === "audience") {
    const focus = focusWeights(nodes, board.cues, t);
    const current = focus.findIndex(f => f.current);
    return crowd(nodes[Math.max(0, current)] ?? latest, start, t, light);
  }
  if (["pipeline", "roadmap", "calendar", "radial"].includes(kind) && nodes.length <= (kind === "radial" ? 5 : 3)) {
    return flow(board, runTitle, t, variant, light);
  }
  const focus = focusWeights(nodes, board.cues, t);
  const idx = Math.max(0, focus.findIndex(f => f.current));
  const offset = Math.floor(idx / 6) * 6;
  return chapterRows(nodes, offset, t, light, kind, board.cues, runTitle);
}

export function TH1Board({ run, t, variant = "A" }: { run: TH1Run; t: number; variant?: string }) {
  const light = run.layout === "light";
  return <div style={{ position: "absolute", inset: 0, color: light ? "#141519" : "#fafaf8", pointerEvents: "none" }}>
    <svg width="0" height="0" aria-hidden focusable="false" style={{ position: "absolute", width: 0, height: 0 }}>
      <defs>{defs(light)}</defs>
    </svg>
    <BoardBackdrop light={light}/>
    <BoardMotif light={light} t={t}/>
    {boards(run).map((b, i) => {
      if (t < b.start || t >= b.end + .16) return null;
      const exit = ease((t - b.end) / .16);
      const scene = art(b, run.title, t, light, variant);
      if (!scene) return null;
      return <div key={i} style={{ position: "absolute", inset: 0, opacity: 1 - exit, transform: `translateY(${-24 * exit}px)` }}>
        <svg viewBox="0 0 1080 1920" width="1080" height="1920" style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
          {scene.vector}
        </svg>
        <div style={{ position: "absolute", inset: 0 }}>{scene.icons}</div>
      </div>;
    })}
  </div>;
}
