import type { EditDocumentInput, EditGraphicCue, EditGraphicRect } from "../types";
import { clamp, platformSafeAreaRect } from "../edit-math";
import { graphicById } from "./catalog";

const GRAPHIC_SAFE_AREA: EditGraphicRect = { x: 0.06, y: 0.1, w: 0.88, h: 0.68 };

function normaliseGraphicRect(raw: unknown, fallback: EditGraphicRect): EditGraphicRect {
  if (!raw || typeof raw !== "object") return { ...fallback };
  const value = raw as Record<string, unknown>;
  const read = (key: string, base: number) => {
    const number = Number(value[key]);
    return Number.isFinite(number) ? number : base;
  };
  const x = clamp(read("x", fallback.x), 0, 1);
  const y = clamp(read("y", fallback.y), 0, 1);
  const w = clamp(read("w", fallback.w), 0.02, 1 - x);
  const h = clamp(read("h", fallback.h), 0.02, 1 - y);
  return { x, y, w, h };
}

function graphicRectOverlapArea(a: EditGraphicRect, b: EditGraphicRect): number {
  const overlapX = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const overlapY = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return overlapX * overlapY;
}

export interface GraphicMagnifierLayout {
  box: EditGraphicRect;
  region: EditGraphicRect;
  control: EditGraphicRect | null;
  asset: string;
  avoidsControl: boolean;
  shifted: boolean;
}

export function graphicMagnifierLayout(cue: EditGraphicCue): GraphicMagnifierLayout {
  const rawBox = normaliseGraphicRect(cue.box, GRAPHIC_SAFE_AREA);
  const controlRaw = cue.control ?? cue.magnifier?.control;
  const control = controlRaw ? normaliseGraphicRect(controlRaw, { x: 0, y: 0, w: 0, h: 0 }) : null;
  const region = normaliseGraphicRect(cue.region ?? cue.magnifier?.region, {
    x: 0.1,
    y: 0.1,
    w: 0.8,
    h: 0.8,
  });
  const asset = String(
    cue.asset || cue.magnifier?.asset || cue.magnifier?.src || (cue.slots || {}).source || "",
  ).trim();
  if (!control) {
    return { box: rawBox, region, control: null, asset, avoidsControl: true, shifted: false };
  }
  if (graphicRectOverlapArea(rawBox, control) <= 1e-9) {
    return { box: rawBox, region, control, asset, avoidsControl: true, shifted: false };
  }
  const candidates: EditGraphicRect[] = [
    { ...rawBox, y: GRAPHIC_SAFE_AREA.y + 0.01 },
    { ...rawBox, y: GRAPHIC_SAFE_AREA.y + GRAPHIC_SAFE_AREA.h - rawBox.h - 0.01 },
    { ...rawBox, x: GRAPHIC_SAFE_AREA.x },
    { ...rawBox, x: GRAPHIC_SAFE_AREA.x + GRAPHIC_SAFE_AREA.w - rawBox.w },
  ];
  let best = candidates[0];
  let bestOverlap = graphicRectOverlapArea(best, control);
  for (const candidate of candidates.slice(1)) {
    const overlap = graphicRectOverlapArea(candidate, control);
    if (overlap < bestOverlap - 1e-9) {
      best = candidate;
      bestOverlap = overlap;
    }
  }
  return {
    box: best,
    region,
    control,
    asset,
    avoidsControl: bestOverlap <= 1e-9,
    shifted: true,
  };
}

// One placement decision for preview, export and the measurement sidecar.
// Clamp authored positions to platform margins, then reject a mouth collision
// anywhere in the cue, even if the speaker moves after the first frame.
export function resolvedCues(doc: EditDocumentInput, reject?: (cue: EditGraphicCue, reason: string) => void): EditGraphicCue[] {
  const overrides = doc.meta?.style_overrides;
  if (!Array.isArray(overrides?.graphics)) return [];
  const safe = platformSafeAreaRect(...(doc.size || [1080, 1920] as const));
  const seen = new Set<string>();
  return overrides.graphics.flatMap(cue => {
    if (!cue || !cue.id || seen.has(cue.id)) return [];
    seen.add(cue.id);
    const fail = (reason: string) => { reject?.(cue, reason); return []; };
    if (!graphicById(cue.spec_id) || !cue.slots || !Number.isFinite(cue.t0) ||
        !Number.isFinite(cue.t1) || cue.t0 < 0 || cue.t1 <= cue.t0 || cue.t1 > doc.duration) {
      return fail("invalid_catalog_cue");
    }
    const density = overrides.motion_density;
    if (density === "minimal" || (density === "balanced" &&
      ["gfx_progress_bar", "gfx_callout_arrow"].includes(cue.spec_id))) return [];
    const lens = cue.spec_id === "gfx_screen_magnifier" ? graphicMagnifierLayout(cue) : null;
    const raw = lens?.box ?? cue.box;
    if (!raw || ![raw.x, raw.y, raw.w, raw.h].every(Number.isFinite) ||
        raw.w <= 0 || raw.h <= 0 || raw.w > safe.w + 0.001 || raw.h > safe.h + 0.001) {
      return fail("invalid_graphic_box");
    }
    const w = Math.min(raw.w, safe.w);
    const h = Math.min(raw.h, safe.h);
    const box = {x: clamp(raw.x, safe.x, safe.x + safe.w - w), y: clamp(raw.y, safe.y, safe.y + safe.h - h), w, h};
    if (lens?.control && graphicRectOverlapArea(box, lens.control) > 1e-9) return fail("control_overlap");
    if (doc.face_tracks?.some(f => {
      if (!f.mouth_box || f.t1 <= cue.t0 || f.t0 >= cue.t1) return false;
      const [x, y, w, h] = f.mouth_box;
      return graphicRectOverlapArea(box, {x, y, w, h}) > 1e-9;
    })) return fail("mouth_overlap");
    return [{...cue, box}];
  });
}
