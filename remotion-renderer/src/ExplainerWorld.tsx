import React, { useLayoutEffect, useRef } from "react";
import type { FacelessRun } from "./FacelessComposition";

type Point = [number, number, number];
type Ctx = CanvasRenderingContext2D;
type Props = { run: FacelessRun; p: number; text: string; index: number };
const tau = Math.PI * 2;
const worlds = ["orbit", "helix", "processor"] as const;
export function worldFor(text: string, index: number) {
  if (
    /\b(dna|rna|genes?|genetic\w*|cells?|biology|molecules?|protein\w*|genome|adn)\b|जीन|कोशिका/i.test(
      text,
    )
  )
    return "helix";
  if (
    /\b(chips?|processors?|cpu|gpu|models?|ai|silicon|software|comput\w*|data|circuit\w*|technology|servers?)\b|कंप्यूटर/i.test(
      text,
    )
  )
    return "processor";
  if (
    /\b(space|stars?|planets?|earth|orbit\w*|satellite\w*|gravity|solar|saturn|cosmos|universe|galaxy|moon)\b|ग्रह|पृथ्वी/i.test(
      text,
    )
  )
    return "orbit";
  return worlds[index % worlds.length];
}
function circle(
  c: Ctx,
  x: number,
  y: number,
  r: number,
  fill: string | CanvasGradient,
) {
  c.beginPath();
  c.arc(x, y, r, 0, tau);
  c.fillStyle = fill;
  c.fill();
}
// Camera at +Z. Sort small primitives in view space for deterministic CPU renders.
export function paintWorld(
  c: Ctx,
  world: (typeof worlds)[number],
  p: number,
  index: number,
) {
  const helix = world === "helix",
    chip = world === "processor";
  const accent = helix ? "#5af8cb" : chip ? "#7daaff" : "#ffc17d";
  const bg = helix ? "#105354" : chip ? "#213f90" : "#60383e";
  const sky = c.createRadialGradient(475, 532, 20, 535, 604, 820);
  sky.addColorStop(0, bg);
  sky.addColorStop(0.85, "#060914");
  sky.addColorStop(1, "#060914");
  c.fillStyle = sky;
  c.fillRect(0, 0, 1080, 1920);
  const commands: { z: number; paint: () => void }[] = [];
  const yaw = (chip ? -0.88 : -0.32) + p * 0.6 + (index % 3) * 0.19;
  const pitch = chip ? -0.52 - 0.13 * p : helix ? 0.17 : 0.24 + 0.08 * p;
  const roll = chip ? 0 : helix ? -0.42 : -0.34;
  const distance = 1880 - p * 190;
  function project([x, y, z]: Point) {
    const u = x * Math.cos(yaw) + z * Math.sin(yaw),
      v = z * Math.cos(yaw) - x * Math.sin(yaw);
    const a = y * Math.cos(pitch) - v * Math.sin(pitch),
      b = v * Math.cos(pitch) + y * Math.sin(pitch);
    const k = 1780 / (distance - b);
    return {
      x: 540 + k * (u * Math.cos(roll) - a * Math.sin(roll)),
      y: 590 + k * (u * Math.sin(roll) + a * Math.cos(roll)),
      z: b,
      k,
    };
  }
  function line(
    start: Point,
    end: Point,
    color: string,
    width: number,
    light = false,
  ) {
    const a = project(start),
      b = project(end);
    commands.push({
      z: (a.z + b.z) / 2,
      paint: () => {
        c.beginPath();
        c.moveTo(a.x, a.y);
        c.lineTo(b.x, b.y);
        c.lineWidth = (width * (a.k + b.k)) / 2;
        c.strokeStyle = color;
        c.stroke();
        if (light) {
          c.strokeStyle = "#ffffff85";
          c.lineWidth *= 0.26;
          c.stroke();
        }
      },
    });
  }
  function sphere(point: Point, r: number, color: string) {
    const a = project(point);
    commands.push({
      z: a.z,
      paint: () => {
        const radius = r * a.k;
        const grad = c.createRadialGradient(
          a.x - radius * 0.44,
          a.y - radius * 0.54,
          0,
          a.x,
          a.y,
          radius,
        );
        grad.addColorStop(0, "#fff9e8");
        grad.addColorStop(0.26, color);
        grad.addColorStop(0.81, "#0a0d22");
        grad.addColorStop(0.96, "#100f23");
        grad.addColorStop(1, color);
        circle(c, a.x, a.y, radius, grad);
      },
    });
  }
  // Transport distant dust through the same camera as the hero.
  for (let i = 0; i < 475; i++) {
    const a = project([
      1430 * Math.sin(i * 13.82),
      1170 * Math.cos(i * 78.22),
      -300 - (i % 100) * 7,
    ]);
    circle(
      c,
      a.x,
      a.y,
      0.42 + (i % 4) * 0.42,
      i % 7 === 0 ? accent : "#eefaff60",
    );
  }
  c.lineCap = "round";
  if (helix) {
    for (let i = -10; i <= 10; i++) {
      function node(t: number, s: number): Point {
        const angle = t * 0.44 + p * 1.85 + s * Math.PI;
        return [175 * Math.cos(angle), t * 42, 175 * Math.sin(angle)];
      }
      const left = node(i, 0),
        right = node(i, 1);
      line(left, [0, i * 42, 0], "#319d99", 11, true);
      line([0, i * 42, 0], right, "#ce7153", 11, true);
      for (let s = 0; s < 2; s++) {
        const color = s ? "#ff9960" : accent;
        if (i < 10) line(node(i, s), node(i + 1, s), color, 16, true);
        sphere(node(i, s), 27, color);
      }
    }
  } else if (chip) {
    // Exploded ceramic package, metallic interposer and individual silicon tiles.
    function slab(
      cx: number,
      y: number,
      cz: number,
      size: number,
      h: number,
      color: string,
    ) {
      const pts: Point[] = [
        [-size, 0, -size],
        [size, 0, -size],
        [size, 0, size],
        [-size, 0, size],
      ];
      const vertices = pts.flatMap(([x, , z]) => [
        project([x + cx, y, z + cz]),
        project([x + cx, y + h, z + cz]),
      ]);
      for (const face of [
        [0, 2, 4, 6],
        [0, 1, 3, 2],
        [2, 3, 5, 4],
        [4, 5, 7, 6],
        [6, 7, 1, 0],
      ]) {
        const f = face.map((i) => vertices[i]);
        if (
          face[1] !== 2 &&
          (f[1].x - f[0].x) * (f[2].y - f[0].y) -
            (f[1].y - f[0].y) * (f[2].x - f[0].x) <
            0
        )
          continue;
        commands.push({
          z: -y + (face[1] === 2 ? 1 : 0),
          paint: () => {
            c.beginPath();
            f.forEach((a) => c.lineTo(a.x, a.y));
            c.closePath();
            const g = c.createLinearGradient(f[0].x, f[0].y, f[2].x, f[2].y);
            g.addColorStop(0, face[1] === 2 ? color : "#0a1230");
            g.addColorStop(1, face[1] === 2 ? "#203468" : color);
            c.fillStyle = g;
            c.fill();
            c.strokeStyle = "#b5eaff";
            c.lineWidth = 1.8;
            c.stroke();
          },
        });
      }
    }
    for (let i = -8; i <= 8; i++)
      for (const sign of [-1, 1]) {
        line(
          [sign * 305, 265, i * 33],
          [sign * 825, 265, i * 33],
          "#4e87ad70",
          3,
        );
        line(
          [i * 33, 265, sign * 305],
          [i * 33, 265, sign * 825],
          "#4e87ad70",
          3,
        );
      }
    for (const command of commands) command.paint();
    commands.length = 0;
    const spread = 65 + 100 * Math.sin(p * Math.PI);
    slab(0, 224, 0, 290, 57, "#4285a2");
    slab(0, 147 - spread, 0, 254, 31, "#ffc878");
    slab(0, 96 - 2 * spread, 0, 220, 42, "#78d8fa");
    for (let i = -2; i <= 2; i++)
      for (let j = -2; j <= 2; j++)
        slab(
          i * 80,
          80 - 2 * spread,
          j * 80,
          36,
          16,
          (i + j) % 3 ? "#6f77ff" : "#90fff9",
        );
  } else {
    sphere([0, 0, 0], 235, "#e78150");
    for (let j = 0; j < 9; j++) {
      const r = 315 + j * 18;
      const orbit = (i: number): Point => [r * Math.cos(i), 0, r * Math.sin(i)];
      for (let i = 0; i < 120; i++)
        line(
          orbit((i * tau) / 120),
          orbit(((i + 1) * tau) / 120),
          j === 3 ? "#fff6da" : "#ffc37c77",
          j === 6 ? 10 : 2,
        );
      sphere(
        orbit(j * 2.49 + p * (1 - j * 0.035)),
        j === 4 ? 38 : 7 + (j % 4) * 3,
        j % 2 ? "#7dbeec" : accent,
      );
    }
  }
  commands.sort((a, b) => a.z - b.z).forEach((cmd) => cmd.paint());
  const fade = c.createLinearGradient(0, 890, 0, 1240);
  fade.addColorStop(0, "#06091400");
  fade.addColorStop(1, "#060914");
  c.fillStyle = fade;
  c.fillRect(0, 890, 1080, 1030);
}
export function ExplainerWorld({ run, p, text, index }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const world = worldFor(text + " " + run.hero_label, index);
  useLayoutEffect(() => {
    const canvas = ref.current?.getContext("2d");
    if (canvas) paintWorld(canvas, world, p, index);
  }, [p, world, index]);
  const label = run.hero_label.trim() || text.split(" ").slice(0, 3).join(" ");
  return (
    <div style={{ position: "absolute", inset: 0, background: "#060914" }}>
      <canvas
        width={1080}
        height={1920}
        ref={ref}
        style={{ display: "block" }}
      />
      <div
        data-riv-title=""
        dir="auto"
        style={{
          position: "absolute",
          top: 1010,
          left: 92,
          right: 92,
          height: 252,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontWeight: 800,
          fontSize: Math.min(122, 1450 / Math.max(1, Array.from(label).length)),
          color: "#f3f5ff",
          letterSpacing: "-.035em",
          lineHeight: 1.04,
          textAlign: "center",
          overflowWrap: "anywhere",
          transform: "translateY(" + 20 * Math.pow(1 - p, 7) + "px)",
        }}
      >
        {label}
      </div>
    </div>
  );
}
