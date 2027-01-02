"use client";

/**
 * Deterministic, phone-legible TSX preview for `concept_diagram` mock-UI variants:
 *   - `state_rollback`: 2-state illustrative Broken [Roll back] -> Works card
 *     with moving cursor click, press dip, ripple, and confirmation state.
 *   - `setting_dialog`: Magnified single-setting control dialog (`toggle`,
 *     `segmented`, or `button`) over a quiet wireframe context sheet.
 *
 * Geometry, colors, contrast rules, and interaction timings mirror
 * `backend/pipeline/unified_edit/mock_ui.py` 1:1 on the 1080x1920 SVG viewBox.
 */

import React from "react";
import {
  DEFAULT_UNIFIED_PALETTE,
  clamp01,
  easeOutCubic,
  resolveConceptHeader,
  resolvePaletteColor,
  resolveSurfaceColors,
  type UnifiedPaletteLike,
} from "@/lib/unified-preview-math";
import {
  buildPreviewFontStack,
  fitTextBlock,
  type PreviewFontRole,
} from "@/lib/unified-typography";

export const MOCK_UI_DIAGRAM_KINDS = [
  "state_rollback",
  "setting_dialog",
] as const;

export type MockUiDiagramKind = (typeof MOCK_UI_DIAGRAM_KINDS)[number];
export type MockControlKind = "toggle" | "segmented" | "button";

export function isMockUiDiagramKind(value: unknown): value is MockUiDiagramKind {
  const key = String(value ?? "").trim().toLowerCase();
  return key === "state_rollback" || key === "setting_dialog";
}

const BASE_W = 1080;
const BASE_H = 1920;

const BROKEN_FG = "#991B1B";
const BROKEN_BG = "#FEE2E2";
const BROKEN_BORDER = "#DC2626";
const WORKS_FG = "#166534";
const WORKS_BG = "#DCFCE7";
const WORKS_BORDER = "#15803D";
const MUTED_SLATE = "#475569";
const TOGGLE_OFF_TRACK = "#475569";
const WHITE = "#FFFFFF";
const DARK_INK = "#141519";

const ROLLBACK_CARD_W = 912;
const ROLLBACK_CARD_H = 620;
const DIALOG_CARD_W = 928;
const DIALOG_CARD_H = 560;
const CHROME_H = 84;
const DEFAULT_DIAGRAM_Y_NORM = 0.565;

const CURSOR_POLYGON = "0,0 0,68 16,52 28,80 39,75 27,48 49,47";

function easeInOutCubic(x: number): number {
  const t = clamp01(x);
  return t < 0.5 ? 4 * t * t * t : 1 - ((-2 * t + 2) ** 3) / 2;
}

function parseHexRgb(hex: string): [number, number, number] {
  const clean = hex.trim().replace(/^#/, "");
  if (clean.length !== 6) return [20, 21, 25];
  const r = Number.parseInt(clean.slice(0, 2), 16);
  const g = Number.parseInt(clean.slice(2, 4), 16);
  const b = Number.parseInt(clean.slice(4, 6), 16);
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) {
    return [20, 21, 25];
  }
  return [r, g, b];
}

function rgbToHex(r: number, g: number, b: number): string {
  const byte = (v: number) =>
    Math.max(0, Math.min(255, Math.round(v)))
      .toString(16)
      .padStart(2, "0")
      .toUpperCase();
  return `#${byte(r)}${byte(g)}${byte(b)}`;
}

function mixHex(hexA: string, hexB: string, t: number): string {
  const w = clamp01(t);
  const a = parseHexRgb(hexA);
  const b = parseHexRgb(hexB);
  return rgbToHex(
    a[0] + (b[0] - a[0]) * w,
    a[1] + (b[1] - a[1]) * w,
    a[2] + (b[2] - a[2]) * w,
  );
}

function linearChannel(val: number): number {
  const c = val / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hexColor: string): number {
  const [r, g, b] = parseHexRgb(hexColor);
  return (
    0.2126 * linearChannel(r) +
    0.7152 * linearChannel(g) +
    0.0722 * linearChannel(b)
  );
}

export function contrastRatio(hexA: string, hexB: string): number {
  const la = relativeLuminance(hexA);
  const lb = relativeLuminance(hexB);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function pickReadableText(
  bgHex: string,
  darkHex = DARK_INK,
  lightHex = WHITE,
): string {
  return contrastRatio(bgHex, darkHex) >= contrastRatio(bgHex, lightHex)
    ? darkHex
    : lightHex;
}

export interface MockPalette {
  surfaceBg: string;
  cardBg: string;
  chromeBg: string;
  cardBorder: string;
  hairline: string;
  ink: string;
  mutedInk: string;
  badgeBg: string;
  badgeFg: string;
  badgeBorder: string;
  buttonBg: string;
  buttonFg: string;
  buttonBorder: string;
  buttonPressedBg: string;
  rippleColor: string;
  skeletonBg: string;
  skeletonBar: string;
  skeletonBorder: string;
}

export function resolveMockPalette(
  surfaceKey: string | undefined,
  palette?: Partial<UnifiedPaletteLike> | null,
  accentOverride?: string,
): MockPalette {
  const pal = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const surface = resolveSurfaceColors(surfaceKey, pal);
  const accent = accentOverride || surface.accent;

  const cardBg =
    (surfaceKey ?? "primary").trim().toLowerCase() === "paper"
      ? WHITE
      : pal.paper;
  const ink = pal.ink;
  const mutedInk =
    contrastRatio(cardBg, MUTED_SLATE) >= 4.5 ? MUTED_SLATE : ink;
  const chromeBg = mixHex(cardBg, ink, 0.045);
  const hairline = mixHex(cardBg, ink, 0.16);
  const cardBorder = mixHex(cardBg, ink, 0.3);

  const badgeBg = mixHex(cardBg, ink, 0.09);
  const badgeFg = pickReadableText(badgeBg, ink, WHITE);
  const badgeBorder = mixHex(cardBg, ink, 0.28);

  const buttonBg =
    contrastRatio(cardBg, accent) >= 1.25 ? accent : pal.primary;
  const buttonFg = pickReadableText(buttonBg, ink, WHITE);
  const buttonBorder =
    relativeLuminance(buttonBg) > 0.45 ? ink : mixHex(buttonBg, ink, 0.28);
  const buttonPressedBg = mixHex(buttonBg, ink, 0.18);

  const rippleColor =
    contrastRatio(cardBg, accent) >= 2.0 ? accent : pal.primary;

  const skTint = relativeLuminance(surface.bg) < 0.35 ? WHITE : ink;
  const skeletonBg = mixHex(surface.bg, skTint, 0.1);
  const skeletonBar = mixHex(skeletonBg, skTint, 0.2);
  const skeletonBorder = mixHex(skeletonBg, skTint, 0.28);

  return {
    surfaceBg: surface.bg,
    cardBg,
    chromeBg,
    cardBorder,
    hairline,
    ink,
    mutedInk,
    badgeBg,
    badgeFg,
    badgeBorder,
    buttonBg,
    buttonFg,
    buttonBorder,
    buttonPressedBg,
    rippleColor,
    skeletonBg,
    skeletonBar,
    skeletonBorder,
  };
}

export interface MockTimingState {
  rel: number;
  dur: number;
  clickAt: number;
  moveStart: number;
  hoverStart: number;
  pressStart: number;
  rippleDur: number;
  transitionDur: number;
  zoomProgress: number;
  cursorProgress: number;
  parkProgress: number;
  transitionProgress: number;
  rippleProgress: number;
  rippleActive: boolean;
  isHovered: boolean;
  isPressed: boolean;
  isAfter: boolean;
}

export interface CursorState {
  x: number;
  y: number;
  scale: number;
  opacity: number;
  visible: boolean;
  pressed: boolean;
}

export function computeMockTiming(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): MockTimingState {
  const safeDur = Math.max(0.05, Number.isFinite(dur) ? dur : 0.05);
  const safeRel = Math.max(0, Number.isFinite(rel) ? rel : 0);

  const rawClick = params.click_at_rel;
  const clickAt =
    typeof rawClick === "number" && Number.isFinite(rawClick)
      ? Math.max(0, Math.min(safeDur, rawClick))
      : safeDur * 0.48;

  const moveSpan = Math.min(0.85, Math.max(0.24, safeDur * 0.32));
  const moveStart = Math.max(0, clickAt - moveSpan);
  const pressSpan = Math.min(0.12, Math.max(0.04, safeDur * 0.05));
  const pressStart = Math.max(moveStart, clickAt - pressSpan);
  const hoverSpan = Math.min(0.16, Math.max(0.06, safeDur * 0.06));
  const hoverStart = Math.max(moveStart, pressStart - hoverSpan);
  const rippleDur = Math.min(0.48, Math.max(0.2, safeDur * 0.18));
  const transitionDur = Math.min(0.28, Math.max(0.12, safeDur * 0.11));
  const zoomDur = Math.min(0.32, Math.max(0.12, safeDur * 0.14));

  const zoomProgress = easeOutCubic(safeRel / zoomDur);
  const cursorProgress =
    safeRel >= moveStart
      ? easeInOutCubic((safeRel - moveStart) / Math.max(0.05, pressStart - moveStart))
      : 0;
  const parkDur = Math.min(0.45, Math.max(0.18, safeDur * 0.18));
  const parkProgress =
    safeRel >= clickAt ? easeOutCubic((safeRel - clickAt) / parkDur) : 0;

  const isHovered = safeRel >= hoverStart && safeRel < clickAt;
  const isPressed = safeRel >= pressStart && safeRel < clickAt;
  const isAfter = safeRel >= clickAt;

  const transitionProgress = isAfter
    ? easeOutCubic((safeRel - clickAt) / transitionDur)
    : 0;
  const rippleActive = safeRel >= clickAt && safeRel < clickAt + rippleDur;
  const rippleProgress = rippleActive
    ? easeOutCubic((safeRel - clickAt) / rippleDur)
    : 0;

  return {
    rel: safeRel,
    dur: safeDur,
    clickAt,
    moveStart,
    hoverStart,
    pressStart,
    rippleDur,
    transitionDur,
    zoomProgress,
    cursorProgress,
    parkProgress,
    transitionProgress,
    rippleProgress,
    rippleActive,
    isHovered,
    isPressed,
    isAfter,
  };
}

export function computeCursorPoint(
  timing: MockTimingState,
  startXy: [number, number],
  targetXy: [number, number],
  parkXy: [number, number],
  showCursor = true,
): CursorState {
  if (!showCursor) {
    return {
      x: targetXy[0],
      y: targetXy[1],
      scale: 1,
      opacity: 0,
      visible: false,
      pressed: false,
    };
  }
  if (timing.isAfter) {
    return {
      x: targetXy[0] + (parkXy[0] - targetXy[0]) * timing.parkProgress,
      y: targetXy[1] + (parkXy[1] - targetXy[1]) * timing.parkProgress,
      scale: 0.88 + 0.12 * Math.min(1, timing.parkProgress * 2.5),
      opacity: 1 - 0.28 * timing.parkProgress,
      visible: true,
      pressed: false,
    };
  }
  const x = startXy[0] + (targetXy[0] - startXy[0]) * timing.cursorProgress;
  const y = startXy[1] + (targetXy[1] - startXy[1]) * timing.cursorProgress;
  if (timing.isPressed) {
    return {
      x,
      y: y + 3,
      scale: 0.88,
      opacity: 1,
      visible: true,
      pressed: true,
    };
  }
  return { x, y, scale: 1, opacity: 1, visible: true, pressed: false };
}

function clampYNorm(params: Record<string, unknown>): number {
  const raw = Number(params.diagram_y_norm ?? DEFAULT_DIAGRAM_Y_NORM);
  const val = Number.isFinite(raw) ? raw : DEFAULT_DIAGRAM_Y_NORM;
  return Math.max(0.38, Math.min(0.74, val));
}

function resolveBadge(params: Record<string, unknown>): string {
  if (params.illustrative === false) return "";
  if (params.badge !== undefined && params.badge !== null) {
    return String(params.badge).trim().toUpperCase();
  }
  return "ILLUSTRATIVE";
}

function resolveCursorStart(
  params: Record<string, unknown>,
  fallback: [number, number],
): [number, number] {
  const cs = params.cursor_start;
  if (
    Array.isArray(cs) &&
    cs.length === 2 &&
    typeof cs[0] === "number" &&
    typeof cs[1] === "number" &&
    Number.isFinite(cs[0]) &&
    Number.isFinite(cs[1])
  ) {
    return [cs[0] * BASE_W, cs[1] * BASE_H];
  }
  return fallback;
}

export interface StateRollbackState {
  timing: MockTimingState;
  cursor: CursorState;
  cardX: number;
  cardY: number;
  cardW: number;
  cardH: number;
  btnX: number;
  btnY: number;
  btnW: number;
  btnH: number;
  railY: number;
  iconCx: number;
  iconCy: number;
  titleY: number;
  detailY: number;
  targetXy: [number, number];
  windowTitle: string;
  badge: string;
  beforeTitle: string;
  beforeDetail: string;
  afterTitle: string;
  afterDetail: string;
  buttonLabel: string;
  clickedLabel: string;
}

export function computeStateRollbackState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): StateRollbackState {
  const timing = computeMockTiming(rel, dur, params);
  const cardW = ROLLBACK_CARD_W;
  const cardH = ROLLBACK_CARD_H;
  const cardX = (BASE_W - cardW) / 2;
  const cardY = BASE_H * clampYNorm(params) - cardH / 2;

  const btnW = 432;
  const btnH = 108;
  const btnX = cardX + (cardW - btnW) / 2;
  const btnY = cardY + 452;
  const targetXy: [number, number] = [btnX + btnW / 2 + 132, btnY + btnH / 2 + 14];
  const startXy = resolveCursorStart(params, [
    Math.min(BASE_W - 96, cardX + cardW - 58),
    cardY + cardH - 10,
  ]);
  const parkXy: [number, number] = [
    Math.min(BASE_W - 90, targetXy[0] + 92),
    Math.min(BASE_H - 150, targetXy[1] + 58),
  ];

  const cursor = computeCursorPoint(
    timing,
    startXy,
    targetXy,
    parkXy,
    params.show_cursor !== false,
  );

  return {
    timing,
    cursor,
    cardX,
    cardY,
    cardW,
    cardH,
    btnX,
    btnY,
    btnW,
    btnH,
    railY: cardY + 158,
    iconCx: cardX + 258,
    iconCy: cardY + 292,
    titleY: cardY + 292,
    detailY: cardY + 382,
    targetXy,
    windowTitle: String(params.window_title ?? "Release status"),
    badge: resolveBadge(params),
    beforeTitle: String(params.before_title ?? "Broken"),
    beforeDetail: String(params.before_detail ?? "Export failed"),
    afterTitle: String(params.after_title ?? "Works"),
    afterDetail: String(params.after_detail ?? "Restored cleanly"),
    buttonLabel: String(params.button_label ?? "Roll back"),
    clickedLabel: String(params.clicked_label ?? "Rolled back"),
  };
}

export interface SettingDialogState {
  timing: MockTimingState;
  cursor: CursorState;
  ctrl: MockControlKind;
  initialOn: boolean;
  targetOn: boolean;
  onLevel: number;
  zoomScale: number;
  cardX: number;
  cardY: number;
  cardW: number;
  cardH: number;
  toggleX: number;
  toggleY: number;
  toggleW: number;
  toggleH: number;
  segX: number;
  segY: number;
  segW: number;
  segH: number;
  btnX: number;
  btnY: number;
  btnW: number;
  btnH: number;
  footerY: number;
  targetXy: [number, number];
  dialogTitle: string;
  settingLabel: string;
  settingHint: string;
  beforeState: string;
  afterState: string;
  segmentedOptions: [string, string];
  impactNote: string;
  badge: string;
  activeTone: "success" | "accent";
}

export function computeSettingDialogState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): SettingDialogState {
  const timing = computeMockTiming(rel, dur, params);
  const rawCtrl = String(params.control_kind ?? "toggle").trim().toLowerCase();
  const ctrl: MockControlKind =
    rawCtrl === "segmented" || rawCtrl === "button" ? rawCtrl : "toggle";
  const initialOn = Boolean(params.initial_on ?? false);
  const targetOn = Boolean(params.target_on ?? true);
  const onLevel =
    (initialOn ? 1 : 0) +
    ((targetOn ? 1 : 0) - (initialOn ? 1 : 0)) * timing.transitionProgress;
  const zoomScale = 0.9 + 0.1 * timing.zoomProgress;

  const cardW = DIALOG_CARD_W;
  const cardH = DIALOG_CARD_H;
  const cardX = (BASE_W - cardW) / 2;
  const cardY = BASE_H * clampYNorm(params) - cardH / 2;

  const toggleW = 236;
  const toggleH = 112;
  const toggleX = cardX + cardW - 64 - toggleW;
  const toggleY = cardY + 218;
  const toggleCy = toggleY + toggleH / 2;

  const segW = 800;
  const segH = 108;
  const segX = cardX + (cardW - segW) / 2;
  const segY = cardY + 292;
  const segCy = segY + segH / 2;

  const btnW = 460;
  const btnH = 104;
  const btnX = cardX + (cardW - btnW) / 2;
  const btnY = cardY + 296;
  const btnCy = btnY + btnH / 2;

  let targetXy: [number, number];
  let parkXy: [number, number];
  if (ctrl === "toggle") {
    const knobOnX = toggleX + toggleW - toggleH / 2;
    const knobOffX = toggleX + toggleH / 2;
    targetXy = [targetOn ? knobOnX : knobOffX, toggleCy + 10];
    parkXy = [
      Math.min(BASE_W - 90, targetXy[0] + 24),
      Math.min(BASE_H - 150, toggleY + toggleH + 44),
    ];
  } else if (ctrl === "segmented") {
    const optCx = segX + segW * (targetOn ? 0.75 : 0.25);
    targetXy = [optCx + 68, segCy + 14];
    parkXy = [
      Math.min(BASE_W - 96, cardX + cardW - 76),
      Math.min(BASE_H - 150, cardY + cardH + 12),
    ];
  } else {
    targetXy = [btnX + btnW / 2 + 132, btnCy + 14];
    parkXy = [
      Math.min(BASE_W - 96, cardX + cardW - 76),
      Math.min(BASE_H - 150, cardY + cardH + 12),
    ];
  }

  const startXy = resolveCursorStart(params, [
    Math.min(BASE_W - 92, cardX + cardW - 40),
    Math.min(BASE_H - 180, cardY + cardH + 18),
  ]);
  const cursor = computeCursorPoint(
    timing,
    startXy,
    targetXy,
    parkXy,
    params.show_cursor !== false,
  );

  const beforeState = String(params.before_state ?? (initialOn ? "On" : "Off"));
  const afterState = String(params.after_state ?? (targetOn ? "On" : "Off"));
  const rawSeg = params.segmented_options;
  const segmentedOptions: [string, string] =
    Array.isArray(rawSeg) && rawSeg.length === 2
      ? [String(rawSeg[0]), String(rawSeg[1])]
      : [beforeState, afterState];

  return {
    timing,
    cursor,
    ctrl,
    initialOn,
    targetOn,
    onLevel,
    zoomScale,
    cardX,
    cardY,
    cardW,
    cardH,
    toggleX,
    toggleY,
    toggleW,
    toggleH,
    segX,
    segY,
    segW,
    segH,
    btnX,
    btnY,
    btnW,
    btnH,
    footerY: cardY + 476,
    targetXy,
    dialogTitle: String(params.dialog_title ?? "Setting"),
    settingLabel: String(params.setting_label ?? "Auto-retry"),
    settingHint: String(params.setting_hint ?? "Stops duplicate runs"),
    beforeState,
    afterState,
    segmentedOptions,
    impactNote: String(params.impact_note ?? ""),
    badge: resolveBadge(params),
    activeTone:
      String(params.active_tone ?? "success").trim().toLowerCase() === "accent"
        ? "accent"
        : "success",
  };
}

function fitSvgText(
  text: string,
  baseSize: number,
  maxWidth: number,
  role: PreviewFontRole,
  minSize: number,
  maxLines = 1,
) {
  const plan = fitTextBlock({
    text,
    baseSize,
    maxWidth,
    role,
    minSize,
    maxLines,
    wrap: maxLines > 1,
  });
  return {
    lines: plan.lines.length ? plan.lines : [text],
    lineWidths: plan.lineWidths,
    fontSize: plan.fontSize,
    lineHeight: plan.lineHeight,
    fontFamily: buildPreviewFontStack(role, plan.scriptProfile),
    fontWeight: role === "extrabold" ? 800 : role === "display" ? 400 : 700,
    fontStyle: role === "serif_italic" ? ("italic" as const) : ("normal" as const),
  };
}

function SvgFittedText({
  text,
  x,
  y,
  baseSize,
  maxWidth,
  fill,
  role = "sans",
  minSize = 26,
  maxLines = 1,
  anchor = "middle",
}: {
  text: string;
  x: number;
  y: number;
  baseSize: number;
  maxWidth: number;
  fill: string;
  role?: PreviewFontRole;
  minSize?: number;
  maxLines?: number;
  anchor?: "middle" | "start";
}) {
  if (!text.trim()) return null;
  const fit = fitSvgText(text, baseSize, maxWidth, role, minSize, maxLines);
  const step = fit.fontSize * fit.lineHeight;
  const topY = y - ((fit.lines.length - 1) * step) / 2;
  return (
    <text
      x={x}
      y={topY}
      textAnchor={anchor}
      dominantBaseline="central"
      fill={fill}
      fontSize={fit.fontSize}
      fontFamily={fit.fontFamily}
      fontWeight={fit.fontWeight}
      fontStyle={fit.fontStyle}
    >
      {fit.lines.map((line, idx) => (
        <tspan key={idx} x={x} dy={idx === 0 ? 0 : step}>
          {line}
        </tspan>
      ))}
    </text>
  );
}

function ArrowRightSvg({
  cx,
  cy,
  length,
  color,
}: {
  cx: number;
  cy: number;
  length: number;
  color: string;
}) {
  const half = length / 2;
  return (
    <g stroke={color} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" fill="none">
      <line x1={cx - half} y1={cy} x2={cx + half} y2={cy} />
      <polyline points={`${cx + half - 12},${cy - 12} ${cx + half},${cy} ${cx + half - 12},${cy + 12}`} />
    </g>
  );
}

function SlidersIconSvg({
  cx,
  cy,
  size,
  color,
  cardBg,
}: {
  cx: number;
  cy: number;
  size: number;
  color: string;
  cardBg: string;
}) {
  const half = size / 2;
  const rows: Array<[number, number]> = [
    [-0.32, -0.22],
    [0, 0.25],
    [0.32, -0.05],
  ];
  return (
    <g>
      {rows.map(([dy, kx], i) => {
        const yy = cy + dy * size;
        const xx = cx + kx * size;
        return (
          <g key={i}>
            <line
              x1={cx - half}
              y1={yy}
              x2={cx + half}
              y2={yy}
              stroke={color}
              strokeWidth={4}
              strokeLinecap="round"
            />
            <circle cx={xx} cy={yy} r={5} fill={cardBg} stroke={color} strokeWidth={3} />
          </g>
        );
      })}
    </g>
  );
}

function StatusBadgeSvg({
  cx,
  cy,
  radius,
  kind,
  fill,
  fg,
  border,
}: {
  cx: number;
  cy: number;
  radius: number;
  kind: "x" | "check";
  fill: string;
  fg: string;
  border: string;
}) {
  const arm = radius * 0.42;
  return (
    <g>
      <circle cx={cx} cy={cy} r={radius} fill={fill} stroke={border} strokeWidth={5} />
      {kind === "x" ? (
        <g stroke={fg} strokeWidth={9} strokeLinecap="round">
          <line x1={cx - arm} y1={cy - arm} x2={cx + arm} y2={cy + arm} />
          <line x1={cx + arm} y1={cy - arm} x2={cx - arm} y2={cy + arm} />
        </g>
      ) : (
        <polyline
          points={`${cx - radius * 0.42},${cy + radius * 0.02} ${cx - radius * 0.1},${cy + radius * 0.34} ${cx + radius * 0.44},${cy - radius * 0.3}`}
          fill="none"
          stroke={fg}
          strokeWidth={9}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
    </g>
  );
}

function CursorArrowSvg({ cursor }: { cursor: CursorState }) {
  if (!cursor.visible || cursor.opacity <= 0.01) return null;
  return (
    <g
      data-testid="mock-ui-cursor"
      transform={`translate(${cursor.x.toFixed(1)}, ${cursor.y.toFixed(1)}) scale(${cursor.scale.toFixed(3)})`}
      opacity={cursor.opacity}
    >
      <polygon points={CURSOR_POLYGON} fill="rgba(5,8,16,0.38)" transform="translate(3, 6)" />
      <polygon
        points={CURSOR_POLYGON}
        fill="#12141A"
        stroke="#FFFFFF"
        strokeWidth={5}
        strokeLinejoin="round"
      />
    </g>
  );
}

function RippleSvg({
  center,
  progress,
  color,
}: {
  center: [number, number];
  progress: number;
  color: string;
}) {
  const p = clamp01(progress);
  if (p <= 0 || p >= 1) return null;
  const r = 26 + 108 * p;
  const strokeWidth = Math.max(2, 9 - 6.5 * p);
  return (
    <circle
      data-testid="mock-ui-ripple"
      cx={center[0]}
      cy={center[1]}
      r={r}
      fill="none"
      stroke={color}
      strokeWidth={strokeWidth}
      opacity={1 - p}
    />
  );
}

function ChromeHeaderSvg({
  clipId,
  cardX,
  cardY,
  cardW,
  title,
  badge,
  mp,
  showSliders,
}: {
  clipId: string;
  cardX: number;
  cardY: number;
  cardW: number;
  title: string;
  badge: string;
  mp: MockPalette;
  showSliders: boolean;
}) {
  const cy = cardY + CHROME_H / 2;
  const titleLeft = showSliders ? cardX + 82 : cardX + 122;
  const badgeFit = badge
    ? fitSvgText(badge, 26, 260, "sans", 20, 1)
    : null;
  const badgeTextW = badgeFit ? Math.max(80, ...badgeFit.lineWidths) : 0;
  const badgeW = badgeFit ? Math.max(148, badgeTextW + 36) : 0;
  const badgeH = 42;
  const badgeX = cardX + cardW - 28 - badgeW;
  const titleRight = badge ? badgeX - 16 : cardX + cardW - 36;
  const titleMaxW = Math.max(100, titleRight - titleLeft);

  return (
    <g clipPath={`url(#${clipId})`}>
      <rect x={cardX} y={cardY} width={cardW} height={CHROME_H} fill={mp.chromeBg} />
      <line
        x1={cardX}
        y1={cardY + CHROME_H}
        x2={cardX + cardW}
        y2={cardY + CHROME_H}
        stroke={mp.hairline}
        strokeWidth={2}
      />
      {showSliders ? (
        <SlidersIconSvg cx={cardX + 48} cy={cy} size={30} color={mp.ink} cardBg={mp.chromeBg} />
      ) : (
        <g>
          <circle cx={cardX + 42} cy={cy} r={7} fill="#EF4444" />
          <circle cx={cardX + 66} cy={cy} r={7} fill="#F59E0B" />
          <circle cx={cardX + 90} cy={cy} r={7} fill="#22C55E" />
        </g>
      )}
      <SvgFittedText
        text={title}
        x={titleLeft}
        y={cy}
        baseSize={34}
        maxWidth={titleMaxW}
        fill={mp.mutedInk}
        minSize={26}
        anchor="start"
      />
      {badge ? (
        <g data-testid="mock-ui-illustrative-badge">
          <rect
            x={badgeX}
            y={cy - badgeH / 2}
            width={badgeW}
            height={badgeH}
            rx={badgeH / 2}
            fill={mp.badgeBg}
            stroke={mp.badgeBorder}
            strokeWidth={2}
          />
          <SvgFittedText
            text={badge}
            x={badgeX + badgeW / 2}
            y={cy}
            baseSize={26}
            maxWidth={badgeW - 22}
            fill={mp.badgeFg}
            minSize={20}
          />
        </g>
      ) : null}
    </g>
  );
}

export interface MockUiPreviewProps {
  rel: number;
  dur: number;
  params: Record<string, unknown>;
  palette?: Partial<UnifiedPaletteLike> | null;
  surface?: string;
  includeSurface?: boolean;
}

export function MockUiPreview({
  rel,
  dur,
  params,
  palette,
  surface,
  includeSurface = false,
}: MockUiPreviewProps) {
  const dkind = String(params.diagram_kind ?? "state_rollback").trim().toLowerCase();
  const pal = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const surfaceKey = String(surface ?? params.surface ?? "primary");
  const surfaceColors = resolveSurfaceColors(surfaceKey, pal);
  const accentOverride = resolvePaletteColor(
    params.accent_color,
    surfaceColors.accent,
    pal,
  );
  const mp = resolveMockPalette(surfaceKey, pal, accentOverride);
  const header = includeSurface ? resolveConceptHeader(rel, params) : null;
  const uid = React.useId().replace(/[^a-zA-Z0-9_-]/g, "");

  if (dkind === "setting_dialog") {
    const st = computeSettingDialogState(rel, dur, params);
    const clipId = `rv-dlg-clip-${uid}`;
    const shadowId = `rv-dlg-shadow-${uid}`;
    const onTrackCol = st.activeTone === "success" ? WORKS_BORDER : mp.buttonBg;
    const borderCol = mixHex(mp.cardBorder, onTrackCol, st.onLevel * 0.6);
    const cx = st.cardX + st.cardW / 2;
    const cy = st.cardY + st.cardH / 2;
    const skX = st.cardX + 36;
    const skY = st.cardY - 82;
    const skW = st.cardW - 72;
    const skH = st.cardH + 164;

    const knobPad = 12;
    const knobD = st.toggleH - knobPad * 2;
    const kx =
      st.toggleX + knobPad + (st.toggleW - knobPad * 2 - knobD) * st.onLevel;
    const ky = st.toggleY + knobPad;
    const pressStretch = st.timing.isPressed ? 8 : 0;
    const knobX0 = kx - (st.onLevel > 0.5 ? pressStretch : 0);
    const knobW = knobD + pressStretch;

    const thumbPad = 8;
    const thumbW = st.segW / 2 - thumbPad * 1.5;
    const thumbX =
      st.segX + thumbPad + (st.segW / 2 - thumbPad * 0.5) * st.onLevel;

    const chipW = st.impactNote ? 186 : 224;
    const chipH = 56;
    const arrowSpan = st.impactNote ? 150 : 172;
    const arrowCx = st.impactNote ? st.cardX + 180 + arrowSpan : cx;
    const leftCx = st.impactNote ? st.cardX + 180 : arrowCx - arrowSpan;
    const rightCx = arrowCx + arrowSpan;

    const bBg = st.timing.isAfter
      ? mp.chromeBg
      : st.initialOn
        ? WORKS_BG
        : BROKEN_BG;
    const bFg = st.timing.isAfter
      ? mp.mutedInk
      : st.initialOn
        ? WORKS_FG
        : BROKEN_FG;
    const bBd = st.timing.isAfter
      ? mp.hairline
      : st.initialOn
        ? WORKS_BORDER
        : BROKEN_BORDER;

    const aToneBg = st.targetOn ? WORKS_BG : BROKEN_BG;
    const aToneFg = st.targetOn ? WORKS_FG : BROKEN_FG;
    const aToneBd = st.targetOn ? WORKS_BORDER : BROKEN_BORDER;
    const aBg = mixHex(mp.chromeBg, aToneBg, st.timing.transitionProgress);
    const aFg = mixHex(mp.mutedInk, aToneFg, st.timing.transitionProgress);
    const aBd = mixHex(mp.hairline, aToneBd, st.timing.transitionProgress);

    const ariaLabel = `Illustrative setting dialog for ${st.settingLabel}: ${
      st.timing.isAfter ? st.afterState : st.beforeState
    }`;

    return (
      <svg
        viewBox={`0 0 ${BASE_W} ${BASE_H}`}
        width="100%"
        height="100%"
        role="img"
        aria-label={ariaLabel}
        data-testid="mock-ui-setting-dialog"
        data-mock-state={st.timing.isAfter ? "after" : "before"}
        style={{ display: "block" }}
      >
        <defs>
          <clipPath id={clipId}>
            <rect x={st.cardX} y={st.cardY} width={st.cardW} height={st.cardH} rx={38} />
          </clipPath>
          <filter id={shadowId} x="-15%" y="-15%" width="130%" height="140%">
            <feDropShadow dx="0" dy="16" stdDeviation="18" floodColor="#060A14" floodOpacity="0.38" />
          </filter>
        </defs>

        {includeSurface ? (
          <>
            <rect width={BASE_W} height={BASE_H} fill={mp.surfaceBg} />
            {header?.kicker ? (
              <SvgFittedText
                text={header.kicker}
                x={BASE_W * 0.49}
                y={BASE_H * Number(params.kicker_y_norm ?? 0.205)}
                baseSize={50}
                maxWidth={BASE_W * 0.8}
                fill={surfaceColors.text}
                minSize={32}
              />
            ) : null}
            {header?.hero ? (
              <SvgFittedText
                text={header.hero}
                x={BASE_W * 0.49}
                y={BASE_H * Number(params.hero_y_norm ?? 0.29)}
                baseSize={Number(params.hero_size ?? 168)}
                maxWidth={BASE_W * 0.82}
                fill={surfaceColors.text}
                role="serif_italic"
                minSize={64}
              />
            ) : null}
          </>
        ) : null}

        {/* Quiet wireframe parent settings sheet to signal magnification */}
        <g opacity={0.62}>
          <rect
            x={skX}
            y={skY}
            width={skW}
            height={skH}
            rx={32}
            fill={mp.skeletonBg}
            stroke={mp.skeletonBorder}
            strokeWidth={2}
          />
          <rect x={skX + 36} y={skY + 28} width={skW * 0.44 - 36} height={24} rx={12} fill={mp.skeletonBar} />
          <rect x={skX + skW - 134} y={skY + 24} width={98} height={32} rx={16} fill={mp.skeletonBar} />
          <rect x={skX + 36} y={skY + skH - 54} width={skW * 0.44 - 36} height={24} rx={12} fill={mp.skeletonBar} />
          <rect x={skX + skW - 134} y={skY + skH - 58} width={98} height={32} rx={16} fill={mp.skeletonBar} />
        </g>

        <g transform={`translate(${cx}, ${cy}) scale(${st.zoomScale.toFixed(4)}) translate(${-cx}, ${-cy})`}>
          <rect
            x={st.cardX}
            y={st.cardY}
            width={st.cardW}
            height={st.cardH}
            rx={38}
            fill={mp.cardBg}
            filter={`url(#${shadowId})`}
          />
          <ChromeHeaderSvg
            clipId={clipId}
            cardX={st.cardX}
            cardY={st.cardY}
            cardW={st.cardW}
            title={st.dialogTitle}
            badge={st.badge}
            mp={mp}
            showSliders
          />
          <rect
            x={st.cardX}
            y={st.cardY}
            width={st.cardW}
            height={st.cardH}
            rx={38}
            fill="none"
            stroke={borderCol}
            strokeWidth={5}
          />

          {st.ctrl === "toggle" ? (
            <g>
              <SvgFittedText
                text={st.settingLabel}
                x={st.cardX + 54}
                y={st.cardY + 240}
                baseSize={58}
                maxWidth={st.toggleX - (st.cardX + 54) - 34}
                fill={mp.ink}
                role="extrabold"
                minSize={38}
                anchor="start"
              />
              {st.settingHint ? (
                <SvgFittedText
                  text={st.settingHint}
                  x={st.cardX + 54}
                  y={st.cardY + 318}
                  baseSize={36}
                  maxWidth={st.toggleX - (st.cardX + 54) - 34}
                  fill={mp.mutedInk}
                  minSize={28}
                  maxLines={2}
                  anchor="start"
                />
              ) : null}
              {st.timing.isHovered || st.timing.isPressed ? (
                <rect
                  x={st.toggleX - 9}
                  y={st.toggleY - 9}
                  width={st.toggleW + 18}
                  height={st.toggleH + 18}
                  rx={st.toggleH / 2 + 9}
                  fill="none"
                  stroke={mp.rippleColor}
                  strokeWidth={5}
                  opacity={0.76}
                />
              ) : null}
              <rect
                x={st.toggleX}
                y={st.toggleY}
                width={st.toggleW}
                height={st.toggleH}
                rx={st.toggleH / 2}
                fill={mixHex(TOGGLE_OFF_TRACK, onTrackCol, st.onLevel)}
                stroke={mixHex(mp.ink, onTrackCol, st.onLevel)}
                strokeWidth={3}
              />
              <rect x={knobX0} y={ky + 3} width={knobW} height={knobD} rx={knobD / 2} fill="rgba(10,12,18,0.24)" />
              <rect x={knobX0} y={ky} width={knobW} height={knobD} rx={knobD / 2} fill="#FFFFFF" />
            </g>
          ) : st.ctrl === "segmented" ? (
            <g>
              <SvgFittedText
                text={st.settingLabel}
                x={cx}
                y={st.cardY + 170}
                baseSize={56}
                maxWidth={st.cardW - 96}
                fill={mp.ink}
                role="extrabold"
                minSize={38}
              />
              {st.settingHint ? (
                <SvgFittedText
                  text={st.settingHint}
                  x={cx}
                  y={st.cardY + 236}
                  baseSize={36}
                  maxWidth={st.cardW - 96}
                  fill={mp.mutedInk}
                  minSize={28}
                />
              ) : null}
              <rect
                x={st.segX}
                y={st.segY}
                width={st.segW}
                height={st.segH}
                rx={24}
                fill={mp.chromeBg}
                stroke={mp.cardBorder}
                strokeWidth={3}
              />
              <rect
                x={thumbX}
                y={st.segY + thumbPad}
                width={thumbW}
                height={st.segH - thumbPad * 2}
                rx={18}
                fill={mp.buttonBg}
                stroke={mp.buttonBorder}
                strokeWidth={3}
              />
              {st.segmentedOptions.map((opt, idx) => {
                const activeW = idx === 1 ? st.onLevel : 1 - st.onLevel;
                return (
                  <SvgFittedText
                    key={idx}
                    text={opt}
                    x={st.segX + st.segW * (idx === 0 ? 0.25 : 0.75)}
                    y={st.segY + st.segH / 2}
                    baseSize={40}
                    maxWidth={st.segW / 2 - 44}
                    fill={activeW >= 0.5 ? mp.buttonFg : mp.ink}
                    minSize={28}
                  />
                );
              })}
            </g>
          ) : (
            <g>
              <SvgFittedText
                text={st.settingLabel}
                x={cx}
                y={st.cardY + 170}
                baseSize={56}
                maxWidth={st.cardW - 96}
                fill={mp.ink}
                role="extrabold"
                minSize={38}
              />
              {st.settingHint ? (
                <SvgFittedText
                  text={st.settingHint}
                  x={cx}
                  y={st.cardY + 236}
                  baseSize={36}
                  maxWidth={st.cardW - 96}
                  fill={mp.mutedInk}
                  minSize={28}
                />
              ) : null}
              <g
                transform={`translate(${st.btnX + st.btnW / 2}, ${
                  st.btnY + st.btnH / 2 + (st.timing.isPressed ? 4 : 0)
                }) scale(${st.timing.isPressed ? 0.96 : 1}) translate(${-(st.btnX + st.btnW / 2)}, ${-(
                  st.btnY + st.btnH / 2
                )})`}
              >
                <rect
                  x={st.btnX}
                  y={st.btnY}
                  width={st.btnW}
                  height={st.btnH}
                  rx={24}
                  fill={
                    st.timing.isAfter
                      ? WORKS_BG
                      : st.timing.isPressed
                        ? mp.buttonPressedBg
                        : mp.buttonBg
                  }
                  stroke={st.timing.isAfter ? WORKS_BORDER : mp.buttonBorder}
                  strokeWidth={4}
                />
                <SvgFittedText
                  text={st.timing.isAfter ? st.afterState : st.beforeState}
                  x={st.btnX + st.btnW / 2}
                  y={st.btnY + st.btnH / 2}
                  baseSize={42}
                  maxWidth={st.btnW - 44}
                  fill={st.timing.isAfter ? WORKS_FG : mp.buttonFg}
                  minSize={30}
                />
              </g>
            </g>
          )}

          {/* Before -> After footer */}
          <line
            x1={st.cardX + 48}
            y1={st.cardY + 414}
            x2={st.cardX + st.cardW - 48}
            y2={st.cardY + 414}
            stroke={mp.hairline}
            strokeWidth={2}
          />
          <rect
            x={leftCx - chipW / 2}
            y={st.footerY - chipH / 2}
            width={chipW}
            height={chipH}
            rx={chipH / 2}
            fill={bBg}
            stroke={bBd}
            strokeWidth={3}
          />
          <SvgFittedText
            text={st.beforeState}
            x={leftCx}
            y={st.footerY}
            baseSize={34}
            maxWidth={chipW - 28}
            fill={bFg}
            minSize={26}
          />
          <ArrowRightSvg
            cx={arrowCx}
            cy={st.footerY}
            length={52}
            color={
              st.timing.isAfter && (st.timing.isAfter ? st.targetOn : st.initialOn)
                ? WORKS_BORDER
                : st.timing.isAfter
                  ? mp.ink
                  : mp.mutedInk
            }
          />
          <rect
            x={rightCx - chipW / 2}
            y={st.footerY - chipH / 2}
            width={chipW}
            height={chipH}
            rx={chipH / 2}
            fill={aBg}
            stroke={aBd}
            strokeWidth={3}
          />
          <SvgFittedText
            text={st.afterState}
            x={rightCx}
            y={st.footerY}
            baseSize={34}
            maxWidth={chipW - 28}
            fill={aFg}
            minSize={26}
          />
          {st.impactNote ? (
            <SvgFittedText
              text={st.impactNote}
              x={rightCx + chipW / 2 + 26 + Math.max(120, st.cardX + st.cardW - 48 - (rightCx + chipW / 2 + 26)) / 2}
              y={st.footerY}
              baseSize={32}
              maxWidth={Math.max(120, st.cardX + st.cardW - 48 - (rightCx + chipW / 2 + 26))}
              fill={mp.mutedInk}
              minSize={24}
            />
          ) : null}
        </g>

        {st.timing.rippleActive ? (
          <RippleSvg center={st.targetXy} progress={st.timing.rippleProgress} color={mp.rippleColor} />
        ) : null}
        <CursorArrowSvg cursor={st.cursor} />
      </svg>
    );
  }

  // Default: state_rollback (Broken [Roll back] -> Works)
  const st = computeStateRollbackState(rel, dur, params);
  const clipId = `rv-rb-clip-${uid}`;
  const shadowId = `rv-rb-shadow-${uid}`;
  const p = st.timing.transitionProgress;
  const cx = st.cardX + st.cardW / 2;
  const pillW = 278;
  const pillH = 68;
  const arrowGap = 104;
  const leftPillX = cx - arrowGap / 2 - pillW;
  const rightPillX = cx + arrowGap / 2;
  const btnCx = st.btnX + st.btnW / 2;
  const btnCy = st.btnY + st.btnH / 2;
  const panelW = st.cardW - 48;
  const badgeR = 48;
  const lockupGap = 28;
  const lockupMaxTitleW = panelW - (badgeR * 2 + lockupGap + 96);
  const beforeFit = fitSvgText(st.beforeTitle, 76, lockupMaxTitleW, "extrabold", 48, 1);
  const afterFit = fitSvgText(st.afterTitle, 76, lockupMaxTitleW, "extrabold", 48, 1);
  const beforeGroupW = badgeR * 2 + lockupGap + Math.max(120, ...beforeFit.lineWidths);
  const afterGroupW = badgeR * 2 + lockupGap + Math.max(120, ...afterFit.lineWidths);
  const beforeGroupX0 = cx - beforeGroupW / 2;
  const afterGroupX0 = cx - afterGroupW / 2;
  const outAlpha = p <= 0.001 ? 1 : p < 0.42 ? 1 - p / 0.42 : 0;
  const outLiftY = p < 0.42 ? -10 * (p / 0.42) : 0;
  const inAlpha = p >= 0.999 ? 1 : p >= 0.42 ? clamp01((p - 0.42) / 0.58) : 0;
  const inSlideY = p >= 0.42 && p < 0.999 ? 14 * (1 - inAlpha) : 0;
  const ariaLabel = `Illustrative rollback diagram: ${
    st.timing.isAfter ? st.afterTitle : st.beforeTitle
  } (${st.beforeTitle} to ${st.afterTitle})`;

  return (
    <svg
      viewBox={`0 0 ${BASE_W} ${BASE_H}`}
      width="100%"
      height="100%"
      role="img"
      aria-label={ariaLabel}
      data-testid="mock-ui-state-rollback"
      data-mock-state={st.timing.isAfter ? "after" : "before"}
      style={{ display: "block" }}
    >
      <defs>
        <clipPath id={clipId}>
          <rect x={st.cardX} y={st.cardY} width={st.cardW} height={st.cardH} rx={36} />
        </clipPath>
        <filter id={shadowId} x="-15%" y="-15%" width="130%" height="140%">
          <feDropShadow dx="0" dy="16" stdDeviation="18" floodColor="#060A14" floodOpacity="0.34" />
        </filter>
      </defs>

      {includeSurface ? (
        <>
          <rect width={BASE_W} height={BASE_H} fill={mp.surfaceBg} />
          {header?.kicker ? (
            <SvgFittedText
              text={header.kicker}
              x={BASE_W * 0.49}
              y={BASE_H * Number(params.kicker_y_norm ?? 0.205)}
              baseSize={50}
              maxWidth={BASE_W * 0.8}
              fill={surfaceColors.text}
              minSize={32}
            />
          ) : null}
          {header?.hero ? (
            <SvgFittedText
              text={header.hero}
              x={BASE_W * 0.49}
              y={BASE_H * Number(params.hero_y_norm ?? 0.29)}
              baseSize={Number(params.hero_size ?? 148)}
              maxWidth={BASE_W * 0.82}
              fill={surfaceColors.text}
              role="serif_italic"
              minSize={64}
            />
          ) : null}
        </>
      ) : null}

      <rect
        x={st.cardX}
        y={st.cardY}
        width={st.cardW}
        height={st.cardH}
        rx={36}
        fill={mp.cardBg}
        filter={`url(#${shadowId})`}
      />
      <ChromeHeaderSvg
        clipId={clipId}
        cardX={st.cardX}
        cardY={st.cardY}
        cardW={st.cardW}
        title={st.windowTitle}
        badge={st.badge}
        mp={mp}
        showSliders={false}
      />
      <rect
        x={st.cardX}
        y={st.cardY}
        width={st.cardW}
        height={st.cardH}
        rx={36}
        fill="none"
        stroke={mixHex(mp.cardBorder, WORKS_BORDER, p * 0.55)}
        strokeWidth={4}
      />

      {/* 2-state Broken -> Works header rail */}
      <rect
        x={leftPillX}
        y={st.railY - pillH / 2}
        width={pillW}
        height={pillH}
        rx={pillH / 2}
        fill={mixHex(BROKEN_BG, mp.chromeBg, p)}
        stroke={mixHex(BROKEN_BORDER, mp.hairline, p)}
        strokeWidth={4 - p * 1.5}
      />
      <SvgFittedText
        text={st.beforeTitle}
        x={leftPillX + pillW / 2}
        y={st.railY}
        baseSize={36}
        maxWidth={pillW - 40}
        fill={mixHex(BROKEN_FG, mp.mutedInk, p)}
        minSize={26}
      />
      <ArrowRightSvg cx={cx} cy={st.railY} length={58} color={mixHex(mp.mutedInk, WORKS_BORDER, p)} />
      <rect
        x={rightPillX}
        y={st.railY - pillH / 2}
        width={pillW}
        height={pillH}
        rx={pillH / 2}
        fill={mixHex(mp.chromeBg, WORKS_BG, p)}
        stroke={mixHex(mp.hairline, WORKS_BORDER, p)}
        strokeWidth={2.5 + p * 1.5}
      />
      <SvgFittedText
        text={st.afterTitle}
        x={rightPillX + pillW / 2}
        y={st.railY}
        baseSize={36}
        maxWidth={pillW - 40}
        fill={mixHex(mp.mutedInk, WORKS_FG, p)}
        minSize={26}
      />

      {/* Pre-click Broken panel (fades out cleanly before Works fades in) */}
      {outAlpha > 0.001 ? (
        <g opacity={outAlpha} transform={`translate(0, ${outLiftY.toFixed(1)})`}>
          <StatusBadgeSvg
            cx={beforeGroupX0 + badgeR}
            cy={st.iconCy}
            radius={badgeR}
            kind="x"
            fill={BROKEN_BG}
            fg={BROKEN_FG}
            border={BROKEN_BORDER}
          />
          <SvgFittedText
            text={st.beforeTitle}
            x={beforeGroupX0 + badgeR * 2 + lockupGap}
            y={st.titleY}
            baseSize={76}
            maxWidth={lockupMaxTitleW}
            fill={BROKEN_FG}
            role="extrabold"
            minSize={48}
            anchor="start"
          />
          {st.beforeDetail ? (
            <SvgFittedText
              text={st.beforeDetail}
              x={cx}
              y={st.detailY}
              baseSize={40}
              maxWidth={panelW - 64}
              fill={mp.mutedInk}
              minSize={32}
            />
          ) : null}
          <g
            transform={`translate(${btnCx}, ${btnCy + (st.timing.isPressed ? 4 : 0)}) scale(${
              st.timing.isPressed ? 0.96 : 1
            }) translate(${-btnCx}, ${-btnCy})`}
          >
            {st.timing.isHovered || st.timing.isPressed ? (
              <rect
                x={st.btnX - 8}
                y={st.btnY - 8}
                width={st.btnW + 16}
                height={st.btnH + 16}
                rx={28}
                fill="none"
                stroke={mp.rippleColor}
                strokeWidth={5}
                opacity={0.75}
              />
            ) : null}
            <rect
              x={st.btnX}
              y={st.btnY}
              width={st.btnW}
              height={st.btnH}
              rx={24}
              fill={st.timing.isPressed ? mp.buttonPressedBg : mp.buttonBg}
              stroke={mp.buttonBorder}
              strokeWidth={4}
            />
            <SvgFittedText
              text={st.buttonLabel}
              x={btnCx}
              y={btnCy}
              baseSize={44}
              maxWidth={st.btnW - 44}
              fill={mp.buttonFg}
              minSize={32}
            />
          </g>
        </g>
      ) : null}

      {/* Post-click Works panel (enters cleanly after Broken fades out) */}
      {inAlpha > 0.001 ? (
        <g opacity={inAlpha} transform={`translate(0, ${inSlideY.toFixed(1)})`}>
          <StatusBadgeSvg
            cx={afterGroupX0 + badgeR}
            cy={st.iconCy}
            radius={badgeR}
            kind="check"
            fill={WORKS_BG}
            fg={WORKS_FG}
            border={WORKS_BORDER}
          />
          <SvgFittedText
            text={st.afterTitle}
            x={afterGroupX0 + badgeR * 2 + lockupGap}
            y={st.titleY}
            baseSize={76}
            maxWidth={lockupMaxTitleW}
            fill={WORKS_FG}
            role="extrabold"
            minSize={48}
            anchor="start"
          />
          {st.afterDetail ? (
            <SvgFittedText
              text={st.afterDetail}
              x={cx}
              y={st.detailY}
              baseSize={40}
              maxWidth={panelW - 64}
              fill={mp.mutedInk}
              minSize={32}
            />
          ) : null}
          <rect
            x={st.btnX}
            y={st.btnY}
            width={st.btnW}
            height={st.btnH}
            rx={24}
            fill={WORKS_BG}
            stroke={WORKS_BORDER}
            strokeWidth={4}
          />
          <SvgFittedText
            text={st.clickedLabel}
            x={btnCx}
            y={btnCy}
            baseSize={44}
            maxWidth={st.btnW - 44}
            fill={WORKS_FG}
            minSize={32}
          />
        </g>
      ) : null}

      {st.timing.rippleActive ? (
        <RippleSvg center={st.targetXy} progress={st.timing.rippleProgress} color={mp.rippleColor} />
      ) : null}
      <CursorArrowSvg cursor={st.cursor} />
    </svg>
  );
}

export default MockUiPreview;
