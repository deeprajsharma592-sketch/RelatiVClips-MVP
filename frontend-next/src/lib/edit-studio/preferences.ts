import { graphicsAtDensity } from "./renderer/edit-math";
/**
 * Wave 4 (S4) content-free saved Look reuse, density pruning, brand accent
 * helpers, and browser-scoped Look preset persistence (isolated inside
 * `edit-studio/` so Edit never touches Clips storage).
 */

import { applyLookToProps } from "./renderer/fixture-adapter";
import type { EditDocumentInput, EditLookId, RelatiVEditProps } from "./renderer/types";

export type MotionDensityLevel = "minimal" | "balanced" | "illustrated";

export interface BrandAccentOption {
  id: string;
  label: string;
  hex: string;
}

export const BRAND_ACCENT_OPTIONS: readonly BrandAccentOption[] = [
  { id: "cobalt", label: "RelatiV Cobalt", hex: "#2546D8" },
  { id: "ink", label: "Ink", hex: "#141519" },
  { id: "terracotta", label: "Terracotta", hex: "#B84A27" },
  { id: "forest", label: "Forest", hex: "#1D6B52" },
] as const;

export interface SavedLookSnapshot {
  id: string;
  name: string;
  lookVersion: string;
  lookId: EditLookId;
  style: string;
  density: MotionDensityLevel;
  brandAccent: string;
  captionAnim: string;
  captionYPct: number | null;
  sfxVolume: number;
  sfxMuted: boolean;
  lowMotionExport: boolean;
  createdAt: string;
}

const STORAGE_KEY = "relativ:edit-studio:saved-looks:v1";

export function isValidHexAccent(raw: string): boolean {
  return /^#[0-9a-fA-F]{6}$/.test(raw.trim());
}

/**
 * Extract strictly content-free Look parameters (mirrors
 * `backend/services/edit_preferences.py::build_look_snapshot`).
 * Never copies transcript words, numbers, source paths, clip IDs, or asset IDs.
 */
export function buildLookSnapshot(
  props: RelatiVEditProps,
  options: {
    name: string;
    lookId: EditLookId;
    density: MotionDensityLevel;
    brandAccent: string;
    sfxVolume: number;
    sfxMuted: boolean;
    lowMotionExport: boolean;
    lookVersion?: string;
    id?: string;
  },
): SavedLookSnapshot {
  const firstCap = props.doc.captions?.[0];
  const safeAccent = isValidHexAccent(options.brandAccent) ? options.brandAccent.trim().toUpperCase() : "#2546D8";
  const safeVolume = Math.max(0, Math.min(1, Number.isFinite(options.sfxVolume) ? options.sfxVolume : 1));
  const cleanName = options.name.trim().slice(0, 64) || "Saved Look";

  return {
    id: options.id || `look_${Date.now().toString(36)}`,
    name: cleanName,
    lookVersion: options.lookVersion || "1.0.0",
    lookId: options.lookId,
    style: String(props.styleId || props.doc.style || "p1"),
    density: options.density,
    brandAccent: safeAccent,
    captionAnim: String(firstCap?.anim || "pop"),
    captionYPct: typeof firstCap?.y_pct === "number" ? firstCap.y_pct : null,
    sfxVolume: Math.round(safeVolume * 100) / 100,
    sfxMuted: Boolean(options.sfxMuted),
    lowMotionExport: Boolean(options.lowMotionExport),
    createdAt: new Date().toISOString(),
  };
}

/**
 * Apply density pruning: keeps captions, timing, factual words, and locked
 * scenes/graphics intact while dropping lowest-priority decorative graphics first.
 */
export function applyDensityLevel(
  doc: EditDocumentInput,
  density: MotionDensityLevel,
): EditDocumentInput {
  const nextDoc: EditDocumentInput = JSON.parse(JSON.stringify(doc));
  nextDoc.graphics = graphicsAtDensity(nextDoc, nextDoc.graphics || [], density);
  nextDoc.meta = {
    ...(nextDoc.meta || {}),
    style_overrides: {
      ...(nextDoc.meta?.style_overrides || {}),
      motion_density: density,
    },
  };
  return nextDoc;
}

/**
 * Apply a saved Look snapshot onto a new upload/document without changing its
 * spoken words, numeric claims, source path, or asset IDs.
 */
export function applyLookSnapshotToProps(
  props: RelatiVEditProps,
  snapshot: SavedLookSnapshot,
): {
  props: RelatiVEditProps;
  lookId: EditLookId;
  density: MotionDensityLevel;
  brandAccent: string;
  sfxVolume: number;
  sfxMuted: boolean;
  lowMotionExport: boolean;
} {
  const prunedDoc = applyDensityLevel(props.doc, snapshot.density);
  const captions = (prunedDoc.captions || []).map((cap) => ({
    ...cap,
    anim: (cap.anim || snapshot.captionAnim || "pop") as typeof cap.anim,
    ...(snapshot.captionYPct !== null && cap.y_pct === undefined
      ? { y_pct: snapshot.captionYPct }
      : {}),
  }));
  const updatedProps = applyLookToProps(
    {
      ...props,
      brandAccent: snapshot.brandAccent,
      sfxVolume: snapshot.sfxVolume,
      sfxMuted: snapshot.sfxMuted,
      lowMotion: snapshot.lowMotionExport,
      doc: {
        ...prunedDoc,
        style: prunedDoc.style || snapshot.style,
        captions,
      },
    },
    snapshot.lookId,
  );
  return {
    props: updatedProps,
    lookId: snapshot.lookId,
    density: snapshot.density,
    brandAccent: snapshot.brandAccent,
    sfxVolume: snapshot.sfxVolume,
    sfxMuted: snapshot.sfxMuted,
    lowMotionExport: snapshot.lowMotionExport,
  };
}

export function loadSavedLooks(): SavedLookSnapshot[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as SavedLookSnapshot[]) : [];
  } catch {
    return [];
  }
}

export function saveLookPreset(snapshot: SavedLookSnapshot): SavedLookSnapshot[] {
  const existing = loadSavedLooks().filter((item) => item.id !== snapshot.id);
  const next = [snapshot, ...existing].slice(0, 12);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Quota errors leave in-memory list intact.
    }
  }
  return next;
}

export function deleteSavedLook(id: string): SavedLookSnapshot[] {
  const next = loadSavedLooks().filter((item) => item.id !== id);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage failures.
    }
  }
  return next;
}
