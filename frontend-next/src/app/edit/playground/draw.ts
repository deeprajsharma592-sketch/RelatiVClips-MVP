import { illustrate, type Take } from "./shots";
import { bands, type Band, type Choice, type Style } from "./plan";

export function draw(
  canvas: HTMLCanvasElement,
  video: HTMLVideoElement | null,
  style: Style,
  beat: Choice,
  text: string,
  t: number,
  index: number,
  band: Band,
  calm: boolean,
  take?: Take,
  absoluteTime = 0,
) {
  const c = canvas.getContext("2d");
  if (!c) return;
  const w = canvas.width,
    h = canvas.height,
    u = Math.min(w, h),
    cx = w / 2,
    cy = h * 0.39;
  const move = calm || beat.motion === "hold" ? 0 : 1;
  const p = 1 - Math.exp(-t * 6);
  const zoom =
    1 +
    move *
      (beat.motion === "push" ? 0.065 * Math.min(t / 3, 1) : 0.09 * (1 - p));
  const blue = style === "th3" || style === "map_explainer",
    paper = style === "editorial_collage";
  const grad = c.createLinearGradient(0, 0, w, h);
  grad.addColorStop(
    0,
    paper
      ? "#ede0c8"
      : blue
        ? "#358fe0"
        : style === "th2"
          ? "#50453b"
          : "#213861",
  );
  grad.addColorStop(1, paper ? "#b6a996" : blue ? "#0d439b" : "#090d19");
  c.fillStyle = grad;
  c.fillRect(0, 0, w, h);
  c.save();
  c.translate(cx, cy);
  c.scale(zoom, zoom);
  c.translate(-cx, -cy);
  function line(points: number[][], color: string, width = 2) {
    c!.beginPath();
    for (const [x, y] of points) c!.lineTo(x, y);
    c!.strokeStyle = color;
    c!.lineWidth = width;
    c!.stroke();
  }
  function dot(x: number, y: number, r: number, color: string) {
    c!.beginPath();
    c!.arc(x, y, r, 0, 2 * Math.PI);
    c!.fillStyle = color;
    c!.fill();
  }
  const presenter = style.startsWith("th");
  const plate = beat.motion === "reveal" && style !== "th1";
  if (presenter && video?.videoWidth && video.readyState >= 2 && !plate) {
    const scale = Math.max(w / video.videoWidth, h / video.videoHeight);
    const vw = video.videoWidth * scale,
      vh = video.videoHeight * scale;
    c.drawImage(video, (w - vw) / 2, (h - vh) / 2, vw, vh);
  } else if (blue || style === "th1") {
    for (let i = 0; i < w; i += u / 12)
      line(
        [
          [i, 0],
          [i, h],
        ],
        "#ffffff1a",
      );
    for (let i = 0; i < h; i += u / 12)
      line(
        [
          [0, i],
          [w, i],
        ],
        "#ffffff1a",
      );
  }
  c.translate(cx, cy);
  c.scale(u, u);
  const a = t * move * 0.6 + index * 0.4;
  if (take && take.kind !== "base" && !presenter) {
    c.save();
    c.setTransform(1, 0, 0, 1, 0, 0);
    const progress = calm
      ? 0.5
      : Math.max(
          0,
          Math.min(1, (absoluteTime - take.start) / (take.end - take.start)),
        );
    illustrate(
      c,
      take.kind,
      w,
      h,
      progress,
      take.focus,
      band === "Middle" ? 0.29 : 0.36,
      take.angle,
    );
    c.restore();
  } else if (style === "map_explainer") {
    for (let i = 0; i < 22; i++) {
      const pts = Array.from({ length: 81 }, (_, j) => {
        const b = (j * Math.PI) / 40,
          r =
            0.09 +
            i * 0.027 +
            0.04 * Math.sin(5 * b + a * 0.2) +
            0.022 * Math.sin(9 * b);
        return [r * Math.cos(b), r * Math.sin(b)];
      });
      line(pts, "#ffffff42", 0.002);
    }
    const x = move ? Math.min(1, 0.12 + t * 0.6) : 1;
    line(
      [
        [-0.34, 0.15],
        [-0.34 + 0.68 * x, 0.15 - 0.3 * x],
      ],
      "#ffda62",
      0.008,
    );
    dot(-0.34, 0.15, 0.018, "white");
    dot(-0.34 + 0.68 * x, 0.15 - 0.3 * x, 0.022, "#ffda62");
  } else if (style === "parallax_story") {
    dot(0.18, -0.16, 0.125, "#ffb872");
    for (let j = 0; j < 4; j++) {
      c.beginPath();
      c.moveTo(-2, 2);
      for (let i = -2; i < 2; i += 0.01)
        c.lineTo(
          i,
          j * 0.105 +
            0.09 * Math.sin(i * 7 + a * (j + 1) * 0.18 + j) +
            0.024 * Math.cos(i * 26 + j),
        );
      c.lineTo(2, 2);
      c.fillStyle = ["#9d94ad", "#696992", "#383b65", "#141830"][j];
      c.fill();
    }
  } else if (style === "3d_explainer") {
    const pts = Array.from({ length: 8 }, (_, i) => {
      const x = i & 1 ? 0.18 : -0.18,
        y = i & 2 ? 0.18 : -0.18,
        z = i & 4 ? 0.18 : -0.18;
      const d = z * Math.cos(a) - x * Math.sin(a);
      return [
        (x * Math.cos(a) + z * Math.sin(a)) / (1 + d * 0.6),
        (y + d * 0.38) / (1 + d * 0.6),
      ];
    });
    pts.forEach((pt, i) => {
      for (const k of [1, 2, 4])
        if (!(i & k)) line([pt, pts[i + k]], "#9cdcff", 0.006);
      dot(pt[0], pt[1], 0.012, "white");
    });
    dot(0, 0, 0.055, "#ffb248");
  } else if (paper) {
    c.rotate(-0.12 + 0.04 * Math.sin(a));
    c.fillStyle = "#fff8ec";
    c.fillRect(-0.36, -0.27, 0.72, 0.54);
    for (let i = 0; i < 16; i++)
      line(
        [
          [-0.3, -0.22 + i * 0.029],
          [0.28 - (i % 3) * 0.04, -0.22 + i * 0.029],
        ],
        "#393733",
        0.009,
      );
    c.rotate(0.22);
    c.fillStyle = "#ffdf30";
    c.fillRect(-0.4, -0.06, 0.8, 0.12);
    c.font = "bold .08px Georgia";
    c.textAlign = "center";
    c.fillStyle = "black";
    c.fillText(beat.focus, 0, 0.025, 0.72);
  } else if (style === "roblox_story") {
    c.translate(0.12 * Math.sin(a), -0.06 * Math.abs(Math.sin(a * 4)));
    c.fillStyle = "#ffc779";
    c.fillRect(-0.1, -0.25, 0.2, 0.19);
    c.fillStyle = "#192336";
    c.fillRect(-0.055, -0.19, 0.02, 0.04);
    c.fillRect(0.035, -0.19, 0.02, 0.04);
    c.fillStyle = "#4ba8fc";
    c.fillRect(-0.12, -0.06, 0.24, 0.24);
    for (const dir of [-1, 1]) {
      c.save();
      c.translate(dir * 0.16, -0.04);
      c.rotate(dir * (0.45 + 0.4 * Math.sin(a * 4)));
      c.fillStyle = "#ffc779";
      c.fillRect(-0.036, 0, 0.072, 0.19);
      c.restore();
      c.fillStyle = "#90a6c6";
      c.fillRect(
        dir * 0.065 - 0.055,
        0.18,
        0.11,
        0.15 + dir * 0.04 * Math.sin(4 * a),
      );
    }
  } else if (style === "th1") {
    c.translate(0, video?.videoWidth ? 0.15 : 0);
    const n = 1 + (index % 4);
    line(
      [
        [-0.3, 0],
        [0.3, 0],
      ],
      "#ffffff90",
      0.006,
    );
    for (let i = 0; i < 4; i++)
      dot(
        -0.3 + i * 0.2,
        0,
        i === n - 1 ? 0.032 : 0.016,
        i < n ? "#82f1d9" : "white",
      );
  } else if (plate || !video?.videoWidth) {
    if (style === "th2") {
      for (let i = 0; i < 6; i++)
        dot(-0.2 + i * 0.08, 0.03 * Math.sin(i + a), 0.105, "#466cff75");
    } else {
      c.rotate(Math.PI / 4);
      c.fillStyle = "#2369db";
      c.fillRect(-0.14, -0.14, 0.28, 0.28);
      c.strokeStyle = "white";
      c.lineWidth = 0.003;
      c.strokeRect(-0.15, -0.15, 0.3, 0.3);
      c.rotate(-Math.PI / 4);
      c.fillStyle = "white";
      c.font = "bold .13px Arial";
      c.textAlign = "center";
      c.fillText(String(index + 1), 0, 0.045);
    }
  }
  c.restore();
  const paperCaption = paper && (!take || take.kind === "base");
  const y = h * [0.54, 0.69, 0.81][bands.indexOf(band)];
  const size = u * (style === "th3" ? 0.082 : 0.068);
  c.font =
    (style === "th2" ? "italic " : "bold ") +
    size +
    "px " +
    (style === "th2" || paper ? "Georgia" : "Arial");
  const words = text.split(/\s+/),
    rows: string[] = [""];
  for (const word of words) {
    const i = rows.length - 1,
      next = (rows[i] + " " + word).trim();
    if (rows[i] && c.measureText(next).width > w * 0.85) rows.push(word);
    else rows[i] = next;
  }
  c.save();
  c.translate(cx, y + (1 - p) * move * 22);
  const fit = Math.min(1, (h * 0.32) / (rows.length * size * 1.18));
  c.scale(fit, fit);
  c.textAlign = "center";
  c.textBaseline = "middle";
  c.shadowColor = "#000";
  c.shadowBlur = 12;
  c.shadowOffsetY = 2;
  rows.forEach((row, i) => {
    const pos = (i - (rows.length - 1) / 2) * size * 1.18;
    c.fillStyle = paperCaption ? "#141519" : "white";
    if (paperCaption) c.shadowBlur = 0;
    c.fillText(row, 0, pos, w * 0.86);
    if (row.includes(beat.focus)) {
      const left =
        c.measureText(row.slice(0, row.indexOf(beat.focus))).width -
        c.measureText(row).width / 2;
      const len = c.measureText(beat.focus).width * (calm ? 1 : p);
      line(
        [
          [Math.max(-w * 0.43, left), pos + size * 0.53],
          [Math.min(w * 0.43, left + len), pos + size * 0.53],
        ],
        paperCaption ? "#b02f20" : style === "th2" ? "#709aff" : "#ffdd68",
        size * 0.065,
      );
    }
  });
  c.restore();
}
