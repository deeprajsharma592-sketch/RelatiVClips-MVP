import { applyLookToProps } from "./renderer/fixture-adapter";
import type { EditLookId, RelatiVEditProps } from "./renderer/types";

export interface EditLookPreset {
  id: EditLookId;
  label: string;
  summary: string;
  detail: string;
}

export const EDIT_LOOK_PRESETS: readonly EditLookPreset[] = [
  {
    id: "original",
    label: "Original",
    summary: "Untouched footage and voice.",
    detail: "No captions, graphics, or cutaways.",
  },
  {
    id: "quiet",
    label: "Quiet",
    summary: "Safe-zone editorial captions.",
    detail: "Keeps focus on the speaker without graphic overlays.",
  },
  {
    id: "illustrated",
    label: "Illustrated",
    summary: "Directed motion & reveals.",
    detail: "Word-anchored overlays, matte-gated backdrops, and cutaways.",
  },
] as const;

export interface LookComparisonSet {
  original: RelatiVEditProps;
  quiet: RelatiVEditProps;
  illustrated: RelatiVEditProps;
}

export type CompareViewMode = "single" | "compare-2" | "compare-3";

/**
 * Single-audio-track invariant (SIDDHARTH.md S2): across single, 2-up, and
 * 3-up synchronized previews, strictly ONE player may carry audio.
 */
export function buildLookComparisonSet(
  baseProps: RelatiVEditProps,
  activeLook: EditLookId,
  globalMuted: boolean,
  lowMotion: boolean,
): LookComparisonSet {
  const apply = (look: EditLookId): RelatiVEditProps => {
    const next = applyLookToProps(baseProps, look);
    const isAudible = !globalMuted && look === activeLook;
    return {
      ...next,
      lowMotion,
      muted: !isAudible,
    };
  };

  return {
    original: apply("original"),
    quiet: apply("quiet"),
    illustrated: apply("illustrated"),
  };
}

export function audibleLookInMode(
  mode: CompareViewMode,
  activeLook: EditLookId,
  globalMuted: boolean,
): EditLookId | null {
  if (globalMuted) return null;
  if (mode === "single") return activeLook;
  return activeLook;
}

export function visibleLooksForMode(
  mode: CompareViewMode,
  activeLook: EditLookId,
): EditLookId[] {
  if (mode === "single") return [activeLook];
  if (mode === "compare-2") {
    return activeLook === "original" ? ["original", "illustrated"] : ["original", activeLook];
  }
  return ["original", "quiet", "illustrated"];
}

// Keep the selected Look as the representative when two monitors would be identical.
export function distinctLooks(props: RelatiVEditProps, active: EditLookId): EditLookId[] {
  const {doc} = props;
  const captions = Boolean(doc.captions?.some(c => c.words.length));
  const extra = doc.meta?.style_overrides?.graphics?.length || doc.graphics?.some(g => g.enabled !== false)
    || doc.hero_text?.some(h => h.enabled !== false) || doc.fx?.length || doc.sfx?.length
    || doc.meta?.style_overrides?.broll_cutaways?.length || props.brollCutaways?.length;
  const style = doc.meta?.style_overrides?.style || doc.style || "p1";
  const variants = {
    original: "source",
    quiet: captions ? "p3" : "source",
    illustrated: extra ? "effects" : captions ? style : "source",
  };
  const seen = new Set([variants[active]]);
  return EDIT_LOOK_PRESETS.map(p => p.id).filter(id => {
    if (id === active) return true;
    if (seen.has(variants[id])) return false;
    seen.add(variants[id]);
    return true;
  });
}

// Player instances can buffer independently. Let the audible monitor own time,
// allowing one frame for the order in which animation callbacks fire.
export function followPlayhead(
  frame: number,
  leader: EditLookId,
  visible: EditLookId[],
  players: Partial<Record<EditLookId, {getFrame(): number; seekFrame(frame: number): void} | null>>,
) {
  for (const id of visible) {
    const follower = players[id];
    if (id !== leader && follower && Math.abs(follower.getFrame() - frame) > 1) {
      follower.seekFrame(frame);
    }
  }
}
