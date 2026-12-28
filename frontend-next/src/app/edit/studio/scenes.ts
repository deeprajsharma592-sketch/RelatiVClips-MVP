export function ease(t: number) {
  const x = Math.max(0, Math.min(1, t));
  return x * x * (3 - 2 * x);
}

type Context = CanvasRenderingContext2D;

// Size against both axes. Keep unbroken words intact and constrain their
// rendered width with fillText's maxWidth, including scripts without spaces.
function headline(c: Context, title: string, editorial: boolean) {
  const { width: w, height: h } = c.canvas;
  const width = w * 0.78;
  const family = editorial ? "bold" : "italic";
  let size = Math.min(w, h) * (editorial ? 0.155 : 0.085);
  const lines: string[] = [];
  if (title.trim()) {
    c.font = family + " " + size + "px Georgia, serif";
    for (const word of title.trim().split(/\s+/)) {
      const last = lines.at(-1);
      const next = last + " " + word;
      if (last && c.measureText(next).width <= width)
        lines[lines.length - 1] = next;
      else lines.push(word);
    }
    size = Math.min(
      size,
      (h * (editorial ? 0.55 : 0.29)) / (1.25 * lines.length),
    );
    c.font = family + " " + size + "px Georgia, serif";
  }
  return { lines, size, width };
}

export function cinematic(
  c: Context,
  src: CanvasImageSource,
  zoom: number,
  title: string,
  t: number,
) {
  const { width: w, height: h } = c.canvas;
  const u = Math.min(w, h);
  const travel = ease(t);
  const scale = zoom * (1.05 + 0.07 * travel);
  // Stay inside the overscan at either end of the tracking move.
  c.drawImage(
    src,
    w * ((1 - scale) / 2 + 0.018 - 0.045 * travel),
    h * ((1 - scale) / 2 + 0.012 * travel),
    w * scale,
    h * scale,
  );

  const shade = c.createLinearGradient(0, 0, 0, h);
  shade.addColorStop(0, "#07192355");
  shade.addColorStop(0.35, "#07192308");
  shade.addColorStop(0.82, title.trim() ? "#04121bd9" : "#04121b40");
  shade.addColorStop(1, "#030e17dc");
  c.fillStyle = shade;
  c.fillRect(0, 0, w, h);

  const x = w * (0.07 - 0.4 * ease(t / 0.48));
  const light = c.createRadialGradient(x, h * 0.28, 0, x, h * 0.28, u * 0.66);
  light.addColorStop(0, "#ffdeb67a");
  light.addColorStop(0.45, "#ff91452e");
  light.addColorStop(1, "#ff914500");
  c.fillStyle = light;
  c.fillRect(0, 0, w, h);

  const matte = h * (0.045 + 0.055 * (1 - ease(t / 0.25)));
  c.fillStyle = "#080a0c";
  c.fillRect(0, 0, w, matte);
  c.fillRect(0, h - matte, w, matte);
  const { lines, size, width } = headline(c, title, false);
  if (!lines.length) return;
  const left = w * 0.09;
  const top = h * 0.81 - lines.length * size * 1.25;
  c.fillStyle = "#edc38e";
  c.fillRect(left, top - size * 0.35, u * 0.14 * ease(t / 0.24), u * 0.004);
  c.fillStyle = "#fff8ea";
  c.shadowColor = "#02101a";
  c.shadowBlur = u * 0.012;
  lines.forEach((line, i) => {
    const p = ease((t - (0.1 * i) / lines.length) / 0.22);
    c.globalAlpha = p;
    c.fillText(
      line,
      left,
      top + size * (1.25 * i + 0.67 + 0.42 * (1 - p)),
      width,
    );
  });
}

export function editorial(c: Context, title: string, t: number) {
  const { width: w, height: h } = c.canvas;
  const u = Math.min(w, h);
  c.fillStyle = "#eee8d8";
  c.fillRect(0, 0, w, h);

  // Offset print plates slide past the paper strips on independent paths.
  c.save();
  c.translate(w * (0.77 - 0.12 * t), h * (0.24 + 0.06 * t));
  c.scale(u, u);
  c.fillStyle = "#e8492c";
  c.beginPath();
  c.arc(0, 0, 0.285 + 0.035 * t, 0, 2 * Math.PI);
  c.fill();
  c.rotate(t * 0.86 - 0.45);
  c.strokeStyle = "#19242a";
  c.lineWidth = 0.005;
  c.beginPath();
  for (let i = 0; i < 24; i++) {
    const r = 0.075 + i * 0.014;
    c.moveTo(r + 0.09, 0);
    c.arc(0.09, 0, r, 0, Math.PI * 1.7);
  }
  c.stroke();
  c.restore();

  c.save();
  c.translate(w * 0.12, h * (0.89 - 0.07 * t));
  c.rotate(-0.24 + t * 0.12);
  c.fillStyle = "#233e9c";
  for (let i = 0; i < 12; i++)
    c.fillRect(-u * 0.32, i * u * 0.018, u * (0.62 - 0.016 * i), u * 0.009);
  c.restore();

  const { lines, size, width } = headline(c, title, true);
  lines.forEach((line, i) => {
    const p = ease((t - (0.22 * i) / lines.length) / 0.19);
    const direction = i % 2 ? -1 : 1;
    const length = Math.min(width, c.measureText(line).width);
    const last = i === lines.length - 1;
    c.save();
    c.translate(
      w * 0.1 + direction * u * 0.05 * (1 - p),
      h * 0.5 + (i - (lines.length - 1) / 2) * size * 1.25,
    );
    c.rotate(direction * (0.018 + 0.025 * (1 - p)) - 0.025);
    c.fillStyle = "#181916";
    c.fillRect(-size * 0.22, -size * 0.59, length + size * 0.44, size * 1.2);
    c.fillStyle = "#fffdf6";
    c.fillText(line, 0, size * 0.035, width);
    if (last && t > 0.3) {
      c.beginPath();
      c.rect(
        -size * 0.22,
        -size * 0.59,
        (length + size * 0.44) * ease((t - 0.3) / 0.22),
        size * 1.2,
      );
      c.clip();
      c.fillStyle = "#fff200";
      c.fillRect(-size * 0.22, -size * 0.59, length + size * 0.44, size * 1.2);
      c.fillStyle = "#181916";
      c.fillText(line, 0, size * 0.035, width);
    }
    c.restore();
  });
}
