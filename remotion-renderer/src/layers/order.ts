import {
  LAYER_BAND_RANK,
  type BuildLayerStackOptions,
  type EditDocumentV2Input,
  type LayerBand,
  type ResolvedLayer,
  type ResolvedLayerChild,
  type ResolvedTransform2D,
  type SceneNode,
  type SceneNodeKind,
  type Track,
  type TrackKind,
  type Transform2D,
} from "./types";

const EPS = 1e-6;

function finiteOr(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function normalizeTransform(transform?: Transform2D | null): ResolvedTransform2D {
  const x = clamp01(finiteOr(transform?.x, 0));
  const y = clamp01(finiteOr(transform?.y, 0));
  const rawW = finiteOr(transform?.w, 1);
  const rawH = finiteOr(transform?.h, 1);
  const w = Math.min(1, Math.max(0.001, rawW));
  const h = Math.min(1, Math.max(0.001, rawH));
  const rotation = Math.min(360, Math.max(-360, finiteOr(transform?.rotation, 0)));
  const opacity = clamp01(finiteOr(transform?.opacity, 1));
  const z = Math.max(0, Math.trunc(finiteOr(transform?.z, 0)));
  return { x, y, w, h, rotation, opacity, z };
}

function composeTransform(
  parent: ResolvedTransform2D,
  child: ResolvedTransform2D,
): ResolvedTransform2D {
  return {
    x: clamp01(parent.x + child.x * parent.w),
    y: clamp01(parent.y + child.y * parent.h),
    w: Math.min(1, Math.max(0.001, child.w * parent.w)),
    h: Math.min(1, Math.max(0.001, child.h * parent.h)),
    rotation: parent.rotation + child.rotation,
    opacity: clamp01(parent.opacity * child.opacity),
    z: parent.z + child.z,
  };
}

/**
 * Derive the mandated compositor band from track.kind + node.kind:
 *   background -> graphics -> person -> captions.
 *
 * Audio tracks are non-visual and return null.
 */
export function deriveLayerBand(
  trackKind: TrackKind,
  nodeKind: SceneNodeKind,
): LayerBand | null {
  if (trackKind === "audio") {
    return null;
  }
  if (trackKind === "text") {
    if (nodeKind === "text" || nodeKind === "group") {
      return "captions";
    }
    return "graphics";
  }
  if (trackKind === "overlay") {
    if (nodeKind === "video") {
      return "person";
    }
    return "graphics";
  }
  // trackKind === "video"
  if (nodeKind === "text") {
    return "graphics";
  }
  return "background";
}

function indexSceneNodes(
  nodes: readonly SceneNode[] | undefined,
  map: Map<string, SceneNode>,
): void {
  if (!Array.isArray(nodes)) return;
  for (const node of nodes) {
    if (!node || typeof node.id !== "string" || !node.id) continue;
    if (!map.has(node.id)) {
      map.set(node.id, node);
    }
    if (Array.isArray(node.children) && node.children.length > 0) {
      indexSceneNodes(node.children, map);
    }
  }
}

function resolveChildren(
  children: readonly SceneNode[] | undefined,
  parentTransform: ResolvedTransform2D,
  parentT0: number,
  parentT1: number,
  evalT: number | undefined,
): ResolvedLayerChild[] {
  if (!Array.isArray(children) || children.length === 0) return [];
  const resolved: ResolvedLayerChild[] = [];
  for (const child of children) {
    if (!child || typeof child.id !== "string") continue;
    const childT0 = finiteOr(child.t0, parentT0);
    const childT1 = finiteOr(child.t1, parentT1);
    const t0 = Math.max(parentT0, childT0);
    const t1 = Math.min(parentT1, childT1);
    if (t1 <= t0 + EPS) continue;
    if (evalT !== undefined && (evalT < t0 - EPS || evalT >= t1 - EPS)) {
      continue;
    }
    const transform = composeTransform(parentTransform, normalizeTransform(child.transform));
    resolved.push({
      nodeId: child.id,
      kind: child.kind,
      t0,
      t1,
      src: child.src ?? null,
      text: child.text ?? null,
      transform,
      children: resolveChildren(child.children, transform, t0, t1, evalT),
    });
  }
  resolved.sort((a, b) => a.transform.z - b.transform.z);
  return resolved;
}

function resolveEvaluationTime(
  doc: EditDocumentV2Input,
  options?: number | BuildLayerStackOptions,
): number | undefined {
  if (typeof options === "number") {
    return Number.isFinite(options) ? options : undefined;
  }
  if (!options) return undefined;
  if (typeof options.t === "number" && Number.isFinite(options.t)) {
    return options.t;
  }
  if (typeof options.frame === "number" && Number.isFinite(options.frame)) {
    const fps = finiteOr(options.fps, finiteOr(doc.fps, 30));
    const safeFps = fps > 0 ? fps : 30;
    return options.frame / safeFps;
  }
  return undefined;
}

/**
 * Pure function that builds the deterministic, draw-ordered list of visible
 * V2 layers from an edit document.
 *
 * Ordering rules:
 *   1. Mandated band rank: background -> graphics -> person -> captions
 *   2. Track index in `doc.tracks` (index 0 first)
 *   3. `Transform2D.z` within a track (ascending; higher z draws on top)
 *   4. Clip index and node index as stable tie-breakers
 */
export function buildLayerStack(
  doc: EditDocumentV2Input,
  options?: number | BuildLayerStackOptions,
): ResolvedLayer[] {
  const tracks = doc?.tracks;
  if (!Array.isArray(tracks) || tracks.length === 0) {
    return [];
  }

  const docDuration =
    typeof doc.duration === "number" && Number.isFinite(doc.duration) && doc.duration > 0
      ? doc.duration
      : Infinity;
  const evalT = resolveEvaluationTime(doc, options);

  const nodeMap = new Map<string, SceneNode>();
  indexSceneNodes(doc.scene, nodeMap);

  const layers: ResolvedLayer[] = [];

  for (let trackIndex = 0; trackIndex < tracks.length; trackIndex += 1) {
    const track: Track | undefined = tracks[trackIndex];
    if (!track || track.hidden === true || track.kind === "audio") {
      continue;
    }

    const clips = track.clips;
    if (!Array.isArray(clips) || clips.length === 0) {
      continue;
    }

    for (let clipIndex = 0; clipIndex < clips.length; clipIndex += 1) {
      const clip = clips[clipIndex];
      if (!clip) continue;
      const clipT0 = finiteOr(clip.t0, NaN);
      const clipT1 = finiteOr(clip.t1, NaN);
      if (!Number.isFinite(clipT0) || !Number.isFinite(clipT1) || clipT1 <= clipT0 + EPS) {
        continue;
      }

      const clampedClipT0 = Math.max(0, clipT0);
      const clampedClipT1 = Math.min(docDuration, clipT1);
      if (clampedClipT1 <= clampedClipT0 + EPS) {
        continue;
      }

      if (
        evalT !== undefined &&
        (evalT < clampedClipT0 - EPS || evalT >= clampedClipT1 - EPS)
      ) {
        continue;
      }

      const nodeIds = clip.node_ids;
      if (!Array.isArray(nodeIds) || nodeIds.length === 0) {
        continue;
      }

      for (let nodeIndex = 0; nodeIndex < nodeIds.length; nodeIndex += 1) {
        const nodeId = nodeIds[nodeIndex];
        const node = typeof nodeId === "string" ? nodeMap.get(nodeId) : undefined;
        if (!node) continue;

        const band = track.band ?? deriveLayerBand(track.kind, node.kind);
        if (!band) continue;

        const nodeT0 = finiteOr(node.t0, clampedClipT0);
        const nodeT1 = finiteOr(node.t1, clampedClipT1);
        const t0 = Math.max(clampedClipT0, nodeT0);
        const t1 = Math.min(clampedClipT1, nodeT1);
        if (t1 <= t0 + EPS) {
          continue;
        }
        if (evalT !== undefined && (evalT < t0 - EPS || evalT >= t1 - EPS)) {
          continue;
        }

        const transform = normalizeTransform(node.transform);
        const children = resolveChildren(node.children, transform, t0, t1, evalT);

        layers.push({
          id: `${track.id}:${clip.id}:${node.id}:${trackIndex}:${clipIndex}:${nodeIndex}`,
          band,
          bandRank: LAYER_BAND_RANK[band],
          trackId: track.id,
          trackKind: track.kind,
          trackIndex,
          clipId: clip.id,
          clipIndex,
          nodeId: node.id,
          nodeKind: node.kind,
          nodeIndex,
          t0,
          t1,
          src: node.src ?? null,
          text: node.text ?? null,
          transform,
          children,
        });
      }
    }
  }

  layers.sort((a, b) => {
    if (a.bandRank !== b.bandRank) return a.bandRank - b.bandRank;
    if (a.trackIndex !== b.trackIndex) return a.trackIndex - b.trackIndex;
    if (a.transform.z !== b.transform.z) return a.transform.z - b.transform.z;
    if (a.clipIndex !== b.clipIndex) return a.clipIndex - b.clipIndex;
    return a.nodeIndex - b.nodeIndex;
  });

  return layers;
}
