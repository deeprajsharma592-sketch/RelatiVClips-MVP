import atlas from "../studio/atlas.json";
import river from "../studio/river.json";
import type { Cue, Style } from "./plan";
export const illustrations = {
  regional: "Siliguri close-up",
  corridor: "Traffic bottleneck",
  rail: "Rail crossing",
  waterway: "Cargo ship",
  network: "Branching routes",
  city: "City at dusk",
  mechanism: "Gear train",
  spotlight: "Word spotlight",
};
export type Illustration = keyof typeof illustrations;
const cues: [RegExp, Illustration][] = [
  [/\b(rail\w*|trains?|tracks?|locomotive\w*)\b/i, "rail"],
  [
    /\b(ships?|river\w*|ports?|waterway\w*|boats?|ocean\w*|maritime)\b/i,
    "waterway",
  ],
  [
    /\b(corridors?|bottleneck\w*|roads?|traffic|squeeze\w*|trucks?|highway\w*)\b/i,
    "corridor",
  ],
  [
    /\b(connect\w*|network\w*|alternate|routes?|branches|links?|paths?)\b/i,
    "network",
  ],
  [
    /\b(cities|city|skyline|buildings?|towns?|markets?|urban|downtown)\b/i,
    "city",
  ],
  [/\b(gears?|cogs?|gearbox|clockwork|transmission)\b/i, "mechanism"],
];
export type Take = {
  start: number;
  end: number;
  kind: Illustration | "base";
  focus: string;
  angle: number;
};
// Group short caption fragments. Long holds get an insert independent of caption changes.
export function directShots(
  lines: Cue[],
  style: Style,
  duration: number,
): Take[] {
  if (
    !lines.length ||
    style.startsWith("th") ||
    !(duration > 0 && duration <= 301)
  )
    return [];
  const cuts = [0];
  const siliguri =
    style === "map_explainer" &&
    lines.some((l) => /\bsiliguri\b/i.test(l.text));
  for (const { start } of lines.slice(1)) {
    if (start - cuts.at(-1)! >= 1.5 && duration - start >= 1.5)
      cuts.push(start);
  }
  cuts.push(duration);
  const shots: Take[] = [];
  for (let i = 1; i < cuts.length; i++) {
    const length = cuts[i] - cuts[i - 1],
      count = Math.ceil(length / 3.5);
    for (let j = 0; j < count; j++) {
      const start = cuts[i - 1] + (length * j) / count,
        end = cuts[i - 1] + (length * (j + 1)) / count;
      const text = lines
        .filter(
          (l, k) => l.start < end && (lines[k + 1]?.start ?? duration) > start,
        )
        .map((l) => l.text)
        .join(" ");
      const focus =
        text
          .match(/[\p{L}\p{N}%-]+/gu)
          ?.sort((a, b) => b.length - a.length)[0] ?? "";
      const last = shots.at(-1)?.kind;
      const match = cues.find(([re, key]) => key !== last && re.test(text));
      const fallback = siliguri ? "regional" : "base";
      const recent = shots.slice(-2).map((s) => s.kind);
      const kind =
        match?.[1] ??
        (recent.includes(fallback) &&
        last !== "spotlight" &&
        focus &&
        !/siliguri/i.test(text)
          ? "spotlight"
          : fallback);
      shots.push({
        start,
        end,
        kind,
        focus,
        angle: shots.filter((s) => s.kind === kind).length % 3,
      });
    }
  }
  return shots;
}
let boundaries: [string, Path2D][] | undefined, stream: Path2D | undefined;
export function illustrate(
  c: CanvasRenderingContext2D,
  kind: Illustration,
  w: number,
  h: number,
  p: number,
  focus: string,
  center = 0.43,
  angle = 0,
) {
  c.save();
  const u = Math.min(w, h),
    tau = Math.PI * 2;
  const gold = "#ffc565",
    ice = "#8ce4db",
    ink = "#0b1926",
    white = "#ffefd1";
  const bg = c.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0, kind === "city" ? "#291f49" : "#102a3f");
  bg.addColorStop(0.51, kind === "city" ? "#fd9564" : "#164454");
  bg.addColorStop(1, ink);
  c.fillStyle = bg;
  c.fillRect(0, 0, w, h);
  c.translate(w / 2, h * center);
  c.scale(u, u);
  function rect(x: number, y: number, b: number, d: number, color: string) {
    c.fillStyle = color;
    c.fillRect(x, y, b, d);
  }
  function disc(x: number, y: number, r: number, color: string) {
    c.fillStyle = color;
    c.beginPath();
    c.arc(x, y, r, 0, tau);
    c.fill();
  }
  function stroke(
    a: number,
    b: number,
    x: number,
    y: number,
    color: string,
    width: number,
  ) {
    c.beginPath();
    c.moveTo(a, b);
    c.lineTo(x, y);
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke();
  }
  if (kind === "regional") {
    const z =
      angle === 0
        ? 0.064 + 0.023 * p
        : angle === 1
          ? 0.144 + 0.056 * p
          : 0.125 - 0.055 * p;
    c.translate(angle === 0 ? -0.17 : angle === 1 ? 0.08 : -0.1 * p, 0);
    c.scale(z * 0.92, z);
    c.translate(-88.43, 26.73);
    boundaries ??= Object.entries(atlas).map(([name, parts]) => [
      name,
      new Path2D(parts.join("")),
    ]);
    for (const [name, path] of boundaries) {
      c.fillStyle =
        name === "India"
          ? "#147971"
          : name === "Bangladesh"
            ? "#21405b"
            : "#1e3447";
      c.strokeStyle = "#9ebdbd";
      c.lineWidth = 0.012;
      c.fill(path);
      c.stroke(path);
    }
    c.strokeStyle = "#77ccf3";
    c.lineWidth = 0.045;
    stream ??= new Path2D(river);
    c.stroke(stream);
    disc(88.43, -26.73, 0.24 + 0.08 * Math.sin(p * tau), "#ffd35a66");
    disc(88.43, -26.73, 0.084, gold);
    c.font = "bold " + 0.036 / z + "px Arial";
    c.textAlign = "center";
    c.fillStyle = white;
    c.fillText("Siliguri", 88.43, -26.73 - 0.065 / z);
    c.restore();
    return;
  } else if (kind === "city" || kind === "rail") {
    disc(0.21 - 0.04 * p, -0.12, 0.116, "#ffe2a7");
    for (let layer = 0; layer < 3; layer++) {
      for (let i = -18; i <= 18; i++) {
        const x = i * 0.09 - p * (0.03 + layer * 0.09),
          y = 0.087 * layer - 0.07 + 0.09 * Math.sin(i * 23 + layer * 12);
        rect(x, y, 0.091, 3, ["#735362", "#37364c", ink][layer]);
        for (let j = 0; j < 10; j++)
          for (let k = 0; k < 3; k++)
            if (Math.sin(i * 15 + j * 25 + k) > 0.23)
              rect(
                x + 0.014 + k * 0.024,
                y + 0.016 + j * 0.028,
                0.011,
                0.009,
                "#ffd89590",
              );
      }
    }
    if (kind === "rail") {
      rect(-2, 0.15, 4, 0.03, ink);
      rect(-2, 0.146, 4, 0.004, ice);
      for (let i = -12; i < 12; i++) rect(i * 0.24, 0.18, 0.024, 3, ink);
      for (let i = 0; i < 7; i++) {
        const x = 0.91 * p - 0.39 - i * 0.28;
        rect(x, 0.046, 0.273, 0.09, white);
        rect(x, 0.112, 0.273, 0.016, "#ef774c");
        for (let j = 0; j < 6; j++)
          rect(x + 0.013 + j * 0.043, 0.06, 0.03, 0.033, "#1b4553");
        for (const d of [0.04, 0.23]) disc(x + d, 0.136, 0.011, ink);
      }
    }
  } else if (kind === "waterway") {
    disc(-0.22, -0.1, 0.112, "#ffe6ad");
    for (let i = 0; i < 4; i++) {
      const x = 0.05 + i * 0.18 - p * 0.05;
      stroke(x, 0.05, x, -0.13, ink, 0.01);
      stroke(x - 0.04, -0.05, x + 0.13, -0.19, ink, 0.009);
      stroke(x + 0.1, -0.16, x + 0.1, 0, ink, 0.003);
    }
    rect(-2, 0.048, 4, 3, "#12617a");
    c.save();
    c.translate(-0.15 + 0.3 * p, 0.006 * Math.sin(p * tau));
    rect(-0.31, 0.005, 0.61, 0.07, ink);
    rect(-0.31, 0.052, 0.61, 0.012, "#ff7753");
    rect(-0.28, -0.106, 0.064, 0.111, white);
    rect(-0.29, -0.095, 0.09, 0.022, ink);
    for (let i = 0; i < 5; i++)
      for (let j = 0; j < (i % 3 === 0 ? 2 : 3); j++)
        rect(
          -0.195 + 0.093 * i,
          -0.033 - 0.038 * j,
          0.09,
          0.034,
          [gold, "#ea7856", ice][(i + j) % 3],
        );
    c.restore();
    for (let i = 0; i < 90; i++)
      rect(
        Math.sin(i * 23) - p * 0.15,
        0.073 + i * 0.006,
        0.03 + 0.02 * Math.cos(i),
        0.003,
        i % 3 ? "#9beee843" : "#e6ffa187",
      );
  } else if (kind === "corridor") {
    c.rotate(-0.19);
    for (let i = -3; i <= 3; i++) {
      c.beginPath();
      for (let k = -60; k <= 60; k++) {
        const x = k / 50;
        c.lineTo(x, i * (0.017 + 0.063 * (1 - Math.exp(-18 * x * x))));
      }
      c.strokeStyle = i === 0 ? gold : "#69b7be";
      c.lineWidth = 0.004;
      c.stroke();
      for (let j = 0; j < 7; j++) {
        const x = ((j * 0.29 + p * 0.72 + Math.abs(i) * 0.04) % 2) - 1;
        const y = i * (0.017 + 0.063 * (1 - Math.exp(-18 * x * x)));
        disc(x, y, 0.009, i ? ice : gold);
      }
    }
    for (const sign of [-1, 1]) {
      stroke(0, sign * 0.073, 0, sign * 0.25, gold, 0.004);
      disc(0, sign * 0.073, 0.01, gold);
    }
  } else if (kind === "network") {
    for (let j = -1; j <= 1; j++) {
      const y = j * 0.19;
      for (let k = 0; k < 3; k++) {
        const a = [
          [-0.39, 0],
          [-0.17, y],
          [0.17, y],
          [0.39, 0],
        ];
        const [x1, y1] = a[k],
          [x2, y2] = a[k + 1];
        stroke(x1, y1, x2, y2, "#78babc", 0.005);
        const f = (p * 2 + 0.22 * j + 1) % 1;
        disc(x1 + f * (x2 - x1), y1 + f * (y2 - y1), 0.011, gold);
        disc(x1, y1, 0.022, ink);
        disc(x1, y1, 0.011, ice);
      }
    }
    disc(0.39, 0, 0.03, gold);
  } else if (kind === "mechanism") {
    for (const sign of [-1, 1]) {
      c.save();
      c.translate(sign * 0.154, 0);
      c.rotate(p * sign * Math.PI + (sign === 1 ? Math.PI / 24 : 0));
      const color = sign === 1 ? gold : ice;
      for (let i = 0; i < 24; i++) {
        c.rotate(tau / 24);
        rect(-0.009, 0.136, 0.018, 0.028, color);
      }
      disc(0, 0, 0.146, color);
      disc(0, 0, 0.114, ink);
      for (let i = 0; i < 6; i++) {
        c.rotate(tau / 6);
        rect(-0.013, 0, 0.026, 0.122, color);
      }
      disc(0, 0, 0.044, color);
      disc(0, 0, 0.02, ink);
      c.restore();
    }
  } else {
    c.font = "bold 0.12px Georgia";
    c.textAlign = "center";
    c.textBaseline = "middle";
    const width = Math.min(0.82, c.measureText(focus).width + 0.065);
    c.rotate(-0.055 + 0.045 * p);
    rect(-width / 2, -0.092, width, 0.184, white);
    rect(-width / 2, 0.085, width * Math.min(1, 0.12 + p * 2), 0.013, gold);
    c.fillStyle = ink;
    c.fillText(focus, 0, 0, 0.77);
  }
  c.restore();
}
