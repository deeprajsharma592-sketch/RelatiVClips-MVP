import type {
  BrollCutaway,
  CaptionAnim,
  EditCaption,
  EditCrop,
  EditDocumentInput,
  EditFaceTrackSample,
  EditFx,
  EditGraphicEvent,
  EditGradeOverrides,
  EditHeroText,
  EditKeyframe,
  EditLayoutSegment,
  EditMatteRange,
  EditMotionDesign,
  HeroAnim,
  LayerVisibility,
  LayoutType,
  NormalizedRectTuple,
  StudioLayerVisibility,
} from "./types";

export const STAGE_W = 1080;
export const STAGE_H = 1920;

/** Platform safe margins matching composer/presets.py and backend/pipeline/render_qc.py. */
export const SAFE_TOP_PCT = 6;
export const SAFE_SIDE_PCT = 6;
export const SAFE_BOTTOM_PCT = 22;

/** Pixel safe margins at the canonical 1080x1920 canvas (Charter §4.0 fix). */
export const CAPTION_TOP_PX = Math.round((STAGE_H * SAFE_TOP_PCT) / 100); // 115
export const CAPTION_BOTTOM_PX = Math.round((STAGE_H * SAFE_BOTTOM_PCT) / 100); // 422
export const CAPTION_SIDE_PX = Math.round((STAGE_W * SAFE_SIDE_PCT) / 100); // 65

const EPS = 1e-6;

export interface PlatformSafeZonePx {
  left: number;
  right: number;
  top: number;
  bottom: number;
  width: number;
  height: number;
  bottomInset: number;
}

export interface NormalizedRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export function platformSafeZonePx(
  width = STAGE_W,
  height = STAGE_H,
): PlatformSafeZonePx {
  const safeW = Math.max(2, Math.round(width));
  const safeH = Math.max(2, Math.round(height));
  const left = Math.round((safeW * SAFE_SIDE_PCT) / 100);
  const right = Math.round((safeW * (100 - SAFE_SIDE_PCT)) / 100);
  const top = Math.round((safeH * SAFE_TOP_PCT) / 100);
  const bottom = Math.round((safeH * (100 - SAFE_BOTTOM_PCT)) / 100);
  return {
    left,
    right,
    top,
    bottom,
    width: Math.max(1, right - left),
    height: Math.max(1, bottom - top),
    bottomInset: safeH - bottom,
  };
}

export function platformSafeAreaRect(
  width = STAGE_W,
  height = STAGE_H,
): NormalizedRect {
  const zone = platformSafeZonePx(width, height);
  return {
    x: zone.left / width,
    y: zone.top / height,
    w: zone.width / width,
    h: zone.height / height,
  };
}

export interface CropRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PanelSpec {
  slot: number;
  x: number;
  y: number;
  width: number;
  height: number;
  cropTrack: number;
  mode: "crop" | "contain" | "cover-blur";
  fullFrame?: boolean;
}

export interface PanelStyle {
  left: number;
  top: number;
  width: number;
  height: number;
  objectFit: "cover" | "contain";
  filter?: string;
  opacity?: number;
}

export interface CaptionStyle {
  id: string;
  name: string;
  fontFamily: string;
  fontWeight: number;
  fontSize: number;
  uppercase: boolean;
  color: string;
  emphasisColor: string;
  stroke: string;
  textShadow: string;
}

export const CAPTION_STYLES: Record<string, CaptionStyle> = {
  p1: {
    id: "p1",
    name: "Punchy Kinetic",
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 900,
    fontSize: 90,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#FFE600",
    stroke: "8px #000000",
    textShadow: "0 6px 0 rgba(0,0,0,.38)",
  },
  p2: {
    id: "p2",
    name: "Hero Depth",
    fontFamily: '"Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 900,
    fontSize: 78,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#4FD1C5",
    stroke: "4px #000000",
    textShadow: "0 6px 24px rgba(0,0,0,.55)",
  },
  p3: {
    id: "p3",
    name: "Editorial Callout",
    fontFamily: '"Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    fontSize: 66,
    uppercase: false,
    color: "#FAF8F3",
    emphasisColor: "#E7B84B",
    stroke: "0px transparent",
    textShadow: "0 4px 0 rgba(0,0,0,.55), 0 12px 26px rgba(0,0,0,.62)",
  },
  hormozi: {
    id: "hormozi",
    name: "Hormozi",
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 900,
    fontSize: 92,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#FFE600",
    stroke: "8px #000000",
    textShadow: "0 6px 0 rgba(0,0,0,.35)",
  },
  clean: {
    id: "clean",
    name: "Clean",
    fontFamily: '"Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 900,
    fontSize: 72,
    uppercase: true,
    color: "#F5F5F5",
    emphasisColor: "#FFE45E",
    stroke: "0px transparent",
    textShadow: "0 6px 0 rgba(0,0,0,.55), 0 14px 30px rgba(0,0,0,.65)",
  },
  karaoke: {
    id: "karaoke",
    name: "Karaoke",
    fontFamily: '"Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, sans-serif',
    fontWeight: 900,
    fontSize: 78,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#4FD1C5",
    stroke: "4px #000000",
    textShadow: "0 0 18px rgba(79,209,197,.35)",
  },
};

export interface HeroStyleConfig {
  fontFamily: string;
  fontWeight: number;
  maxFontSize: number;
  uppercase: boolean;
  fill: string[];
  outline: string;
  outlineWidth: number;
  glow: string;
  inDur: number;
  exitDur: number;
  parallaxPx: number;
  subjectShadow: string;
}

export const HERO_STYLE_DEFAULTS: Record<string, HeroStyleConfig> = {
  p1: {
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    maxFontSize: 360,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#000000",
    outlineWidth: 0,
    glow: "0 10px 36px rgba(0,0,0,.42)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
  },
  p2: {
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    maxFontSize: 380,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#4FD1C5", "#FF4D6D"],
    outline: "#080808",
    outlineWidth: 2,
    glow: "0 10px 42px rgba(0,0,0,.48)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 10,
    subjectShadow: "0 18px 36px rgba(0,0,0,.32)",
  },
  p3: {
    fontFamily: '"Inter", "Noto Sans Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    maxFontSize: 320,
    uppercase: false,
    fill: ["#E7B84B", "#F5F5F5", "#4FD1C5", "#FFFFFF"],
    outline: "#080808",
    outlineWidth: 1,
    glow: "0 8px 30px rgba(0,0,0,.40)",
    inDur: 0.28,
    exitDur: 0.16,
    parallaxPx: 6,
    subjectShadow: "0 14px 28px rgba(0,0,0,.28)",
  },
  "text-behind": {
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    maxFontSize: 380,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#080808",
    outlineWidth: 2,
    glow: "0 10px 42px rgba(0,0,0,.48)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
  },
  hormozi: {
    fontFamily: '"Montserrat", "Inter", "Noto Sans Devanagari", system-ui, sans-serif',
    fontWeight: 800,
    maxFontSize: 360,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#000000",
    outlineWidth: 0,
    glow: "0 10px 36px rgba(0,0,0,.42)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
  },
};

export function clamp(val: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, val));
}

export function easeOutCubic(p: number): number {
  const t = clamp(p, 0, 1);
  return 1 - Math.pow(1 - t, 3);
}

export function easeOutBack(p: number, overshoot = 1.4): number {
  const t = clamp(p, 0, 1);
  const c1 = overshoot;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

export function interpolateCrop(keyframes: EditKeyframe[], t: number): CropRect | null {
  if (!keyframes.length) return null;
  if (keyframes.length === 1 || t <= keyframes[0].t) {
    const first = keyframes[0];
    return { x: first.x, y: first.y, w: first.w, h: first.h };
  }
  const last = keyframes[keyframes.length - 1];
  if (t >= last.t) return { x: last.x, y: last.y, w: last.w, h: last.h };
  for (let i = 1; i < keyframes.length; i += 1) {
    const prev = keyframes[i - 1];
    const next = keyframes[i];
    if (t <= next.t) {
      const span = next.t - prev.t;
      const ratio = span <= 0 ? 0 : (t - prev.t) / span;
      return {
        x: prev.x + (next.x - prev.x) * ratio,
        y: prev.y + (next.y - prev.y) * ratio,
        w: prev.w + (next.w - prev.w) * ratio,
        h: prev.h + (next.h - prev.h) * ratio,
      };
    }
  }
  return { x: last.x, y: last.y, w: last.w, h: last.h };
}

export function cropForTrack(
  crop: EditCrop | undefined,
  t: number,
  segment?: EditLayoutSegment,
): CropRect {
  if (crop && crop.keyframes.length > 0) {
    return interpolateCrop(crop.keyframes, t) as CropRect;
  }
  if (segment && segment.crops[0]) {
    const fallback = interpolateCrop(segment.crops[0].keyframes, t);
    if (fallback) return fallback;
  }
  return { x: 0, y: 0, w: 1, h: 1 };
}

export function activeSegmentIndex(doc: EditDocumentInput, t: number): number {
  const segments = doc.layout_segments || [];
  if (segments.length === 0) return -1;
  const clamped = Math.max(0, t);
  for (let i = 0; i < segments.length; i += 1) {
    const segment = segments[i];
    if (clamped >= segment.t0 && clamped < segment.t1) return i;
  }
  return clamped < segments[0].t0 ? 0 : segments.length - 1;
}

export function activeSegment(doc: EditDocumentInput, t: number): EditLayoutSegment | null {
  const idx = activeSegmentIndex(doc, t);
  return idx < 0 ? null : doc.layout_segments[idx];
}

export function activeFaceSample(
  doc: EditDocumentInput,
  t: number,
): EditFaceTrackSample | null {
  const tracks = doc.face_tracks;
  if (!Array.isArray(tracks) || tracks.length === 0) return null;
  for (const sample of tracks) {
    if (t >= sample.t0 - 1e-4 && t < sample.t1 + 1e-4) return sample;
  }
  return null;
}

export function panelsForSegment(
  segment: EditLayoutSegment | null,
  stageW = STAGE_W,
  stageH = STAGE_H,
): PanelSpec[] {
  if (!segment) {
    return [{ slot: 0, x: 0, y: 0, width: stageW, height: stageH, cropTrack: 0, mode: "contain" }];
  }
  const type: LayoutType = segment.type;
  if (type === "stack_n") {
    const count = Math.min(9, segment.crops.length);
    const columns = count <= 6 ? 2 : 3;
    const rows = Math.max(1, Math.ceil(count / columns));
    const sceneH = segment.scene ? Math.round(stageH * (segment.scene.height_frac ?? 0.3164)) : 0;
    const offset = segment.scene?.position === "bottom" ? 0 : sceneH;
    const panels: PanelSpec[] = [];
    for (let row = 0; row < rows; row += 1) {
      const cols = Math.max(1, Math.min(columns, count - (rows - row - 1) * columns));
      const y = offset + Math.floor(((stageH - sceneH) * row) / rows);
      const bottom = offset + Math.floor(((stageH - sceneH) * (row + 1)) / rows);
      for (let col = 0; col < cols; col += 1) {
        panels.push({
          slot: panels.length,
          x: (col * stageW) / cols,
          y,
          width: stageW / cols,
          height: bottom - y,
          cropTrack: panels.length,
          mode: "crop",
        });
      }
    }
    if (sceneH) {
      panels.push({
        slot: count,
        x: 0,
        y: offset ? 0 : stageH - sceneH,
        width: stageW,
        height: sceneH,
        cropTrack: 0,
        mode: "contain",
        fullFrame: true,
      });
    }
    return panels;
  }
  if (type === "stack_2") {
    return [
      { slot: 0, x: 0, y: 0, width: stageW, height: stageH / 2, cropTrack: 0, mode: "crop" },
      { slot: 1, x: 0, y: stageH / 2, width: stageW, height: stageH / 2, cropTrack: 1, mode: "crop" },
    ];
  }
  if (type === "facecam_stack") {
    if (segment.crops.length >= 2) {
      const pipW = Math.round(stageW * (300 / STAGE_W));
      const pipH = Math.round(stageH * (340 / STAGE_H));
      const pipBottom = Math.round(stageH * (400 / STAGE_H));
      const pipRight = Math.round(stageW * (360 / STAGE_W));
      return [
        { slot: 0, x: 0, y: 0, width: stageW, height: stageH - Math.round(stageH * (440 / STAGE_H)), cropTrack: 0, mode: "crop" },
        {
          slot: 1,
          x: stageW - pipRight,
          y: stageH - pipBottom,
          width: pipW,
          height: pipH,
          cropTrack: 1,
          mode: "crop",
        },
      ];
    }
    const facecamTop = segment.scene?.position === "bottom";
    const sceneH = Math.round(stageH * (segment.scene?.height_frac ?? 0.5));
    return [
      {
        slot: 0,
        x: 0,
        y: facecamTop ? stageH - sceneH : 0,
        width: stageW,
        height: sceneH,
        cropTrack: 0,
        mode: "contain",
        fullFrame: true,
      },
      {
        slot: 1,
        x: 0,
        y: facecamTop ? 0 : sceneH,
        width: stageW,
        height: stageH - sceneH,
        cropTrack: 0,
        mode: "crop",
      },
    ];
  }
  if (type === "blur_fit") {
    return [
      { slot: 2, x: 0, y: 0, width: stageW, height: stageH, cropTrack: 0, mode: "cover-blur" },
      { slot: 0, x: 0, y: 0, width: stageW, height: stageH, cropTrack: 0, mode: "contain" },
    ];
  }
  return [{ slot: 0, x: 0, y: 0, width: stageW, height: stageH, cropTrack: 0, mode: "crop" }];
}

export function panelCropStyle(panel: PanelSpec, crop: CropRect): PanelStyle {
  if (panel.mode === "contain") {
    return {
      left: 0,
      top: 0,
      width: panel.width,
      height: panel.height,
      objectFit: "contain",
    };
  }
  if (panel.mode === "cover-blur") {
    return {
      left: 0,
      top: 0,
      width: panel.width,
      height: panel.height,
      objectFit: "cover",
      filter: "blur(32px) brightness(0.55) saturate(0.9)",
      opacity: 0.9,
    };
  }
  const w = Math.max(0.001, crop.w);
  const h = Math.max(0.001, crop.h);
  return {
    left: -crop.x * (panel.width / w),
    top: -crop.y * (panel.height / h),
    width: panel.width / w,
    height: panel.height / h,
    objectFit: "cover",
  };
}

export function gradeFilter(grade?: Partial<EditGradeOverrides> | null): string | undefined {
  if (!grade) return undefined;
  const pickFactor = (primary: unknown, legacy: unknown, min: number, max: number): number | undefined => {
    const raw = primary !== undefined && primary !== null ? primary : legacy;
    if (raw === undefined || raw === null) return undefined;
    const parsed = typeof raw === "number" ? raw : Number(raw);
    if (!Number.isFinite(parsed)) return undefined;
    return Math.round(clamp(parsed, min, max) * 1000) / 1000;
  };
  const b = pickFactor(grade.brightness, grade.css_brightness, 0.2, 2.5);
  const c = pickFactor(grade.contrast, grade.css_contrast, 0.2, 2.5);
  const s = pickFactor(grade.saturate, grade.css_saturate, 0, 3);
  if (b === undefined && c === undefined && s === undefined) return undefined;
  return `brightness(${b ?? 1}) contrast(${c ?? 1}) saturate(${s ?? 1})`;
}

export function gradeFilterForMotionDesign(design?: EditMotionDesign | null): string | undefined {
  if (!design?.grade) return undefined;
  return gradeFilter({
    brightness: design.grade.brightness,
    contrast: design.grade.contrast,
    saturate: design.grade.saturate,
  });
}

export function gradeFilterForDocument(doc?: Pick<EditDocumentInput, "meta"> | null): string | undefined {
  const overrides = doc?.meta?.style_overrides;
  return gradeFilter(overrides?.grade) ?? gradeFilterForMotionDesign(overrides?.motion_design);
}

export function captionStyleFor(group: EditCaption | null, projectStyleId?: string): CaptionStyle {
  const id = group?.style || projectStyleId || "clean";
  return CAPTION_STYLES[id] || CAPTION_STYLES.clean;
}

export interface ComputedCaptionBox {
  px: { left: number; top: number; width: number; height: number };
  normalized: NormalizedRectTuple;
  fontSize: number;
  lineCount: number;
  clampedForSafeArea: boolean;
  shiftedForMouth: boolean;
}

function rectsOverlapNorm(
  a: NormalizedRect,
  b: NormalizedRect,
): boolean {
  return (
    a.x < b.x + b.w - EPS &&
    b.x < a.x + a.w - EPS &&
    a.y < b.y + b.h - EPS &&
    b.y < a.y + a.h - EPS
  );
}

/**
 * Deterministic caption bounding-box solver that keeps the ENTIRE caption box
 * (padding, stroke, active-word scale) inside the composer platform safe zone
 * (6% top/sides, 22% bottom) and clear of any active mouth box.
 */
export function computeCaptionBox(
  caption: EditCaption,
  style: CaptionStyle,
  width = STAGE_W,
  height = STAGE_H,
  options?: { mouthBox?: NormalizedRectTuple | null; paddingPx?: number },
): ComputedCaptionBox {
  const safeZone = platformSafeZonePx(width, height);
  const scaleRatio = Math.min(width / STAGE_W, height / STAGE_H);
  const baseScale = height < width ? clamp(scaleRatio * 0.72, 0.45, 0.85) : clamp(scaleRatio, 0.5, 1.5);
  let fontSize = Math.round(style.fontSize * baseScale);

  const strokePx = (() => {
    const match = /([0-9.]+)px/.exec(style.stroke || "");
    return match ? Number(match[1]) * baseScale : 0;
  })();

  const padX = caption.pill_bg ? Math.round(26 * baseScale) : Math.round(10 * baseScale);
  const padY = caption.pill_bg ? Math.round(14 * baseScale) : Math.round(6 * baseScale);
  const gapX = Math.round(18 * baseScale);
  const gapY = Math.round(10 * baseScale);
  const extraPad = options?.paddingPx ?? 0;

  const words = (caption.words || []).map((word) => {
    const label = style.uppercase ? word.w.toUpperCase() : word.w;
    return Array.from(label).length;
  });

  const maxBoxWidth = Math.max(120, safeZone.width - extraPad * 2);
  const maxBoxHeight = Math.max(60, safeZone.height - extraPad * 2);

  const measureLines = (size: number): { lineCount: number; maxLineW: number; boxH: number } => {
    const charWidth = size * 0.61 * 1.08; // conservative width incl. 1.08x active word
    let lines = 1;
    let curW = 0;
    let maxLineW = 0;
    const innerMax = Math.max(80, maxBoxWidth - padX * 2 - strokePx * 2);
    for (const len of words) {
      const wordW = Math.max(size * 0.4, len * charWidth) + strokePx * 1.4;
      if (curW === 0) {
        curW = Math.min(wordW, innerMax);
      } else if (curW + gapX + wordW <= innerMax) {
        curW += gapX + wordW;
      } else {
        maxLineW = Math.max(maxLineW, curW);
        lines += 1;
        curW = Math.min(wordW, innerMax);
      }
    }
    maxLineW = Math.max(maxLineW, curW);
    const lineH = size * 1.08 * 1.08 + strokePx * 2;
    const boxH = lines * lineH + Math.max(0, lines - 1) * gapY + padY * 2 + extraPad * 2;
    return { lineCount: lines, maxLineW, boxH };
  };

  let measured = measureLines(fontSize);
  let clampedForSafeArea = false;
  while ((measured.boxH > maxBoxHeight || measured.lineCount > 3) && fontSize > Math.round(28 * baseScale)) {
    fontSize -= 2;
    measured = measureLines(fontSize);
    clampedForSafeArea = true;
  }

  const boxWidth = Math.min(
    safeZone.width,
    Math.ceil(measured.maxLineW + padX * 2 + strokePx * 2 + extraPad * 2),
  );
  const boxHeight = Math.min(safeZone.height, Math.ceil(measured.boxH));
  const left = Math.max(safeZone.left, Math.round(safeZone.left + (safeZone.width - boxWidth) / 2));

  // Default position sits cleanly above the platform bottom UI inset (422px at 1920h).
  let top =
    caption.y_pct !== undefined
      ? Math.round((caption.y_pct / 100) * height - boxHeight / 2)
      : safeZone.bottom - boxHeight;

  if (top < safeZone.top) {
    top = safeZone.top;
    clampedForSafeArea = true;
  }
  if (top + boxHeight > safeZone.bottom) {
    top = Math.max(safeZone.top, safeZone.bottom - boxHeight);
    clampedForSafeArea = true;
  }

  let shiftedForMouth = false;
  if (options?.mouthBox) {
    const [mx, my, mw, mh] = options.mouthBox;
    const margin = 0.015;
    const paddedMouth: NormalizedRect = {
      x: mx - margin,
      y: my - margin,
      w: mw + margin * 2,
      h: mh + margin * 2,
    };
    const currentNorm: NormalizedRect = {
      x: left / width,
      y: top / height,
      w: boxWidth / width,
      h: boxHeight / height,
    };
    if (rectsOverlapNorm(currentNorm, paddedMouth)) {
      const belowTop = Math.ceil((paddedMouth.y + paddedMouth.h) * height);
      const aboveTop = Math.floor(paddedMouth.y * height) - boxHeight;
      if (belowTop + boxHeight <= safeZone.bottom) {
        top = belowTop;
        shiftedForMouth = true;
      } else if (aboveTop >= safeZone.top) {
        top = aboveTop;
        shiftedForMouth = true;
      }
    }
  }

  // Final safety clamp guarantees box stays inside platform safe area.
  top = Math.max(safeZone.top, Math.min(safeZone.bottom - boxHeight, top));

  return {
    px: { left, top, width: boxWidth, height: boxHeight },
    normalized: [
      left / width,
      top / height,
      boxWidth / width,
      boxHeight / height,
    ],
    fontSize,
    lineCount: measured.lineCount,
    clampedForSafeArea,
    shiftedForMouth,
  };
}

export function heroStyleFor(styleId?: string): HeroStyleConfig {
  return HERO_STYLE_DEFAULTS[styleId || ""] || HERO_STYLE_DEFAULTS.hormozi;
}

export function heroFontSizePx(
  word: string,
  widthPct: number,
  maxFontSize = 360,
  stageW = STAGE_W,
): number {
  return Math.min(
    maxFontSize,
    Math.floor((stageW * widthPct) / 100 / Math.max(1, Array.from(word).length * 0.62)),
  );
}

export function resolveMatteUrl(
  matte: EditMatteRange,
  matteUrls?: Record<string, string>,
): string | null {
  if (!matteUrls) return null;
  const candidates = [matte.cutout_path, matte.proxy_path, matte.content_hash];
  for (const key of candidates) {
    if (!key) continue;
    const url = matteUrls[key];
    if (typeof url === "string" && url.trim().length > 0) return url.trim();
  }
  return null;
}

/**
 * Charter §3.3 whole-span matte coverage gate: returns the sorted contiguous
 * sequence of enabled, QC-accepted matte ranges whose union covers the ENTIRE
 * interval [t0, t1] with no gap (mirroring Python `matte_covering`). Returns
 * `[]` if any instant is uncovered or inputs are malformed.
 */
export function matteCoveringRanges(
  doc: EditDocumentInput,
  t0: number,
  t1: number,
): EditMatteRange[] {
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0 + EPS) {
    return [];
  }
  const tol = 1e-4;
  const candidates = (doc.matte_ranges || [])
    .filter(
      (range) =>
        range.enabled === true &&
        range.qc?.accepted === true &&
        Number.isFinite(range.t0) &&
        Number.isFinite(range.t1) &&
        range.t1 > range.t0 &&
        Math.min(t1, range.t1) > Math.max(t0, range.t0) + tol,
    )
    .slice()
    .sort((a, b) => a.t0 - b.t0 || a.t1 - b.t1);

  if (candidates.length === 0) return [];
  let cursor = t0;
  const used: EditMatteRange[] = [];
  for (const range of candidates) {
    const start = Math.max(t0, range.t0);
    const end = Math.min(t1, range.t1);
    if (start > cursor + tol) {
      return [];
    }
    if (end > cursor) {
      used.push(range);
      cursor = end;
    }
    if (cursor >= t1 - tol) {
      return used;
    }
  }
  return cursor >= t1 - tol ? used : [];
}

/**
 * Single-range convenience wrapper returning the first matte in the whole-span
 * contiguous covering union, or null when uncovered.
 */
export function matteCovering(
  doc: EditDocumentInput,
  t0: number,
  t1: number,
): EditMatteRange | null {
  const ranges = matteCoveringRanges(doc, t0, t1);
  return ranges.length > 0 ? ranges[0] : null;
}

export function matchingMatteForHero(doc: EditDocumentInput, hero: EditHeroText): EditMatteRange | null {
  if (hero.enabled === false) return null;
  const tol = 1 / Math.max(1, doc.fps || 30) + 0.001;
  return (
    (doc.matte_ranges || []).find(
      (range) =>
        range.enabled &&
        Boolean(range.qc?.accepted) &&
        Boolean(range.proxy_path || range.cutout_path) &&
        Math.abs(range.t0 - hero.t0) <= tol,
    ) || null
  );
}

/** Accepted, enabled matte range covering `t` (used by behind-head backdrops). */
export function activeMatteRangeForTime(
  doc: EditDocumentInput,
  t: number,
): EditMatteRange | null {
  const tol = 1 / Math.max(1, doc.fps || 30) + 0.001;
  return (
    (doc.matte_ranges || []).find(
      (range) =>
        range.enabled &&
        Boolean(range.qc?.accepted) &&
        Boolean(range.cutout_path || range.proxy_path || range.content_hash) &&
        t >= range.t0 - tol &&
        t < range.t1 + tol,
    ) || null
  );
}

export function matteSourceForRange(
  range: EditMatteRange | null | undefined,
  matteUrls?: Record<string, string>,
): string | null {
  if (!range || !matteUrls) return null;
  return (
    matteUrls[range.cutout_path || ""] ||
    matteUrls[range.proxy_path || ""] ||
    matteUrls[range.content_hash || ""] ||
    null
  );
}

export function evaluateCaptionTransform(
  anim: CaptionAnim,
  elapsed: number,
  groupDuration: number,
  lowMotion = false,
): { opacity: number; x: number; y: number; scale: number; blurPx: number } {
  const span = Math.max(0.1, groupDuration);
  const inDur = Math.min(0.32, Math.max(0.12, span * 0.4));
  const outDur = Math.min(0.14, Math.max(0.06, span * 0.2));
  const inP = clamp(elapsed / inDur, 0, 1);
  const outRemain = span - elapsed;
  const outAlpha = outRemain < outDur ? clamp(outRemain / outDur, 0, 1) : 1;
  const eased = easeOutCubic(inP);
  const opacity = Math.min(eased, outAlpha);

  if (lowMotion) {
    return { opacity, x: 0, y: 0, scale: 1, blurPx: 0 };
  }

  switch (anim) {
    case "swipe_up":
      return { opacity, x: 0, y: 48 * (1 - eased), scale: 1, blurPx: 0 };
    case "swipe_down":
      return { opacity, x: 0, y: -48 * (1 - eased), scale: 1, blurPx: 0 };
    case "swipe_left":
      return { opacity, x: 64 * (1 - eased), y: 0, scale: 1, blurPx: 0 };
    case "swipe_right":
      return { opacity, x: -64 * (1 - eased), y: 0, scale: 1, blurPx: 0 };
    case "bounce_scale":
      return { opacity, x: 0, y: 0, scale: 0.76 + 0.24 * easeOutBack(inP, 1.4), blurPx: 0 };
    case "blur_scale":
      return { opacity, x: 0, y: 0, scale: 0.88 + 0.12 * eased, blurPx: 8 * (1 - eased) };
    case "pop":
    default:
      return {
        opacity,
        x: 0,
        y: 12 * (1 - easeOutBack(inP, 1.7)),
        scale: 0.86 + 0.14 * easeOutBack(inP, 1.7),
        blurPx: 0,
      };
  }
}

export function evaluateHeroTransform(
  anim: HeroAnim,
  elapsed: number,
  span: number,
  style: HeroStyleConfig,
  lowMotion = false,
): { opacity: number; x: number; y: number; scale: number; blurPx: number } {
  const safeSpan = Math.max(0.1, span);
  const inDur = Math.min(style.inDur, safeSpan * 0.45);
  const outDur = Math.min(style.exitDur, safeSpan * 0.25);
  const inP = clamp(elapsed / Math.max(0.04, inDur), 0, 1);
  const outRemain = safeSpan - elapsed;
  const outP = outRemain < outDur ? clamp(outRemain / Math.max(0.04, outDur), 0, 1) : 1;
  const eased = easeOutCubic(inP);
  const opacity = Math.min(eased, outP);

  if (lowMotion) {
    return { opacity, x: 0, y: 0, scale: 1, blurPx: 0 };
  }

  let x = 0;
  let y = 0;
  let scale = 1;
  let inBlur = 0;
  switch (anim) {
    case "swipe_up":
      y = 64 * (1 - eased);
      break;
    case "swipe_down":
      y = -64 * (1 - eased);
      break;
    case "swipe_left":
      x = 72 * (1 - eased);
      break;
    case "swipe_right":
      x = -72 * (1 - eased);
      break;
    case "bounce_scale":
      scale = 0.7 + 0.3 * easeOutBack(inP, 2.2);
      break;
    case "blur_scale":
      scale = 0.9 + 0.1 * eased;
      inBlur = 10 * (1 - eased);
      break;
    case "slam_scale":
    default:
      scale = 1.4 - 0.4 * eased;
      inBlur = 14 * (1 - eased);
      break;
  }
  const outBlur = outP < 1 ? (anim === "slam_scale" ? 8 : 4) * (1 - outP) : 0;
  return { opacity, x, y, scale, blurPx: Math.max(inBlur, outBlur) };
}

export function heroParallaxScale(doc: EditDocumentInput, t: number, style: HeroStyleConfig): number {
  if (!style.parallaxPx) return 1;
  for (const hero of doc.hero_text || []) {
    if (!matchingMatteForHero(doc, hero)) continue;
    if (t < hero.t0 || t >= hero.t1) continue;
    const fxClash = (doc.fx || []).some((fx) => hero.t0 < fx.t + fx.dur && fx.t < hero.t1);
    if (fxClash) continue;
    const span = Math.max(0.1, hero.t1 - hero.t0);
    const progress = (t - hero.t0) / span;
    const ramp = progress < 0.85 ? progress / 0.85 : (1 - progress) / 0.15;
    return 1 + 0.022 * clamp(ramp, 0, 1);
  }
  return 1;
}

export function evaluateStageFx(
  effects: EditFx[],
  t: number,
): { scale: number; x: number; y: number; rotation: number } {
  let scale = 1;
  let x = 0;
  let y = 0;
  let rotation = 0;

  for (const fx of effects) {
    if (t < fx.t || t >= fx.t + fx.dur) continue;
    const dur = Math.max(0.08, fx.dur);
    const local = t - fx.t;
    if (fx.type === "punch_zoom") {
      const peak = 1 + clamp(fx.intensity, 0, 1) * 0.16;
      const inDur = Math.min(0.14, dur * 0.35);
      if (local <= inDur) {
        scale = Math.max(scale, 1 + (peak - 1) * easeOutCubic(local / Math.max(0.02, inDur)));
      } else {
        const outP = (local - inDur) / Math.max(0.02, dur - inDur);
        scale = Math.max(scale, peak - (peak - 1) * easeOutCubic(outP));
      }
    } else if (fx.type === "shake") {
      let seed = (fx.seed || 1) >>> 0;
      const nextRand = () => {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        return seed / 4294967295;
      };
      const steps = Math.max(2, Math.round(dur * 12));
      const stepIdx = Math.min(steps - 1, Math.floor((local / dur) * steps));
      for (let i = 0; i <= stepIdx; i += 1) {
        const falloff = Math.pow(1 - i / steps, 1.2);
        const sx = (nextRand() * 2 - 1) * fx.intensity * 34 * falloff;
        const sy = (nextRand() * 2 - 1) * fx.intensity * 26 * falloff;
        const sr = (nextRand() * 2 - 1) * 0.6 * fx.intensity * falloff;
        if (i === stepIdx) {
          x += sx;
          y += sy;
          rotation += sr;
        }
      }
    }
  }
  return { scale, x, y, rotation };
}

export function lufsToGain(lufs = -16): number {
  const dbDiff = clamp(lufs, -60, 0) - -14;
  return clamp(Math.pow(10, dbDiff / 20), 0.05, 1.2);
}

export function resolveCutaways(doc: EditDocumentInput, explicit?: BrollCutaway[]): BrollCutaway[] {
  const raw = explicit ?? doc.meta?.style_overrides?.broll_cutaways;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((item) => Boolean(item && item.src && Number(item.t1) > Number(item.t0)))
    .map((item) => ({
      ...item,
      t0: Math.max(0, Number(item.t0)),
      t1: Math.min(doc.duration, Number(item.t1)),
    }))
    .filter((item) => item.t1 - item.t0 >= 0.2);
}

export function isLayerBaked(
  doc: EditDocumentInput,
  layer: keyof LayerVisibility | "broll" | "graphics" | "backdrops",
): boolean {
  const baked = doc.meta?.baked_layers;
  if (Array.isArray(baked)) {
    return baked.includes(layer);
  }
  if (baked && typeof baked === "object") {
    return Boolean((baked as Record<string, unknown>)[layer]);
  }
  return false;
}

export function effectiveLayersForDocument(
  doc: EditDocumentInput,
  layers?: Partial<LayerVisibility>,
): LayerVisibility {
  return {
    layout: (layers?.layout ?? true) && !isLayerBaked(doc, "layout"),
    captions: (layers?.captions ?? true) && !isLayerBaked(doc, "captions"),
    hero: (layers?.hero ?? true) && !isLayerBaked(doc, "hero"),
    fx: (layers?.fx ?? true) && !isLayerBaked(doc, "fx"),
    sfx: (layers?.sfx ?? true) && !isLayerBaked(doc, "sfx"),
  };
}

export function effectiveStudioLayers(
  doc: EditDocumentInput,
  layers?: Partial<LayerVisibility>,
  studioLayers?: Partial<StudioLayerVisibility>,
): StudioLayerVisibility {
  // The export caller persists the Look in the document. Explicit Player
  // controls take precedence when comparing other Looks on that same draft.
  const look = doc.meta?.style_overrides?.studio_look ?? doc.meta?.style_overrides?.look;
  const illustrated = look !== "quiet" && look !== "original";
  const base = effectiveLayersForDocument(doc, {
    layout: studioLayers?.layout ?? layers?.layout,
    captions: studioLayers?.captions ?? layers?.captions ?? (look !== "original"),
    hero: studioLayers?.hero ?? layers?.hero ?? illustrated,
    fx: studioLayers?.fx ?? layers?.fx ?? illustrated,
    sfx: studioLayers?.sfx ?? layers?.sfx ?? illustrated,
  });
  return {
    ...base,
    graphics: (studioLayers?.graphics ?? illustrated) && !isLayerBaked(doc, "graphics"),
    backdrops: (studioLayers?.backdrops ?? illustrated) && !isLayerBaked(doc, "backdrops"),
    broll: (studioLayers?.broll ?? illustrated) && !isLayerBaked(doc, "broll"),
  };
}

/** Adapt the director's approved windows for both Player and CLI without changing the signed document. */
export function documentGraphics(doc: EditDocumentInput): EditGraphicEvent[] {
  if (doc.graphics?.length) return doc.graphics;
  const overrides = doc.meta?.style_overrides;
  const graphics: EditGraphicEvent[] = [];
  for (const kind of ["overlay", "backdrop"] as const) {
    // A directed cue list supersedes heuristic callouts, including an intentional empty list.
    if (kind === "overlay" && Array.isArray(overrides?.graphics)) continue;
    const entries = kind === "overlay" ? overrides?.director_overlays : overrides?.director_backdrops;
    if (!Array.isArray(entries)) continue;
    entries.forEach((item, index) => {
      if (!item || item.enabled === false || !Number.isFinite(item.t0) || !Number.isFinite(item.t1)
        || item.t0 < 0 || item.t1 <= item.t0 || item.t1 > doc.duration) return;
      const text = typeof item.text === "string" ? item.text.trim() : "";
      const spec = item.spec_id || (item.kind === "hook_title" ? "gfx_hook_card"
        : item.kind === "stat_callout" ? "gfx_kinetic_stat"
        : item.kind === "beat_callout" ? "gfx_callout_arrow" : null);
      if (typeof spec !== "string" || !spec) return;
      const slots: Record<string, string> = {};
      for (const [key, value] of Object.entries(item.slots || {})) {
        if (typeof value === "string") slots[key] = value;
      }
      if (text) {
        const slot = spec === "gfx_hook_card" ? "headline" : spec === "gfx_kinetic_stat" ? "value"
          : spec === "gfx_quote_card" ? "quote" : spec === "gfx_list_reveal" ? "item_1"
          : spec === "gfx_chapter_card" || spec === "gfx_end_card" ? "title" : "label";
        slots[slot] ??= text;
        if (spec === "gfx_kinetic_stat" && typeof item.subtext === "string") slots.label ??= item.subtext;
      }
      if (kind === "overlay" && !Object.keys(slots).length) return;
      graphics.push({
        id: `director-${kind}-${index}`, spec_id: spec, kind, slots,
        t0: item.t0, t1: item.t1,
        anchor_override: item.anchor === "top" || item.anchor === "bottom" ? item.anchor : undefined,
      });
    });
  }
  return graphicsAtDensity(doc, graphics, overrides?.motion_density);
}

export function graphicsAtDensity(
  nextDoc: EditDocumentInput,
  graphics: EditGraphicEvent[],
  density: unknown,
): EditGraphicEvent[] {
  const lockedSceneIds = new Set(
    (nextDoc.scenes || []).filter((s) => s.locked).map((s) => s.id),
  );
  const rawOverrides = nextDoc.meta?.style_overrides as Record<string, unknown> | undefined;
  const lockedIds = new Set<string>(
    Array.isArray(rawOverrides?.locks) ? rawOverrides.locks.map(String) : [],
  );

  const isLocked = (g: NonNullable<EditDocumentInput["graphics"]>[number]) =>
    Boolean(g.locked) || lockedIds.has(g.id) || (g.scene_id ? lockedSceneIds.has(g.scene_id) || lockedIds.has(g.scene_id) : false);

  const maxPriority = density === "minimal" ? 0 : density === "balanced" ? 1 : 99;
  return graphics.map((graphic) => {
    if (isLocked(graphic)) return graphic;
    if (density === "minimal") {
      // Minimal keeps only explicitly priority-0 or locked items; drops decorative overlays & backdrops.
      const keep = graphic.density_priority === 0;
      return { ...graphic, enabled: keep ? graphic.enabled !== false : false };
    }
    if (density === "balanced") {
      const priority =
        typeof graphic.density_priority === "number"
          ? graphic.density_priority
          : graphic.spec_id === "gfx_progress_bar" || graphic.spec_id === "gfx_callout_arrow"
            ? 2
            : 1;
      return { ...graphic, enabled: priority <= maxPriority ? graphic.enabled !== false : false };
    }
    return { ...graphic, enabled: graphic.enabled !== false };
  });
}
