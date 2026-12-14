// Run with Node, @napi-rs/canvas, Helvetica Neue and ffmpeg on PATH.
const { createCanvas, loadImage } = require("@napi-rs/canvas");
const { spawn, execFileSync } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const out = path.resolve(
  __dirname,
  "../../frontend-next/public/videos/relativ-studio-captions",
);
const canvas = createCanvas(1600, 1240),
  c = canvas.getContext("2d");
c.scale(1.6, 1.6);
const yellow = "#ffdd55",
  white = "#ffffff",
  ink = "#081846";
const clamp = (x) => Math.max(0, Math.min(1, x));
function ease(x) {
  x = clamp(x);
  return x * x * (3 - 2 * x);
}
function box(x, y, w, h, r, color) {
  c.beginPath();
  c.roundRect(x, y, w, h, r);
  if (color) {
    c.fillStyle = color;
    c.fill();
  }
}
function dot(x, y, r, color) {
  c.beginPath();
  c.arc(x, y, r, 0, Math.PI * 2);
  c.fillStyle = color;
  c.fill();
}
function line(x, y, X, Y, w, color) {
  c.beginPath();
  c.moveTo(x, y);
  c.lineTo(X, Y);
  c.strokeStyle = color;
  c.lineWidth = w;
  c.lineCap = "round";
  c.stroke();
}
function gradient(y, h, ...colors) {
  const g = c.createLinearGradient(0, y, 0, y + h);
  colors.forEach((v, i) => g.addColorStop(i / (colors.length - 1), v));
  return g;
}
function font(s) {
  c.font = "bold " + s + 'px "Helvetica Neue", Arial, sans-serif';
  c.textAlign = "center";
  c.textBaseline = "middle";
}
function text(str, x, y, s, color = white) {
  font(s);
  c.fillStyle = color;
  c.fillText(str, x, y);
}
function words(t, lines, x, y, size, step = 0.23, colors = [white, yellow]) {
  font(size);
  let n = 0;
  lines.forEach((str, j) => {
    let left = x - c.measureText(str).width / 2;
    for (const word of str.split(" ")) {
      const k = ease((t - step * n++) / 0.24),
        w = c.measureText(word).width;
      c.save();
      c.globalAlpha *= k;
      text(
        word,
        left + w / 2,
        y + j * size * 1.02 + 19 * (1 - k),
        size,
        colors[j ? 1 : 0],
      );
      c.restore();
      left += w + c.measureText(" ").width;
    }
  });
}
// Input starts at 00:00 of https://youtu.be/0sCV8j0C_uY (first 11s required).
// node render.cjs /path/to/source.mp4
const source = process.argv[2];
const ffmpeg = process.env.FFMPEG || "ffmpeg";
const frames = new Map();
async function prepareShots(dir) {
  if (!source) throw Error("Pass the original video path to render.cjs");
  execFileSync(ffmpeg, [
    "-loglevel",
    "error",
    "-i",
    source,
    "-an",
    "-t",
    "6.2",
    "-vf",
    "fps=30,trim=start_frame=120,setpts=PTS-STARTPTS,scale=1600:900",
    "-q:v",
    "2",
    "-start_number",
    "120",
    path.join(dir, "%d.jpg"),
  ]);
  for (const [first, last] of [
    [128, 155],
    [202, 251],
    [282, 300],
  ]) {
    for (let i = first; i <= last; i++)
      frames.set(i, await loadImage(path.join(dir, i + ".jpg")));
  }
}
// Show the oven, the finished pizza, then replay the selected slice with captions.
function shot(t, h) {
  const i =
    t < 1.22
      ? 282 + Math.floor((18 * t) / 1.22)
      : t < 2.73
        ? 128 + Math.floor((27 * (t - 1.22)) / 1.51)
        : t < 5.7
          ? 202 + Math.floor((49 * (t - 2.73)) / 2.97)
          : Math.min(251, 202 + Math.floor((t - 5.7) * 18));
  const zoom = 1 + 0.055 * ease((t - 8.43) / 2);
  const height = h * zoom,
    width = (height * 16) / 9;
  c.drawImage(frames.get(i), -width / 2, -height / 2, width, height);
}
function captions(t) {
  const time = 6.74 + (t - 5.7) * 0.6;
  const lines = [
    [
      ["The", 6.74],
      ["top-rated", 6.84],
    ],
    [
      ["pizza", 7.32],
      ["in", 7.68],
    ],
    [
      ["New", 7.88],
      ["York", 7.96],
      ["City", 8.14],
    ],
  ];
  c.globalAlpha *= ease((t - 5.7) / 0.14);
  box(-145, 105, 290, 150, 19, "#080e29df");
  font(38);
  lines.forEach((line, j) => {
    let x = -c.measureText(line.map(([word]) => word).join(" ")).width / 2;
    line.forEach(([word, start], i) => {
      const end = line[i + 1]?.[1] ?? lines[j + 1]?.[0][1] ?? Infinity;
      const width = c.measureText(word).width;
      text(
        word,
        x + width / 2,
        135 + j * 44,
        38,
        time >= start && time < end ? yellow : white,
      );
      x += width + c.measureText(" ").width;
    });
  });
}
function preview(t, crop) {
  const x = 500 - 236 * crop,
    y = 408 - 21 * crop,
    h = 382 + 186 * crop,
    w = 680 - 360 * crop;
  c.save();
  c.translate(x, y);
  c.shadowColor = "#06144a88";
  c.shadowBlur = 56;
  c.shadowOffsetY = 24;
  box(-w / 2 - 6, -h / 2 - 6, w + 12, h + 12, 34, white);
  c.shadowColor = "transparent";
  box(-w / 2, -h / 2, w, h, 29);
  c.clip();
  shot(t, h);
  if (t < 3.7) {
    const f = ease((t - 2.55) / 0.52) * (1 - ease((t - 3.37) / 0.3));
    const r = (h * 9) / 32;
    c.globalAlpha = f;
    box(-w / 2, -h / 2, w / 2 - r, h, 0, "#04132d99");
    box(r, -h / 2, w / 2 - r, h, 0, "#04132d99");
    for (const a of [-1, 1]) line(a * r, -h / 2, a * r, h / 2, 4, white);
    c.globalAlpha = 1;
  }
  if (t > 5.7) captions(t);
  c.restore();
}
function timeline(t) {
  const k = ease((t - 0.5) / 1.38),
    a = 112 + 211 * k,
    b = 888 - 193 * k;
  box(92, 628, 816, 92, 24, "#07184b99");
  box(a, 631, b - a, 86, 12, "#ffdc552e");
  for (let i = 0; i < 94; i++) {
    const x = 128 + i * 8,
      y = 5 + Math.abs(Math.sin(i * 71) * Math.cos(i * 0.22)) * 25;
    line(x, 674 - y, x, 674 + y, 4, x > a && x < b ? yellow : "#9aacf3");
  }
  box(a, 631, b - a, 86, 11);
  c.strokeStyle = yellow;
  c.lineWidth = 4;
  c.stroke();
  for (const x of [a, b]) {
    box(x - 10, 629, 20, 90, 9, yellow);
    line(x, 665, x, 683, 4, ink);
  }
  const p = 344 + 330 * ease((t - 1.45) / 1.4);
  line(p, 619, p, 725, 3, white);
  dot(p, 620, 6, white);
}
function camera(t) {
  c.save();
  c.translate(262, 477);
  c.scale(0.86, 0.86);
  c.rotate(-0.06 * (1 - ease(t / 0.8)));
  c.shadowColor = "#06144a88";
  c.shadowBlur = 60;
  c.shadowOffsetY = 30;
  box(-200, -110, 400, 260, 48, white);
  c.shadowColor = "transparent";
  box(-78, -144, 156, 63, 22, white);
  box(-151, -126, 51, 21, 8, yellow);
  box(-190, -62, 380, 167, 23, ink);
  dot(144, -84, 10, "#ff5f55");
  dot(0, 18, 119, "#bdcdfa");
  dot(0, 18, 109, white);
  dot(0, 18, 97, ink);
  c.save();
  c.translate(0, 18);
  dot(0, 0, 84, ink);
  c.clip();
  c.scale(0.47, 0.47);
  shot(8.14, 440);
  c.restore();
  const flash = Math.exp(-Math.pow((t - 1.68) / 0.1, 2));
  c.globalAlpha *= flash;
  dot(0, 18, 85, white);
  c.restore();
}
function draw(t) {
  c.fillStyle = gradient(0, 775, "#203acb", "#3557ed", "#688ffa");
  c.fillRect(0, 0, 1000, 775);
  for (let x = 10; x < 1000; x += 25)
    for (let y = 10; y < 775; y += 25) dot(x, y, 1.35, "#ffffff23");
  const crop = ease((t - 2.97) / 0.8);
  c.save();
  c.globalAlpha = 1 - ease((t - 10.1) / 0.38);
  c.translate(0, -48 * ease((t - 10.1) / 0.38));
  preview(t, crop);
  if (t < 3.3) {
    c.save();
    c.globalAlpha = 1 - ease((t - 2.77) / 0.44);
    words(t + 0.28, ["RelatiV finds", "the highlight."], 500, 72, 77);
    timeline(t);
    c.restore();
  }
  const scenes = [
    [3.63, 5.65, ["Crops it for", "a phone", "screen."]],
    [5.65, 8.02, ["And syncs", "the captions", "word by word."]],
    [8.12, 10.5, ["You review", "the finished", "clip."]],
  ];
  for (const [start, stop, lines] of scenes) {
    if (t < start || t >= stop) continue;
    c.save();
    c.globalAlpha *= 1 - ease((t - stop + 0.27) / 0.27);
    words(t - start, lines, 688, 317, lines.length === 3 ? 59 : 69, 0.18);
    if (start > 8) {
      const k = ease((t - 8.92) / 0.39);
      c.globalAlpha *= k;
      dot(688, 549, 47 * k, yellow);
      line(667, 549, 682, 564, 9, ink);
      line(682, 564, 711, 533, 9, ink);
    }
    c.restore();
  }
  c.restore();
  if (t >= 10.2) {
    const u = t - 10.2;
    const blue = "#2947f5";
    c.save();
    c.globalAlpha = ease(u / 0.35);
    c.fillStyle = "#f6f4ef";
    c.fillRect(0, 0, 1000, 775);
    words(
      u,
      ["Less manual editing.", "More time behind the camera."],
      500,
      102,
      61,
      0.155,
      [ink, blue],
    );
    c.translate(0, 70 * (1 - ease(u / 0.6)));
    camera(u);
    c.translate(688, 466);
    c.rotate(0.045 * (1 - ease(u / 1)));
    c.shadowColor = "#0b17402b";
    c.shadowBlur = 44;
    c.shadowOffsetY = 16;
    box(-223, -188, 446, 376, 32, white);
    c.shadowColor = "transparent";
    text("Next shoot", 0, -121, 52, ink);
    line(-183, -69, 183, -69, 2, "#dce1ee");
    const shots = ["Stretch the dough", "Add the toppings", "Slice the pizza"];
    shots.forEach((shot, i) => {
      const k = ease((u - 0.85 - i * 0.48) / 0.38);
      const y = -15 + i * 72;
      c.save();
      c.globalAlpha *= k;
      c.translate(0, 15 * (1 - k));
      dot(-172, y, 19, blue);
      text(String(i + 1), -172, y, 23);
      font(35);
      text(shot, -131 + c.measureText(shot).width / 2, y, 35, ink);
      c.restore();
    });
    c.restore();
  }
  c.fillStyle = "#3050df";
  c.globalAlpha = Math.max(1 - ease(t / 0.24), ease((t - 14.43) / 0.27));
  c.fillRect(0, 0, 1000, 775);
  c.globalAlpha = 1;
}
async function render() {
  const dir = fs.mkdtempSync(
    path.join(require("node:os").tmpdir(), "relativ-frames-"),
  );
  try {
    await prepareShots(dir);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  const ff = spawn(
    ffmpeg,
    [
      "-loglevel",
      "error",
      "-y",
      "-f",
      "rawvideo",
      "-pix_fmt",
      "rgba",
      "-s",
      "1600x1240",
      "-r",
      "30",
      "-i",
      "-",
      "-c:v",
      "libx264",
      "-crf",
      "17",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      out + ".mp4",
    ],
    { stdio: ["pipe", "inherit", "inherit"] },
  );
  for (let i = 0; i < 441; i++) {
    draw(i / 30);
    if (i === 65)
      fs.writeFileSync(out + "-poster.jpg", canvas.toBuffer("image/jpeg", 94));
    if (!ff.stdin.write(canvas.data())) await once(ff.stdin, "drain");
  }
  ff.stdin.end();
  const [code] = await once(ff, "exit");
  if (code) throw Error("Encoding failed");
}
render();
