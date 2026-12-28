import { matteCoveringRanges, platformSafeAreaRect, resolveMatteUrl } from "../../edit-math";
import type {
  EditDocumentInput,
  EditGraphicEvent,
  EditMatteRange,
  NormalizedRectTuple,
} from "../../types";
import { BACKDROPS, backdropById, type BackdropSpec } from "../backdrops";
import { CATALOG, graphicById } from "../catalog";
import { validatePlacement } from "../resolve";
import type { CanvasRect, GraphicSpec } from "../types";

/** Exhaustive list of overlay IDs supported by OverlayGraphicLayer. */
export const RENDERABLE_OVERLAY_IDS: readonly string[] = CATALOG.map((spec) => spec.id);

/** Exhaustive list of backdrop IDs supported by BackdropGraphicLayer. */
export const RENDERABLE_BACKDROP_IDS: readonly string[] = BACKDROPS.map((spec) => spec.id);

function toCanvasRect(tuple: NormalizedRectTuple | null | undefined): CanvasRect | null {
  if (!tuple) return null;
  return { x: tuple[0], y: tuple[1], w: tuple[2], h: tuple[3] };
}

export function resolveOverlayPlacement(
  graphic: EditGraphicEvent,
  stageW: number,
  stageH: number,
  faceBox: NormalizedRectTuple | null,
  mouthBox: NormalizedRectTuple | null,
): { spec: GraphicSpec; box: CanvasRect; anchor: "top" | "center" | "bottom" } | null {
  const spec = graphicById(graphic.spec_id);
  if (!spec || graphic.enabled === false) return null;

  const safeArea = platformSafeAreaRect(stageW, stageH);
  const fRect = toCanvasRect(faceBox);
  const mRect = toCanvasRect(mouthBox);

  // Honor explicit anchor override ONLY if it passes safe-area + mouth-box validation.
  if (graphic.anchor_override) {
    const overriddenSpec: GraphicSpec = {
      ...spec,
      placement: {
        ...spec.placement,
        anchor: graphic.anchor_override,
        alternates: [spec.placement.anchor, ...spec.placement.alternates].filter(
          (a, idx, arr) => a !== graphic.anchor_override && arr.indexOf(a) === idx,
        ),
      },
    };
    const verdict = validatePlacement(overriddenSpec, fRect, safeArea, {
      mouthBox: mRect ?? undefined,
    });
    if (verdict.ok && verdict.box && verdict.anchor) {
      return { spec, box: verdict.box, anchor: verdict.anchor };
    }
    return null;
  }

  const verdict = validatePlacement(spec, fRect, safeArea, {
    mouthBox: mRect ?? undefined,
  });
  if (!verdict.ok || !verdict.box || !verdict.anchor) return null;
  return { spec, box: verdict.box, anchor: verdict.anchor };
}

export interface ResolvedBackdropGate {
  spec: BackdropSpec;
  matte: EditMatteRange;
  mattes: EditMatteRange[];
  matteUrl: string;
  matteUrls: string[];
}

export interface BackdropFrameCheckInput {
  frames: [number, number];
  accepted: readonly (readonly [number, number])[];
  faces: number;
  hand: boolean;
}

/**
 * Pure frame-span gate mirroring `tests/fixtures/relativ-edit/cases.json`
 * (`backdrop.cases`): requires gap-free union over half-open [f0, f1),
 * strictly 1 tracked face, and no hand occlusion.
 */
export function isBackdropFrameAllowed(input: BackdropFrameCheckInput): boolean {
  const [f0, f1] = input.frames;
  if (!Number.isFinite(f0) || !Number.isFinite(f1) || f1 <= f0) return false;
  if (input.faces !== 1 || input.hand === true) return false;

  const sorted = input.accepted
    .filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b) && b > a)
    .slice()
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]);

  if (sorted.length === 0) return false;
  let cursor = f0;
  for (const [start, end] of sorted) {
    const clippedStart = Math.max(f0, start);
    const clippedEnd = Math.min(f1, end);
    if (clippedEnd <= clippedStart) continue;
    if (clippedStart > cursor) return false;
    if (clippedEnd > cursor) cursor = clippedEnd;
    if (cursor >= f1) return true;
  }
  return cursor >= f1;
}

function concurrentFaceCountOverSpan(
  doc: EditDocumentInput,
  t0: number,
  t1: number,
): number {
  const metaCount = doc.meta?.face_count;
  const overlappingTrackIds = new Set<number>();
  for (const sample of doc.face_tracks || []) {
    if (sample.t1 > t0 + 1e-4 && sample.t0 < t1 - 1e-4) {
      overlappingTrackIds.add(sample.track_id);
    }
  }
  const trackedCount = overlappingTrackIds.size;
  return Math.max(typeof metaCount === "number" ? metaCount : 0, trackedCount);
}

/**
 * Charter §3.1 / §3.3 hard gate: a backdrop may ONLY render when enabled,
 * QC-accepted matte ranges form a gap-free cover across the ENTIRE graphic
 * span, playable alpha cutout URLs exist for every covering range, face count
 * is not > 1, and no hand occlusion is flagged.
 */
export function resolveBackdropGate(
  graphic: EditGraphicEvent,
  doc: EditDocumentInput,
  matteUrls?: Record<string, string>,
): ResolvedBackdropGate | null {
  if (graphic.enabled === false) return null;
  const spec = backdropById(graphic.spec_id);
  if (!spec) return null;
  if (doc.meta?.hand_occlusion === true) return null;
  if (concurrentFaceCountOverSpan(doc, graphic.t0, graphic.t1) > 1) return null;

  const mattes = matteCoveringRanges(doc, graphic.t0, graphic.t1);
  if (mattes.length === 0) return null;

  const urls: string[] = [];
  for (const matte of mattes) {
    if (matte.qc?.hand_occlusion === true) return null;
    if (typeof matte.qc?.face_count === "number" && matte.qc.face_count !== 1) return null;
    const url = resolveMatteUrl(matte, matteUrls);
    if (!url) return null;
    urls.push(url);
  }
  return { spec, matte: mattes[0], mattes, matteUrl: urls[0], matteUrls: urls };
}
