import { customAssets } from "./assets";
import {
  illustrate,
  illustrations,
  type Illustration,
} from "../playground/shots";
import { stage } from "./stage";
import { cinematic, editorial, ease } from "./scenes";
export { ease };
import river from "./river.json";
import atlas from "./atlas.json";
import type { Shot } from "./cut";
export const effects = {
  ...customAssets,
  none: "Original",
  push: "Slow push",
  kinetic: "Kinetic title",
  focus: "Focus pull",
  cinematic: "Cinematic drift",
  editorial: "Editorial cutouts",
  atlas: "Siliguri map",
  lens: "3D lens assembly",
  ...illustrations,
  assembly: "Exploded assembly",
};
export type Effect = keyof typeof effects;
let water: Path2D | undefined;
let shapes: [string, Path2D][] | undefined;
function map(c: CanvasRenderingContext2D, w: number, h: number, t: number) {
  shapes ??= Object.entries(atlas).map(([name, parts]) => [
    name,
    new Path2D(parts.join("")),
  ]);
  const u = Math.min(w, h),
    fly = ease((t - 0.025) / 0.2) - ease((t - 0.78) / 0.22),
    pan = ease((t - 0.38) / 0.23);
  const scale = u / (15 - 10.7 * fly),
    x = 90.8 + (88.43 - 90.8) * fly + 2.1 * pan * fly,
    y = 25.7 + 0.85 * fly;
  c.fillStyle = "#102639";
  c.fillRect(0, 0, w, h);
  c.save();
  c.translate(w * 0.5, h * 0.49);
  c.scale(scale * 0.9, scale);
  c.translate(-x, y);
  c.lineJoin = "round";
  for (const [name, path] of shapes) {
    c.fillStyle =
      name === "India"
        ? "#17827c"
        : name === "Bangladesh"
          ? "#27475a"
          : "#1c3749";
    c.strokeStyle = "#87a9ac";
    c.lineWidth = (u * 0.00145) / scale;
    c.fill(path);
    c.stroke(path);
  }
  water ??= new Path2D(river);
  c.lineWidth = (u * 0.005) / scale;
  c.strokeStyle = "#74cdfb";
  c.stroke(water);
  c.lineWidth = (u * 0.0007) / scale;
  c.strokeStyle = "#ddfff52e";
  for (let i = 5; i < 110; i++) {
    c.beginPath();
    c.moveTo(i, -45);
    c.lineTo(i, 0);
    c.moveTo(60, -i);
    c.lineTo(110, -i);
    c.stroke();
  }
  c.restore();
  const px = (lon: number) => w / 2 + (lon - x) * scale * 0.9,
    py = (lat: number) => h * 0.49 + (y - lat) * scale;
  const glow = c.createRadialGradient(
    w / 2,
    h * 0.5,
    u * 0.2,
    w / 2,
    h * 0.5,
    Math.max(w, h) * 0.57,
  );
  glow.addColorStop(0, "#00111d00");
  glow.addColorStop(1, "#03111ff5");
  c.fillStyle = glow;
  c.fillRect(0, 0, w, h);
  c.textAlign = "center";
  c.fillStyle = "#d2e6ea";
  c.font = "600 " + u * 0.024 + "px Arial";
  c.letterSpacing = u * 0.003 + "px";
  for (const [name, lon, lat] of [
    ["NEPAL", 86.95, 27.18],
    ["BHUTAN", 90.55, 27.46],
    ["BANGLADESH", 90.13, 24.29],
    ["INDIA", 85.1, 24.75],
  ] as const) {
    if (
      !(name === "BANGLADESH" && h > w && py(lat) > h * 0.69) &&
      px(lon) > u * 0.12 &&
      px(lon) < w - u * 0.12 &&
      py(lat) > h * 0.17 &&
      py(lat) < h * 0.85
    )
      c.fillText(name, px(lon), py(lat));
  }
  c.letterSpacing = "0px";
  if (t > 0.53 && t < 0.93) {
    c.save();
    c.globalAlpha = ease((t - 0.53) / 0.08) * ease((0.93 - t) / 0.08);
    c.fillStyle = "#b4eaff";
    c.font = "italic " + u * 0.032 + "px Georgia";
    c.fillText("Brahmaputra", Math.min(w - u * 0.17, px(92.3)), py(25.85));
    c.restore();
  }
  const sx = px(88.43),
    sy = py(26.73);
  c.strokeStyle = "#ffdb78";
  c.lineWidth = 0.003 * u;
  c.beginPath();
  c.arc(sx, sy, u * (0.022 + 0.014 * Math.sin(t * 20) ** 2), 0, Math.PI * 2);
  c.stroke();
  c.fillStyle = "#ffd65b";
  c.beginPath();
  c.arc(sx, sy, u * 0.009, 0, Math.PI * 2);
  c.fill();
  const anchor = Math.max(0.22 * u, Math.min(w - 0.22 * u, sx + 0.14 * u));
  c.beginPath();
  c.moveTo(sx, sy);
  c.lineTo(anchor, sy - u * 0.115);
  c.stroke();
  c.font = "bold " + u * 0.036 + "px Arial";
  c.fillText("Siliguri", anchor, sy - u * 0.128);
  c.textAlign = "left";
  c.font = "bold " + u * 0.023 + "px Arial";
  c.fillStyle = "#f5d890";
  c.fillText("REGIONAL VIEW    /    SOUTH ASIA", w * 0.07, h * 0.1);
  c.fillStyle = "#fff";
  c.font = "bold " + u * 0.056 + "px Georgia";
  c.fillText(
    t < 0.37
      ? "The Siliguri Corridor"
      : t < 0.66
        ? "Road, rail and river"
        : "More ways through",
    w * 0.07,
    h * 0.1 + u * 0.075,
    w * 0.86,
  );
  c.font = u * 0.018 + "px Arial";
  c.fillStyle = "#c2d8de";
  c.fillText("Natural Earth   /   Generalized boundaries", w * 0.07, h * 0.93);
  if (h > w) transport(c, w, h, t);
}
type BackdropContext = Pick<
  CanvasRenderingContext2D,
  "createLinearGradient" | "fillStyle" | "fillRect"
>;
function paintBackdrop(c: BackdropContext, w: number, h: number) {
  const bg = c.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0, "#0b141c");
  bg.addColorStop(1, "#05080d");
  c.fillStyle = bg;
  c.fillRect(0, 0, w, h);
}
let slate: HTMLCanvasElement | undefined;
function backdropSource(): CanvasImageSource {
  if (typeof document !== "undefined") {
    if (
      typeof HTMLCanvasElement !== "undefined" &&
      slate instanceof HTMLCanvasElement
    )
      return slate;
    const canvas = document.createElement("canvas");
    canvas.width = 16;
    canvas.height = 16;
    const ctx = canvas.getContext("2d");
    if (ctx) paintBackdrop(ctx, 16, 16);
    if (
      typeof HTMLCanvasElement !== "undefined" &&
      canvas instanceof HTMLCanvasElement
    )
      slate = canvas;
    return canvas;
  }
  if (typeof OffscreenCanvas !== "undefined") {
    const canvas = new OffscreenCanvas(16, 16);
    const ctx = canvas.getContext("2d");
    if (ctx) paintBackdrop(ctx, 16, 16);
    return canvas;
  }
  return {} as CanvasImageSource;
}
function hasSourcePicture(c: CanvasRenderingContext2D, src: CanvasImageSource) {
  if (src === c.canvas) return false;
  if (
    typeof HTMLVideoElement !== "undefined" &&
    src instanceof HTMLVideoElement
  )
    return src.videoWidth > 0 && src.videoHeight > 0;
  if (
    typeof HTMLImageElement !== "undefined" &&
    src instanceof HTMLImageElement
  )
    return src.complete && src.naturalWidth > 0;
  if (
    typeof HTMLCanvasElement !== "undefined" &&
    src instanceof HTMLCanvasElement
  )
    return src.width > 0 && src.height > 0;
  if (typeof OffscreenCanvas !== "undefined" && src instanceof OffscreenCanvas)
    return src.width > 0 && src.height > 0;
  if (
    src &&
    typeof src === "object" &&
    "videoWidth" in src &&
    typeof (src as { videoWidth?: unknown }).videoWidth === "number"
  )
    return (src as { videoWidth: number }).videoWidth > 0;
  return true;
}
export function footage(
  c: CanvasRenderingContext2D,
  src: CanvasImageSource,
  s: Shot,
  time: number,
) {
  const w = c.canvas.width,
    h = c.canvas.height,
    u = Math.min(w, h),
    seconds = Math.max(0, time - s.start),
    t = Math.min(1, seconds / (s.end - s.start));
  c.save();
  if (stage(c, s, t)) {
    c.restore();
    return false;
  }
  if (s.effect && Object.hasOwn(customAssets, s.effect)) {
    editorial(c, s.title, t);
    c.restore();
    return true;
  }
  if (s.effect === "assembly") {
    illustrate(c, "mechanism", w, h, t, s.title);
    c.restore();
    return false;
  }
  const hasPicture = hasSourcePicture(c, src);
  if (s.effect === "cinematic" || s.effect === "editorial") {
    c.textAlign = "left";
    c.textBaseline = "middle";
    if (s.effect === "cinematic") {
      if (!hasPicture) paintBackdrop(c, w, h);
      cinematic(c, hasPicture ? src : backdropSource(), s.zoom, s.title, t);
    } else editorial(c, s.title, t);
    c.restore();
    return true;
  }
  if (s.effect && Object.hasOwn(illustrations, s.effect)) {
    illustrate(
      c,
      s.effect as Illustration,
      w,
      h,
      t,
      s.effect === "spotlight"
        ? (s.title.split(/\s+/).sort((a, b) => b.length - a.length)[0] ?? "")
        : s.title,
    );
    c.restore();
    return s.effect === "spotlight" && !/\s/.test(s.title.trim());
  }
  if (s.effect === "atlas") map(c, w, h, t);
  else if (s.effect === "lens") lens(c, w, h, t);
  else if (!hasPicture) {
    paintBackdrop(c, w, h);
  } else {
    const z =
      s.zoom *
      (s.effect === "push"
        ? 1 + 0.18 * ease(t)
        : s.effect === "focus"
          ? 1 + 0.1 * (1 - ease(seconds / 0.72))
          : 1);
    c.translate(w / 2, h / 2);
    c.scale(z, z);
    if (s.effect === "focus" && seconds < 0.72)
      c.filter = "blur(" + u * 0.013 * (1 - ease(seconds / 0.72)) + "px)";
    c.drawImage(src, -w / 2, -h / 2, w, h);
  }
  c.restore();
  if (s.effect !== "kinetic" || !s.title) return false;
  c.save();
  const words = s.title.split(/\s+/),
    lines: string[] = [];
  c.font = "900 " + u * 0.088 + "px Arial";
  for (const word of words) {
    const prev = lines.at(-1);
    if (prev && c.measureText(prev + " " + word).width < w * 0.8)
      lines[lines.length - 1] += " " + word;
    else lines.push(word);
  }
  const size = Math.min(u * 0.088, (h * 0.52) / lines.length);
  c.font = "900 " + size + "px Arial";
  const shade = c.createLinearGradient(0, h * 0.15, 0, h * 0.94);
  shade.addColorStop(0, "#05081200");
  shade.addColorStop(1, "#050812eb");
  c.fillStyle = shade;
  c.fillRect(0, 0, w, h);
  lines.forEach((line, i) => {
    const p = ease((seconds - i * 0.085) / 0.38 + 0.15);
    c.globalAlpha = p;
    c.fillStyle = i === lines.length - 1 ? "#dfff66" : "white";
    c.fillText(
      line,
      w * 0.08,
      h * 0.78 - size * 1.06 * (lines.length - i - 1) + size * (1 - p),
      w * 0.84,
    );
  });
  c.restore();
  return true;
}
// Perspective projection of an exploded lens barrel. Each ring is built from
// coaxial front, rear, inner and outer surfaces, ordered by camera depth.
function lens(c: CanvasRenderingContext2D, w: number, h: number, t: number) {
  const u = Math.min(w, h),
    spread = ease(t * 3) - ease((t - 0.72) / 0.28),
    yaw = 0.68 + 0.47 * ease(t),
    pitch = 0.36 + 0.12 * Math.sin(t * 6.28);
  const bg = c.createRadialGradient(
    w * 0.4,
    h * 0.4,
    0,
    w * 0.5,
    h * 0.5,
    Math.max(w, h) * 0.68,
  );
  bg.addColorStop(0, "#344451");
  bg.addColorStop(1, "#070b10");
  c.fillStyle = bg;
  c.fillRect(0, 0, w, h);
  const proj = (r: number, a: number, z: number) => {
    const x = Math.cos(a) * r,
      y = Math.sin(a) * r,
      d = z * Math.cos(yaw) - x * Math.sin(yaw),
      k =
        ((u * 0.207) / (4.7 - (d * Math.cos(pitch) + y * Math.sin(pitch)))) * 4;
    return [
      w / 2 + k * (x * Math.cos(yaw) + z * Math.sin(yaw)),
      h * 0.49 + k * (y * Math.cos(pitch) - d * Math.sin(pitch)),
    ] as const;
  };
  const path = (r: number, z: number) => {
    const p = new Path2D();
    for (let j = 0; j <= 96; j++) p.lineTo(...proj(r, (j * Math.PI) / 48, z));
    p.closePath();
    return p;
  };
  for (let i = -3; i <= 3; i++) {
    const z = i * (0.22 + 0.39 * spread),
      glass = Math.abs(i) === 2 || i === 0,
      r = glass ? 0.83 : 1;
    if (glass) {
      const [x, y] = proj(0, 0, z),
        g = c.createRadialGradient(
          x - u * 0.04,
          y - u * 0.08,
          0,
          x,
          y,
          u * 0.22,
        );
      g.addColorStop(0, "#aefaff");
      g.addColorStop(0.16, "#678daa99");
      g.addColorStop(0.74, "#1a3846a0");
      g.addColorStop(1, "#6cfbe5");
      c.fillStyle = g;
      c.fill(path(r, z));
      c.strokeStyle = "#9ee9ff";
      c.lineWidth = u * 0.002;
      c.stroke(path(r, z));
      continue;
    }
    for (let j = 0; j < 96; j++) {
      const a = (j * Math.PI) / 48,
        b = ((j + 1) * Math.PI) / 48;
      if (Math.cos(a) * Math.sin(yaw) > Math.sin(a) * Math.tan(pitch)) continue;
      const light = Math.round(
        24 + 82 * Math.pow(Math.max(0, -Math.sin(a)), 6) + (j % 2) * 12,
      );
      c.fillStyle =
        "rgb(" + light + "," + (light + 6) + "," + (light + 12) + ")";
      c.beginPath();
      c.moveTo(...proj(r, a, z - 0.15));
      c.lineTo(...proj(r, b + 0.005, z - 0.15));
      c.lineTo(...proj(r, b + 0.005, z));
      c.lineTo(...proj(r, a, z));
      c.closePath();
      c.fill();
    }
    const ring = path(r, z);
    ring.addPath(path(0.76, z));
    c.fillStyle = "#161f27";
    c.fill(ring, "evenodd");
    c.lineWidth = u * 0.002;
    c.strokeStyle = i === 3 ? "#efae60" : "#87939f";
    c.stroke(ring);
  }
  c.fillStyle = "#efae60";
  c.font = "bold " + u * 0.023 + "px Arial";
  c.fillText("OPTICS   /   EXPLODED VIEW", w * 0.07, h * 0.11);
}

function transport(
  c: CanvasRenderingContext2D,
  w: number,
  h: number,
  t: number,
) {
  const u = Math.min(w, h);
  if (t < 0.21 || t > 0.97) return;
  const enter = ease((t - 0.21) / 0.04) * (1 - ease((t - 0.93) / 0.04));
  c.save();
  c.globalAlpha = enter;
  c.translate(w * 0.5, h * 0.765 + u * 0.055 * (1 - enter));
  c.scale(u / 1000, u / 1000);
  c.fillStyle = "#081925ef";
  c.beginPath();
  c.roundRect(-430, -83, 860, 200, 18);
  c.fill();
  c.lineWidth = 5;
  c.lineJoin = "round";
  c.lineCap = "round";
  c.textAlign = "center";
  const labels = ["Road", "Rail", "Waterway"];
  for (let i = 0; i < 3; i++) {
    const active =
      t < 0.44 ? i === 0 : t < 0.51 ? i === 1 : t < 0.65 ? i === 2 : true;
    const x = (i - 1) * 275;
    c.save();
    c.translate(x, 0);
    c.strokeStyle = active ? "#ffda72" : "#7594a3";
    c.fillStyle = c.strokeStyle;
    c.font = "600 32px Arial";
    c.fillText(labels[i], 0, 80);
    c.beginPath();
    const seg = (x: number, y: number, a: number, b: number) => {
      c.moveTo(x, y);
      c.lineTo(a, b);
    };
    if (i === 0) {
      c.rect(-63, -38, 78, 46);
      c.moveTo(16, -26);
      c.lineTo(46, -26);
      c.lineTo(63, -6);
      c.lineTo(63, 8);
      c.lineTo(16, 8);
      for (const z of [-38, 40]) {
        c.moveTo(z + 9, 18);
        c.arc(z, 18, 9, 0, Math.PI * 2);
      }
    } else if (i === 1) {
      c.moveTo(-65, 9);
      c.lineTo(-65, -32);
      c.lineTo(21, -32);
      c.quadraticCurveTo(42, -32, 65, 9);
      c.closePath();
      for (let j = -50; j < 30; j += 20) seg(j, -15, j + 6, -15);
      seg(-73, 22, 73, 22);
    } else {
      c.moveTo(-72, -7);
      c.lineTo(72, -7);
      c.lineTo(48, 18);
      c.lineTo(-50, 18);
      c.closePath();
      c.rect(-45, -37, 34, 30);
      c.rect(2, -27, 38, 20);
    }
    c.stroke();
    c.setLineDash([22, 14]);
    c.lineDashOffset = -t * 1300;
    c.beginPath();
    if (i === 2) {
      for (let j = -94; j <= 94; j++)
        c.lineTo(j, 34 + Math.sin(j * 0.12 + t * 120) * 4);
    } else seg(-94, 34, 94, 34);
    c.stroke();
    c.restore();
  }
  c.restore();
}
