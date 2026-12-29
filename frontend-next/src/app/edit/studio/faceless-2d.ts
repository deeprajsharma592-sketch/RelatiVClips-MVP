// Pure-2D Canvas 1080×1920 renderer for Faceless Stories.
// ZERO Three.js / WebGL dependencies — runs seamlessly in preview, thumbnails, and MediaBunny export.

import type {
  ChoiceCard,
  FacelessShotTiming,
  FacelessStoryPlan,
  OverlayBadge,
} from "./faceless-story";

const SAFE_DATA_IMAGE_RE = /^data:image\/(?:png|jpe?g|webp|gif);base64,[A-Za-z0-9+/=]+$/i;
const MAX_IMAGE_CACHE_ENTRIES = 48;
const imageCache = new Map<string, HTMLImageElement>();

function clamp(v: number, min: number, max: number): number {
  if (!Number.isFinite(v)) return min;
  return Math.max(min, Math.min(max, v));
}

function easeOutCubic(t: number): number {
  return 1 - (1 - clamp(t, 0, 1)) ** 3;
}

function easeInOutSine(t: number): number {
  return -(Math.cos(Math.PI * clamp(t, 0, 1)) - 1) / 2;
}

function roundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const radius = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + w - radius, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + radius);
  ctx.lineTo(x + w, y + h - radius);
  ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h);
  ctx.lineTo(x + radius, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
  ctx.closePath();
}

function isSafeDataImageUrl(src: string): boolean {
  return typeof src === "string" && SAFE_DATA_IMAGE_RE.test(src.trim());
}

function decodeOneImage(src: string): Promise<HTMLImageElement | null> {
  const clean = src.trim();
  if (!isSafeDataImageUrl(clean)) return Promise.resolve(null);
  const cached = imageCache.get(clean);
  if (cached) return Promise.resolve(cached);
  if (typeof Image === "undefined") return Promise.resolve(null);

  return new Promise((resolve) => {
    const img = new Image();
    img.decoding = "async";
    img.onload = () => {
      if (img.naturalWidth > 0 && img.naturalHeight > 0) {
        if (!imageCache.has(clean)) {
          while (imageCache.size >= MAX_IMAGE_CACHE_ENTRIES) {
            const oldestKey = imageCache.keys().next().value;
            if (oldestKey === undefined) break;
            imageCache.delete(oldestKey);
          }
        }
        imageCache.set(clean, img);
        resolve(img);
      } else {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = clean;
  });
}

export async function loadStoryboardImages(
  frames: Record<string, string>,
): Promise<Map<string, HTMLImageElement>> {
  const out = new Map<string, HTMLImageElement>();
  const entries = Object.entries(frames ?? {});
  await Promise.all(
    entries.map(async ([frameId, dataUrl]) => {
      if (!dataUrl || typeof dataUrl !== "string") return;
      const img = await decodeOneImage(dataUrl);
      if (img) out.set(frameId, img);
    }),
  );
  return out;
}

export function findTimingAtTime(
  timings: FacelessShotTiming[],
  time: number,
  beatId?: string,
): FacelessShotTiming | null {
  if (!timings.length) return null;
  if (beatId) {
    const exact = timings.find((t) => t.beatId === beatId);
    if (exact) return exact;
  }
  for (let i = 0; i < timings.length; i++) {
    const item = timings[i];
    if (time < item.end || i === timings.length - 1) return item;
  }
  return timings[0];
}

function seededRand(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function hashString(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function wrapLines(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
  maxLines = 2,
): string[] {
  const words = text.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const lines: string[] = [];
  for (const word of words) {
    const prev = lines.at(-1);
    if (prev && ctx.measureText(prev + " " + word).width <= maxWidth) {
      lines[lines.length - 1] = prev + " " + word;
    } else {
      lines.push(word);
    }
  }
  if (lines.length <= maxLines) return lines;
  const trimmed = lines.slice(0, maxLines);
  trimmed[maxLines - 1] = trimmed[maxLines - 1].slice(0, 26).trimEnd() + "…";
  return trimmed;
}

function hexWithAlpha(hex: string, alphaHex: string): string {
  const clean = /^#[0-9a-fA-F]{6}$/.test(hex) ? hex : "#0F172A";
  return clean + alphaHex;
}

export function drawPure2DFallbackArt(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  plan: FacelessStoryPlan,
  timing: FacelessShotTiming,
  p: number,
): void {
  const { palette } = plan.visualBible;
  const seed = hashString(`${plan.style}:${timing.frameId}:${timing.beatId}`);
  const rand = seededRand(seed);
  const progress = clamp(p, 0, 1);

  ctx.save();
  if (plan.style === "cutaway_explainer") {
    // Clean studio gradient + blueprint cross-section cutaway rings
    const bg = ctx.createRadialGradient(
      width * 0.5,
      height * 0.4,
      width * 0.06,
      width * 0.5,
      height * 0.42,
      height * 0.72,
    );
    bg.addColorStop(0, palette.secondary);
    bg.addColorStop(1, palette.bg);
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, width, height);

    // Subtle engineering grid
    ctx.strokeStyle = hexWithAlpha(palette.accent, "22");
    ctx.lineWidth = Math.max(1, width * 0.0018);
    const step = width / 12;
    for (let x = step; x < width; x += step) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }
    for (let y = step; y < height; y += step) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
      ctx.stroke();
    }

    // Layered schematic cutaway disc
    const cx = width * (0.48 + (timing.crop.x - 0.5) * 0.25);
    const cy = height * (0.41 + (timing.crop.y - 0.46) * 0.2);
    const baseR = width * 0.28 * clamp(timing.crop.scale * 0.88, 0.85, 1.3);
    const pulse = 1 + Math.sin(progress * Math.PI * 2) * 0.025;

    for (let ring = 3; ring >= 1; ring--) {
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * (ring * 0.34) * pulse, 0, Math.PI * 2);
      ctx.fillStyle =
        ring === 3
          ? hexWithAlpha(palette.secondary, "DD")
          : ring === 2
            ? hexWithAlpha(palette.accent, "38")
            : hexWithAlpha(palette.highlight, "55");
      ctx.fill();
      ctx.lineWidth = Math.max(2, width * 0.003);
      ctx.strokeStyle =
        ring === 1 ? palette.highlight : hexWithAlpha(palette.accent, "BB");
      ctx.stroke();
    }

    // Cutaway wedge slice
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, baseR * 1.08, -0.55, 0.72);
    ctx.closePath();
    ctx.fillStyle = hexWithAlpha(palette.bg, "CC");
    ctx.fill();
    ctx.strokeStyle = palette.highlight;
    ctx.lineWidth = Math.max(2, width * 0.0035);
    ctx.stroke();

    // Inner cross-section bars
    for (let b = 0; b < 4; b++) {
      const by = cy - baseR * 0.32 + b * baseR * 0.19;
      const bw = baseR * (0.48 + (b % 2) * 0.18 + progress * 0.06);
      ctx.fillStyle = b === 1 ? palette.highlight : palette.accent;
      roundedRect(ctx, cx - bw * 0.45, by, bw, baseR * 0.075, baseR * 0.03);
      ctx.fill();
    }
  } else if (plan.style === "editorial_collage") {
    // Warm newsprint paper cutout collage card
    ctx.fillStyle = palette.bg;
    ctx.fillRect(0, 0, width, height);

    // Subtle ruled paper texture lines
    ctx.strokeStyle = hexWithAlpha(palette.text, "12");
    ctx.lineWidth = Math.max(1, width * 0.0014);
    const lineGap = height / 28;
    for (let y = lineGap * 2; y < height; y += lineGap) {
      ctx.beginPath();
      ctx.moveTo(width * 0.07, y);
      ctx.lineTo(width * 0.93, y);
      ctx.stroke();
    }

    // Offset stacked paper cards
    const shift = (progress - 0.5) * width * 0.025;
    ctx.fillStyle = palette.secondary;
    roundedRect(ctx, width * 0.12 - shift, height * 0.21, width * 0.76, height * 0.43, width * 0.018);
    ctx.fill();
    ctx.strokeStyle = palette.text;
    ctx.lineWidth = Math.max(2, width * 0.003);
    ctx.stroke();

    ctx.fillStyle = "#FFFFFF";
    roundedRect(ctx, width * 0.1 + shift, height * 0.24, width * 0.78, height * 0.4, width * 0.018);
    ctx.fill();
    ctx.strokeStyle = palette.text;
    ctx.lineWidth = Math.max(2, width * 0.0032);
    ctx.stroke();

    // Accent geometric chart cutout bars inside the collage card
    const barBaseY = height * 0.57;
    const barCount = 5;
    for (let b = 0; b < barCount; b++) {
      const hFactor = 0.22 + rand() * 0.55 + (b === barCount - 1 ? 0.16 * progress : 0);
      const bh = height * 0.22 * clamp(hFactor, 0.15, 0.92);
      const bx = width * 0.18 + b * width * 0.132;
      ctx.fillStyle = b === barCount - 1 ? palette.accent : b === 2 ? palette.highlight : palette.text;
      ctx.fillRect(bx, barBaseY - bh, width * 0.09, bh);
    }

    // Diagonal highlighter strip across upper corner
    ctx.save();
    ctx.translate(width * 0.24, height * 0.28);
    ctx.rotate(-0.08);
    ctx.fillStyle = hexWithAlpha(palette.highlight, "D8");
    ctx.fillRect(-width * 0.14, -height * 0.018, width * 0.48, height * 0.036);
    ctx.restore();
  } else if (plan.style === "xperiment_diary") {
    // Raw dark-grain 1st-person hostel & founder diary (xerox monochrome + amber lamp glint)
    ctx.fillStyle = palette.bg;
    ctx.fillRect(0, 0, width, height);

    // Harsh disposable-camera flash falloff cone
    const flashX = width * (0.44 + (timing.crop.x - 0.5) * 0.25);
    const flashY = height * (0.36 + (timing.crop.y - 0.46) * 0.2);
    const flash = ctx.createRadialGradient(
      flashX,
      flashY,
      width * 0.03,
      flashX,
      flashY,
      height * 0.58,
    );
    flash.addColorStop(0, "rgba(242, 239, 233, 0.24)");
    flash.addColorStop(0.32, hexWithAlpha(palette.secondary, "C8"));
    flash.addColorStop(0.75, "rgba(14, 15, 18, 0.94)");
    flash.addColorStop(1, "#050608");
    ctx.fillStyle = flash;
    ctx.fillRect(0, 0, width, height);

    // Stark hostel room / concrete hallway architectural perspective lines
    const drift = (progress - 0.5) * width * 0.03;
    ctx.strokeStyle = "rgba(242, 239, 233, 0.14)";
    ctx.lineWidth = Math.max(1.5, width * 0.0022);
    const vpX = width * 0.5 + drift;
    const vpY = height * 0.42;
    const corners = [
      [0, height * 0.08],
      [width, height * 0.08],
      [0, height * 0.72],
      [width, height * 0.72],
    ];
    for (const [cx, cy] of corners) {
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(vpX, vpY);
      ctx.stroke();
    }

    // Hostel desk / bunk metal frame silhouette in stark high-contrast ink
    ctx.fillStyle = "#15171C";
    roundedRect(
      ctx,
      width * 0.12 - drift * 0.4,
      height * 0.34,
      width * 0.76,
      height * 0.28,
      width * 0.012,
    );
    ctx.fill();
    ctx.strokeStyle = "rgba(242, 239, 233, 0.26)";
    ctx.lineWidth = Math.max(2, width * 0.0028);
    ctx.stroke();

    // Clipped laptop glow rectangle on the desk
    const screenX = width * 0.28 - drift * 0.25;
    const screenY = height * 0.41;
    const screenW = width * 0.44;
    const screenH = height * 0.135;
    ctx.fillStyle = "rgba(242, 239, 233, 0.88)";
    roundedRect(ctx, screenX, screenY, screenW, screenH, width * 0.008);
    ctx.fill();
    ctx.fillStyle = "#0E0F12";
    for (let line = 0; line < 4; line++) {
      const lw = screenW * (0.45 + rand() * 0.38);
      ctx.fillRect(
        screenX + width * 0.03,
        screenY + height * 0.02 + line * height * 0.026,
        lw,
        Math.max(3, height * 0.0055),
      );
    }

    // Subtle amber LED / desk lamp glint
    const ledX = width * 0.79 - drift * 0.2;
    const ledY = height * 0.37;
    const glint = ctx.createRadialGradient(
      ledX,
      ledY,
      width * 0.004,
      ledX,
      ledY,
      width * 0.18,
    );
    glint.addColorStop(0, hexWithAlpha(palette.accent, "CC"));
    glint.addColorStop(0.35, hexWithAlpha(palette.accent, "36"));
    glint.addColorStop(1, "rgba(232, 168, 73, 0)");
    ctx.fillStyle = glint;
    ctx.beginPath();
    ctx.arc(ledX, ledY, width * 0.18, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = palette.accent;
    ctx.beginPath();
    ctx.arc(ledX, ledY, Math.max(4, width * 0.009), 0, Math.PI * 2);
    ctx.fill();

    // Xerox contact-sheet horizontal scratches
    ctx.strokeStyle = "rgba(242, 239, 233, 0.08)";
    ctx.lineWidth = Math.max(1, width * 0.0014);
    for (let s = 0; s < 14; s++) {
      const sy = rand() * height * 0.72;
      ctx.beginPath();
      ctx.moveTo(width * 0.06, sy);
      ctx.lineTo(width * (0.2 + rand() * 0.74), sy);
      ctx.stroke();
    }
  } else {
    // Noir thriller moody 2D graphic novel backdrop
    const bg = ctx.createLinearGradient(0, 0, 0, height);
    bg.addColorStop(0, palette.bg);
    bg.addColorStop(0.55, palette.secondary);
    bg.addColorStop(1, "#05070C");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, width, height);

    // Streetlight cone beam
    const lampX = width * (0.3 + rand() * 0.4);
    const beam = ctx.createLinearGradient(lampX, height * 0.06, lampX, height * 0.72);
    beam.addColorStop(0, hexWithAlpha(palette.highlight, "55"));
    beam.addColorStop(0.45, hexWithAlpha(palette.highlight, "16"));
    beam.addColorStop(1, "#00000000");
    ctx.fillStyle = beam;
    ctx.beginPath();
    ctx.moveTo(lampX - width * 0.03, height * 0.06);
    ctx.lineTo(lampX + width * 0.03, height * 0.06);
    ctx.lineTo(lampX + width * 0.46, height * 0.74);
    ctx.lineTo(lampX - width * 0.46, height * 0.74);
    ctx.closePath();
    ctx.fill();

    // Noir cityscape silhouettes with warm lit windows
    const buildingCount = 7;
    const parallax = (progress - 0.5) * width * 0.035;
    for (let i = 0; i < buildingCount; i++) {
      const bw = width * (0.14 + rand() * 0.12);
      const bh = height * (0.28 + rand() * 0.34);
      const bx = i * (width / (buildingCount - 1)) - bw * 0.4 + parallax * (i % 2 === 0 ? 1 : -0.6);
      const by = height * 0.68 - bh * 0.72;
      ctx.fillStyle = i % 2 === 0 ? "#0B101B" : "#101725";
      ctx.fillRect(bx, by, bw, height - by);
      // Sparse glowing windows
      const cols = Math.max(2, Math.floor(bw / (width * 0.045)));
      const rows = 4;
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          if (rand() > 0.68) {
            ctx.fillStyle = rand() > 0.8 ? palette.accent : hexWithAlpha(palette.highlight, "99");
            ctx.fillRect(
              bx + bw * 0.16 + c * (bw * 0.22),
              by + height * 0.035 + r * height * 0.045,
              bw * 0.1,
              height * 0.018,
            );
          }
        }
      }
    }

    // Subtle rain streaks
    ctx.strokeStyle = "rgba(248, 246, 241, 0.10)";
    ctx.lineWidth = Math.max(1, width * 0.0014);
    const rainShift = progress * height * 0.18;
    for (let i = 0; i < 28; i++) {
      const rx = rand() * width;
      const ry = ((rand() * height) + rainShift) % height;
      ctx.beginPath();
      ctx.moveTo(rx, ry);
      ctx.lineTo(rx - width * 0.016, ry + height * 0.042);
      ctx.stroke();
    }

    // Dramatic red accent slash bar
    ctx.fillStyle = hexWithAlpha(palette.accent, "C8");
    ctx.fillRect(width * 0.08, height * 0.66, width * (0.24 + 0.1 * progress), Math.max(3, height * 0.004));
  }

  // Scene label watermark on fallback card so users immediately know the beat context
  const kf = plan.keyframes.find((k) => k.id === timing.frameId);
  if (kf) {
    ctx.font = `700 ${Math.round(width * 0.03)}px system-ui, -apple-system, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle =
      plan.style === "editorial_collage"
        ? hexWithAlpha(palette.text, "78")
        : "rgba(255, 255, 255, 0.42)";
    ctx.fillText(kf.label.toUpperCase(), width * 0.5, height * 0.155, width * 0.78);
  }
  ctx.restore();
}

function drawKeyframedImage(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  image: HTMLImageElement,
  timing: FacelessShotTiming,
  p: number,
  inset: number,
) {
  const imgW =
    typeof image.naturalWidth === "number" && image.naturalWidth > 0
      ? image.naturalWidth
      : image.width || width;
  const imgH =
    typeof image.naturalHeight === "number" && image.naturalHeight > 0
      ? image.naturalHeight
      : image.height || height;

  const ep = easeInOutSine(p);
  const punchEase = easeOutCubic(Math.min(1, p / 0.24));
  let motionScale = 1;
  let dx = 0;
  let dy = 0;

  switch (timing.camera) {
    case "push_in":
      motionScale = 1.0 + 0.14 * ep;
      break;
    case "pull_out":
      motionScale = 1.15 - 0.13 * ep;
      break;
    case "pan_left":
      motionScale = 1.12;
      dx = 0.045 - 0.09 * ep;
      break;
    case "pan_right":
      motionScale = 1.12;
      dx = -0.045 + 0.09 * ep;
      break;
    case "drift_up":
      motionScale = 1.1;
      dy = 0.042 - 0.084 * ep;
      break;
    case "punch_in":
      motionScale = 1.18 - 0.11 * punchEase + 0.04 * p;
      break;
  }

  const cropScale = clamp(timing.crop?.scale ?? 1.04, 1.0, 1.9);
  const finalScale = cropScale * motionScale;
  const targetW = width - inset * 2;
  const targetH = height - inset * 2;
  const cover = Math.max(targetW / imgW, targetH / imgH);
  const drawW = imgW * cover * finalScale;
  const drawH = imgH * cover * finalScale;

  const focusX = clamp((timing.crop?.x ?? 0.5) + dx, 0.08, 0.92);
  const focusY = clamp((timing.crop?.y ?? 0.46) + dy, 0.08, 0.92);
  const maxOffsetX = Math.max(0, drawW - targetW);
  const maxOffsetY = Math.max(0, drawH - targetH);
  const drawX = inset - clamp(focusX * drawW - targetW / 2, 0, maxOffsetX);
  const drawY = inset - clamp(focusY * drawH - targetH / 2, 0, maxOffsetY);

  ctx.save();
  if (inset > 0) {
    roundedRect(ctx, inset, inset, targetW, targetH, width * 0.02);
    ctx.clip();
  }
  ctx.drawImage(image, drawX, drawY, drawW, drawH);
  ctx.restore();
}

function drawStyleFinish(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  plan: FacelessStoryPlan,
  time: number,
) {
  const { palette } = plan.visualBible;
  ctx.save();

  if (plan.style === "noir_thriller") {
    // Deep noir vignette
    const vig = ctx.createRadialGradient(
      width * 0.5,
      height * 0.44,
      width * 0.2,
      width * 0.5,
      height * 0.48,
      height * 0.65,
    );
    vig.addColorStop(0, "rgba(0,0,0,0)");
    vig.addColorStop(1, "rgba(4,6,11,0.72)");
    ctx.fillStyle = vig;
    ctx.fillRect(0, 0, width, height);

    // Subtle animated procedural film grain (fast seeded specks, zero pixel buffer alloc)
    const frameBucket = Math.floor(time * 12);
    const rand = seededRand(frameBucket * 7919 + 42);
    const dotSize = Math.max(2, Math.round(width * 0.0028));
    for (let i = 0; i < 90; i++) {
      const gx = rand() * width;
      const gy = rand() * height;
      ctx.fillStyle =
        i % 2 === 0
          ? `rgba(255,255,255,${(0.02 + rand() * 0.035).toFixed(3)})`
          : `rgba(0,0,0,${(0.04 + rand() * 0.05).toFixed(3)})`;
      ctx.fillRect(gx, gy, dotSize, dotSize);
    }

    // Crisp bottom gradient for caption legibility
    const fade = ctx.createLinearGradient(0, height * 0.58, 0, height);
    fade.addColorStop(0, "rgba(5,7,12,0)");
    fade.addColorStop(0.65, "rgba(5,7,12,0.74)");
    fade.addColorStop(1, "rgba(5,7,12,0.92)");
    ctx.fillStyle = fade;
    ctx.fillRect(0, height * 0.58, width, height * 0.42);
  } else if (plan.style === "xperiment_diary") {
    // Stark high-contrast dark vignette
    const vig = ctx.createRadialGradient(
      width * 0.5,
      height * 0.42,
      width * 0.16,
      width * 0.5,
      height * 0.46,
      height * 0.62,
    );
    vig.addColorStop(0, "rgba(0,0,0,0)");
    vig.addColorStop(0.68, "rgba(8,9,12,0.42)");
    vig.addColorStop(1, "rgba(5,6,8,0.84)");
    ctx.fillStyle = vig;
    ctx.fillRect(0, 0, width, height);

    // Raw monochrome dark-grain overlay (high-contrast xerox specks + fine film scratches)
    const frameBucket = Math.floor(time * 14);
    const rand = seededRand(frameBucket * 104729 + 317);
    const grainSize = Math.max(2, Math.round(width * 0.003));
    for (let i = 0; i < 140; i++) {
      const gx = rand() * width;
      const gy = rand() * height;
      ctx.fillStyle =
        i % 3 === 0
          ? `rgba(242,239,233,${(0.03 + rand() * 0.055).toFixed(3)})`
          : `rgba(0,0,0,${(0.06 + rand() * 0.08).toFixed(3)})`;
      ctx.fillRect(gx, gy, grainSize, grainSize);
    }

    // Subtle 35mm contact-sheet hairline border + amber live corner tick
    const inset = width * 0.03;
    ctx.strokeStyle = "rgba(242, 239, 233, 0.16)";
    ctx.lineWidth = Math.max(1.5, width * 0.002);
    roundedRect(ctx, inset, inset, width - inset * 2, height - inset * 2, width * 0.014);
    ctx.stroke();

    ctx.fillStyle = palette.accent;
    ctx.fillRect(width - inset - width * 0.06, inset + width * 0.018, width * 0.042, Math.max(3, height * 0.0032));

    // High-contrast bottom readability scrim for captions
    const fade = ctx.createLinearGradient(0, height * 0.58, 0, height);
    fade.addColorStop(0, "rgba(14,15,18,0)");
    fade.addColorStop(0.62, "rgba(14,15,18,0.78)");
    fade.addColorStop(1, "rgba(14,15,18,0.95)");
    ctx.fillStyle = fade;
    ctx.fillRect(0, height * 0.58, width, height * 0.42);
  } else if (plan.style === "cutaway_explainer") {
    // Clean studio rim frame + subtle top glow + bottom readability fade
    const fade = ctx.createLinearGradient(0, height * 0.62, 0, height);
    fade.addColorStop(0, "rgba(10,20,38,0)");
    fade.addColorStop(0.7, "rgba(10,20,38,0.7)");
    fade.addColorStop(1, "rgba(10,20,38,0.9)");
    ctx.fillStyle = fade;
    ctx.fillRect(0, height * 0.62, width, height * 0.38);

    const inset = width * 0.028;
    ctx.strokeStyle = hexWithAlpha(palette.accent, "55");
    ctx.lineWidth = Math.max(2, width * 0.0028);
    roundedRect(ctx, inset, inset, width - inset * 2, height - inset * 2, width * 0.026);
    ctx.stroke();
  } else {
    // Editorial collage newsprint border + halftone corner dots + highlighter accent bar
    const pad = width * 0.036;
    ctx.strokeStyle = palette.bg;
    ctx.lineWidth = pad * 2;
    ctx.strokeRect(0, 0, width, height);

    ctx.strokeStyle = palette.text;
    ctx.lineWidth = Math.max(2, width * 0.0032);
    roundedRect(ctx, pad, pad, width - pad * 2, height - pad * 2, width * 0.016);
    ctx.stroke();

    // Halftone corner dot clusters
    ctx.fillStyle = hexWithAlpha(palette.accent, "42");
    const dotR = Math.max(2, width * 0.0042);
    const gap = width * 0.022;
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4 - r; c++) {
        ctx.beginPath();
        ctx.arc(width - pad - gap * (c + 1), pad + gap * (r + 1), dotR, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(pad + gap * (c + 1), height - pad - gap * (r + 1), dotR, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Bottom warm scrim so captions pop cleanly on collage prints
    const fade = ctx.createLinearGradient(0, height * 0.62, 0, height - pad);
    fade.addColorStop(0, "rgba(20,21,25,0)");
    fade.addColorStop(0.68, "rgba(20,21,25,0.68)");
    fade.addColorStop(1, "rgba(20,21,25,0.88)");
    ctx.fillStyle = fade;
    ctx.fillRect(pad, height * 0.62, width - pad * 2, height * 0.38 - pad);

    // Subtle yellow highlighter accent bar
    ctx.fillStyle = palette.highlight;
    ctx.fillRect(pad + width * 0.04, pad + width * 0.04, width * 0.14, Math.max(5, height * 0.006));
  }

  ctx.restore();
}

function drawOverlay(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  plan: FacelessStoryPlan,
  overlay: OverlayBadge,
  p: number,
) {
  const { palette } = plan.visualBible;
  const enter = easeOutCubic(Math.min(1, p / 0.18));
  const slideY = (1 - enter) * height * 0.018;

  ctx.save();
  ctx.globalAlpha = clamp(enter, 0.05, 1);

  if (overlay.kind === "stamp") {
    const fontSize = Math.round(width * 0.028);
    ctx.font = `800 ${fontSize}px ui-monospace, SFMono-Regular, Menlo, monospace`;
    const label = overlay.label.toUpperCase();
    const tw = ctx.measureText(label).width;
    const padX = width * 0.028;
    const dotOffset = width * 0.028;
    const boxW = Math.min(width * 0.84, tw + padX * 2 + width * 0.032);
    const boxH = fontSize * 2.05;
    const x = width * 0.068;
    const y = height * 0.062 + slideY;

    ctx.fillStyle =
      plan.style === "editorial_collage"
        ? palette.text
        : plan.style === "xperiment_diary"
          ? "rgba(14,15,18,0.92)"
          : "rgba(9,13,22,0.86)";
    roundedRect(ctx, x, y, boxW, boxH, Math.max(6, width * 0.012));
    ctx.fill();
    ctx.strokeStyle = palette.accent;
    ctx.lineWidth = Math.max(2, width * 0.003);
    ctx.stroke();

    // Accent indicator dot
    ctx.fillStyle = plan.style === "editorial_collage" ? palette.highlight : palette.accent;
    ctx.beginPath();
    ctx.arc(x + padX, y + boxH / 2, fontSize * 0.24, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = plan.style === "xperiment_diary" ? palette.text : "#FFFFFF";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(
      label,
      x + padX + dotOffset,
      y + boxH / 2 + 1,
      Math.max(1, boxW - padX * 2 - dotOffset),
    );
  } else if (overlay.kind === "stat") {
    const x = width * 0.068;
    const y = height * 0.12 + slideY;
    const numSize = Math.round(width * 0.092);
    const subSize = Math.round(width * 0.026);
    ctx.font = `900 ${numSize}px system-ui, -apple-system, sans-serif`;
    const labelW = ctx.measureText(overlay.label).width;
    ctx.font = `700 ${subSize}px system-ui, -apple-system, sans-serif`;
    const detailW = overlay.detail ? ctx.measureText(overlay.detail.toUpperCase()).width : 0;
    const boxW = Math.min(width * 0.72, Math.max(labelW, detailW) + width * 0.088);
    const boxH = overlay.detail ? numSize * 1.48 : numSize * 1.18;

    ctx.fillStyle =
      plan.style === "editorial_collage"
        ? "#FAF8F3"
        : plan.style === "xperiment_diary"
          ? "rgba(14,15,18,0.92)"
          : "rgba(9,13,22,0.88)";
    roundedRect(ctx, x, y, boxW, boxH, Math.max(8, width * 0.016));
    ctx.fill();
    ctx.strokeStyle =
      plan.style === "editorial_collage"
        ? palette.text
        : plan.style === "xperiment_diary"
          ? hexWithAlpha(palette.accent, "CC")
          : hexWithAlpha(palette.highlight, "AA");
    ctx.lineWidth = Math.max(2, width * 0.0032);
    ctx.stroke();

    // Side accent strip
    ctx.fillStyle = plan.style === "xperiment_diary" ? palette.accent : palette.highlight;
    ctx.fillRect(x, y, Math.max(6, width * 0.012), boxH);

    ctx.fillStyle =
      plan.style === "editorial_collage"
        ? palette.text
        : plan.style === "xperiment_diary"
          ? palette.text
          : palette.highlight;
    ctx.font = `900 ${numSize}px system-ui, -apple-system, sans-serif`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(overlay.label, x + width * 0.036, y + numSize * 0.1, boxW - width * 0.06);

    if (overlay.detail) {
      ctx.fillStyle =
        plan.style === "editorial_collage"
          ? "#3B3F4A"
          : plan.style === "xperiment_diary"
            ? palette.accent
            : "rgba(255,255,255,0.88)";
      ctx.font = `700 ${subSize}px system-ui, -apple-system, sans-serif`;
      ctx.fillText(
        overlay.detail.toUpperCase(),
        x + width * 0.036,
        y + numSize * 1.04,
        boxW - width * 0.06,
      );
    }
  } else if (overlay.kind === "pointer") {
    const tx = clamp(overlay.targetX ?? 0.52, 0.14, 0.86) * width;
    const ty = clamp(overlay.targetY ?? 0.44, 0.18, 0.64) * height;
    const labelOnRight = tx < width * 0.56;
    const labelFont = Math.round(width * 0.03);
    const detailFont = Math.round(width * 0.022);
    ctx.font = `800 ${labelFont}px system-ui, -apple-system, sans-serif`;
    const lw = ctx.measureText(overlay.label.toUpperCase()).width;
    ctx.font = `600 ${detailFont}px system-ui, -apple-system, sans-serif`;
    const dw = overlay.detail ? ctx.measureText(overlay.detail).width : 0;
    const pillW = Math.min(width * 0.46, Math.max(lw, dw) + width * 0.06);
    const pillH = overlay.detail ? labelFont * 2.45 : labelFont * 1.78;
    const px = labelOnRight
      ? clamp(tx + width * 0.09, width * 0.06, width - pillW - width * 0.06)
      : clamp(tx - width * 0.09 - pillW, width * 0.06, width - pillW - width * 0.06);
    const gapY = height * 0.065;
    const minPillY = height * 0.08;
    const maxPillY = height * 0.56;
    const placeBelow = ty - pillH - gapY < minPillY;
    const py = placeBelow
      ? clamp(ty + gapY, minPillY, maxPillY)
      : clamp(ty - pillH - gapY, minPillY, maxPillY);

    // Bent leader line
    const anchorX = labelOnRight ? px + width * 0.02 : px + pillW - width * 0.02;
    const anchorY = placeBelow ? py : py + pillH;
    const elbowX = anchorX;
    const elbowY = placeBelow
      ? Math.min(anchorY, ty + height * 0.015)
      : Math.max(anchorY, ty - height * 0.015);
    ctx.strokeStyle = palette.highlight;
    ctx.lineWidth = Math.max(3, width * 0.0045);
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(tx, ty);
    ctx.lineTo(elbowX, elbowY);
    ctx.lineTo(anchorX, anchorY);
    ctx.stroke();

    // Glowing target dot + outer ring
    const ringR = width * (0.022 + Math.sin(p * Math.PI * 3) * 0.005);
    ctx.strokeStyle = hexWithAlpha(palette.highlight, "99");
    ctx.lineWidth = Math.max(2, width * 0.003);
    ctx.beginPath();
    ctx.arc(tx, ty, ringR, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = palette.highlight;
    ctx.beginPath();
    ctx.arc(tx, ty, width * 0.011, 0, Math.PI * 2);
    ctx.fill();

    // Floating label pill
    ctx.fillStyle = "rgba(9,18,34,0.92)";
    roundedRect(ctx, px, py, pillW, pillH, Math.max(8, width * 0.016));
    ctx.fill();
    ctx.strokeStyle = palette.highlight;
    ctx.lineWidth = Math.max(2, width * 0.003);
    ctx.stroke();

    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillStyle = palette.highlight;
    ctx.font = `800 ${labelFont}px system-ui, -apple-system, sans-serif`;
    ctx.fillText(overlay.label.toUpperCase(), px + width * 0.028, py + labelFont * 0.34, pillW - width * 0.056);
    if (overlay.detail) {
      ctx.fillStyle = "#FFFFFF";
      ctx.font = `600 ${detailFont}px system-ui, -apple-system, sans-serif`;
      ctx.fillText(overlay.detail, px + width * 0.028, py + labelFont * 1.38, pillW - width * 0.056);
    }
  } else if (overlay.kind === "quote") {
    const qFont = Math.round(width * 0.036);
    const boxW = width * 0.84;
    const x = width * 0.08;
    const y = height * 0.14 + slideY;
    ctx.font = `700 ${qFont}px Georgia, serif`;
    const lines = wrapLines(ctx, `“${overlay.label}”`, boxW - width * 0.08, 3);
    const boxH = lines.length * qFont * 1.32 + width * 0.06;

    ctx.fillStyle =
      plan.style === "editorial_collage" ? "#FFFFFF" : "rgba(9,13,22,0.88)";
    roundedRect(ctx, x, y, boxW, boxH, Math.max(8, width * 0.014));
    ctx.fill();
    ctx.fillStyle = palette.accent;
    ctx.fillRect(x, y, Math.max(6, width * 0.01), boxH);

    ctx.fillStyle = plan.style === "editorial_collage" ? palette.text : "#FFFFFF";
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    lines.forEach((line, idx) => {
      ctx.fillText(line, x + width * 0.04, y + width * 0.03 + idx * qFont * 1.32, boxW - width * 0.07);
    });
  }

  ctx.restore();
}

function drawChoiceCard(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  plan: FacelessStoryPlan,
  choiceCard: ChoiceCard,
  p: number,
) {
  if (p < 0.55) return;
  const { palette } = plan.visualBible;
  const reveal = easeOutCubic(clamp((p - 0.55) / 0.14, 0, 1));
  const slideY = (1 - reveal) * height * 0.045;

  ctx.save();
  ctx.globalAlpha = reveal;

  // Soft dimming scrim behind cards for high contrast
  ctx.fillStyle = "rgba(4,7,14,0.52)";
  ctx.fillRect(0, 0, width, height);

  const promptFont = Math.round(width * 0.048);
  ctx.font = `900 ${promptFont}px system-ui, -apple-system, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillStyle = "#FFFFFF";
  ctx.fillText(choiceCard.prompt.toUpperCase(), width * 0.5, height * 0.31 + slideY, width * 0.86);

  const gap = width * 0.04;
  const margin = width * 0.068;
  const cardW = (width - margin * 2 - gap) / 2;
  const cardH = height * 0.185;
  const cardY = height * 0.375 + slideY;

  const cards: Array<{ badge: string; text: string; bg: string; accent: string; x: number }> = [
    {
      badge: "A",
      text: choiceCard.optionA,
      bg: "#101622",
      accent: palette.highlight,
      x: margin,
    },
    {
      badge: "B",
      text: choiceCard.optionB,
      bg: "#14111D",
      accent: palette.accent,
      x: margin + cardW + gap,
    },
  ];

  for (const card of cards) {
    ctx.fillStyle = card.bg;
    roundedRect(ctx, card.x, cardY, cardW, cardH, width * 0.028);
    ctx.fill();
    ctx.strokeStyle = card.accent;
    ctx.lineWidth = Math.max(3, width * 0.006);
    ctx.stroke();

    // Letter badge circle
    const badgeR = width * 0.046;
    const badgeCx = card.x + cardW / 2;
    const badgeCy = cardY + badgeR * 1.45;
    ctx.fillStyle = card.accent;
    ctx.beginPath();
    ctx.arc(badgeCx, badgeCy, badgeR, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = card.accent === palette.highlight ? "#141519" : "#FFFFFF";
    ctx.font = `900 ${Math.round(badgeR * 1.12)}px system-ui, -apple-system, sans-serif`;
    ctx.fillText(card.badge, badgeCx, badgeCy + 1);

    const optFont = Math.round(width * 0.036);
    ctx.font = `800 ${optFont}px system-ui, -apple-system, sans-serif`;
    ctx.fillStyle = "#FFFFFF";
    const lines = wrapLines(ctx, card.text.toUpperCase(), cardW - width * 0.06, 2);
    lines.forEach((line, idx) => {
      ctx.fillText(
        line,
        card.x + cardW / 2,
        cardY + cardH * 0.64 + idx * optFont * 1.22,
        cardW - width * 0.055,
      );
    });
  }

  if (choiceCard.cta) {
    const ctaFont = Math.round(width * 0.03);
    ctx.font = `800 ${ctaFont}px system-ui, -apple-system, sans-serif`;
    const ctaText = choiceCard.cta.toUpperCase();
    const tw = ctx.measureText(ctaText).width;
    const pillW = Math.min(width * 0.86, tw + width * 0.09);
    const pillH = ctaFont * 2.15;
    const pillX = (width - pillW) / 2;
    const pillY = cardY + cardH + height * 0.04;

    ctx.fillStyle = palette.highlight;
    roundedRect(ctx, pillX, pillY, pillW, pillH, pillH / 2);
    ctx.fill();

    ctx.fillStyle = "#141519";
    ctx.fillText(ctaText, width * 0.5, pillY + pillH / 2 + 1, pillW - width * 0.06);
  }

  ctx.restore();
}

function drawCaptions(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  plan: FacelessStoryPlan,
  timing: FacelessShotTiming,
  time: number,
) {
  const { palette } = plan.visualBible;
  const words = timing.words?.length
    ? timing.words
    : timing.text
        .trim()
        .split(/\s+/)
        .filter(Boolean)
        .map((text, idx, arr) => {
          const span = Math.max(0.1, timing.end - timing.start) / arr.length;
          return { text, start: timing.start + idx * span, end: timing.start + (idx + 1) * span };
        });
  if (!words.length) return;

  // Locate active word index at `time`
  let activeIdx = words.findIndex((w) => time >= w.start && time < w.end);
  if (activeIdx < 0) {
    activeIdx = time >= words[words.length - 1].end ? words.length - 1 : 0;
  }

  // Show a crisp chunk of 4 words centered around active word
  const chunkSize = 4;
  const chunkStart = Math.floor(activeIdx / chunkSize) * chunkSize;
  const visible = words.slice(chunkStart, chunkStart + chunkSize);

  const fontSize = Math.round(Math.min(width * 0.062, height * 0.036));
  const spaceW = fontSize * 0.3;
  ctx.save();
  ctx.font = `900 ${fontSize}px system-ui, -apple-system, Impact, sans-serif`;
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";

  const maxRowW = width * 0.86;
  const metrics = visible.map((w) => {
    const text = w.text.toUpperCase();
    return {
      text,
      width: Math.min(ctx.measureText(text).width, maxRowW),
      active: w === words[activeIdx],
    };
  });
  const rows: typeof metrics[] = [[]];
  let rowW = 0;
  for (const item of metrics) {
    const needed = item.width + (rows[rows.length - 1].length ? spaceW : 0);
    if (rows[rows.length - 1].length && rowW + needed > maxRowW) {
      rows.push([item]);
      rowW = item.width;
    } else {
      rows[rows.length - 1].push(item);
      rowW += needed;
    }
  }

  // Lower safe zone above IG Reels / YT Shorts bottom chrome
  const centerY = height * 0.775;
  const lineH = fontSize * 1.38;
  const startY = centerY - ((rows.length - 1) * lineH) / 2;

  rows.forEach((row, rIdx) => {
    const totalW =
      row.reduce((acc, item) => acc + item.width, 0) +
      Math.max(0, row.length - 1) * spaceW;
    let cursorX = (width - totalW) / 2;
    const y = startY + rIdx * lineH;

    for (const item of row) {
      if (item.active) {
        const padX = fontSize * 0.2;
        const padY = fontSize * 0.14;
        ctx.fillStyle = palette.highlight;
        roundedRect(
          ctx,
          cursorX - padX,
          y - fontSize * 0.56 - padY * 0.25,
          item.width + padX * 2,
          fontSize * 1.12 + padY * 0.5,
          fontSize * 0.18,
        );
        ctx.fill();

        ctx.fillStyle = "#141519";
        ctx.fillText(item.text, cursorX, y + 1, item.width);
      } else {
        ctx.lineJoin = "round";
        ctx.lineWidth = Math.max(4, fontSize * 0.16);
        ctx.strokeStyle = "rgba(8, 10, 15, 0.94)";
        ctx.strokeText(item.text, cursorX, y + 1, item.width);
        ctx.fillStyle = "#FFFFFF";
        ctx.fillText(item.text, cursorX, y + 1, item.width);
      }
      cursorX += item.width + spaceW;
    }
  });

  ctx.restore();
}

export function paintFaceless2D(
  ctx: CanvasRenderingContext2D,
  input: {
    width: number;
    height: number;
    plan: FacelessStoryPlan;
    timing: FacelessShotTiming;
    time: number;
    image?: HTMLImageElement | null;
  },
): void {
  const { width, height, plan, timing, time, image } = input;
  if (!(width > 0) || !(height > 0)) return;

  const span = Math.max(0.05, timing.end - timing.start);
  const p = clamp((time - timing.start) / span, 0, 1);

  ctx.save();
  ctx.fillStyle = plan.visualBible.palette.bg;
  ctx.fillRect(0, 0, width, height);

  const usableImage =
    image &&
    image.complete !== false &&
    ((typeof image.naturalWidth === "number" && image.naturalWidth > 0) ||
      (typeof image.width === "number" && image.width > 0));

  if (usableImage) {
    const inset = plan.style === "editorial_collage" ? width * 0.036 : 0;
    drawKeyframedImage(ctx, width, height, image, timing, p, inset);
  } else {
    drawPure2DFallbackArt(ctx, width, height, plan, timing, p);
  }

  drawStyleFinish(ctx, width, height, plan, time);

  if (timing.overlay) {
    drawOverlay(ctx, width, height, plan, timing.overlay, p);
  }

  if (timing.choiceCard) {
    drawChoiceCard(ctx, width, height, plan, timing.choiceCard, p);
  }

  drawCaptions(ctx, width, height, plan, timing, time);
  ctx.restore();
}
