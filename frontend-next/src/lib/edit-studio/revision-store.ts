/**
 * Deterministic local revision, lock, scoped-patch, phrase-deletion, and undo
 * store mirroring `origin/RelatiVEdits` D1 (`edit_revisions.py`) and D3
 * (`edit_patches.py`) rules for offline audition and immediate Studio feedback.
 */

import { mapSourceIntervalToFrames, mapWordsThroughCuts } from "./renderer/fixture-adapter";
import { canonicalJson, sha256Hex } from "./renderer/measurements";
import type {
  EditCaption,
  EditDocumentInput,
  EditGraphicAnchor,
  EditGraphicEvent,
  EditSceneSpec,
} from "./renderer/types";

export interface LocalRevision {
  id: string;
  revisionNumber: number;
  parentRevisionId: string | null;
  operationId: string | null;
  actor: string;
  summary: string;
  document: EditDocumentInput;
  docHash: string;
  sceneHashes: Record<string, string>;
}

export interface LocalRevisionState {
  ownerId: string;
  revisions: LocalRevision[];
  latestRevisionId: string;
  appliedOpIds: Record<string, string>;
}

export type LocalPatchOp =
  | { kind: "lock_target"; targetId: string }
  | { kind: "unlock_target"; targetId: string }
  | { kind: "simplify_to_speaker"; targetId: string; unlock?: boolean }
  | { kind: "show_speaker"; targetId: string; unlock?: boolean }
  | { kind: "replace_graphic"; targetId: string; specId: string; unlock?: boolean }
  | { kind: "move_timing"; targetId: string; deltaFrames: number; unlock?: boolean }
  | {
      kind: "reanchor_word";
      targetId: string;
      anchorIndex: number;
      wordId: string;
      text: string;
      sourceSeconds: number;
      frame: number;
      unlock?: boolean;
    }
  | {
      kind: "delete_phrase";
      targetId: string;
      removeStartMs: number;
      removeEndMs: number;
    }
  | { kind: "move_caption"; targetId: string; yPct: number; unlock?: boolean };

export type PatchResultStatus = "applied" | "replay" | "conflict" | "reject" | "locked" | "invalid";

export interface PatchOutcome {
  status: PatchResultStatus;
  state: LocalRevisionState;
  revision: LocalRevision | null;
  message: string;
}

export interface ScopedPromptPreview {
  op: LocalPatchOp | null;
  affectedSceneIds: string[];
  affectedRangeFrames: [number, number] | null;
  lockedBlockedIds: string[];
  summary: string;
}

function cloneDoc<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function computeDocHash(doc: EditDocumentInput): string {
  return sha256Hex(canonicalJson(doc));
}

export function computeSceneHashes(doc: EditDocumentInput): Record<string, string> {
  const hashes: Record<string, string> = {};
  for (const scene of doc.scenes || []) {
    const attachedGraphics = (doc.graphics || []).filter((g) => g.scene_id === scene.id);
    hashes[scene.id] = sha256Hex(canonicalJson({ scene, graphics: attachedGraphics }));
  }
  (doc.captions || []).forEach((caption, idx) => {
    hashes[`captions[${idx}]`] = sha256Hex(canonicalJson(caption));
  });
  return hashes;
}

export function getLockedIds(doc: EditDocumentInput): Set<string> {
  const locked = new Set<string>();
  for (const scene of doc.scenes || []) {
    if (scene.locked) locked.add(scene.id);
  }
  for (const graphic of doc.graphics || []) {
    if (graphic.locked) locked.add(graphic.id);
  }
  const overrides = doc.meta?.style_overrides as Record<string, unknown> | undefined;
  const rawLocks = overrides?.locks;
  if (Array.isArray(rawLocks)) {
    for (const id of rawLocks) {
      if (typeof id === "string" && id.trim()) locked.add(id.trim());
    }
  }
  return locked;
}

function syncLockList(doc: EditDocumentInput, locked: Set<string>): void {
  const sorted = Array.from(locked).sort();
  doc.meta = {
    ...(doc.meta || {}),
    style_overrides: {
      ...(doc.meta?.style_overrides || {}),
      locks: sorted,
    },
  };
  for (const scene of doc.scenes || []) {
    scene.locked = locked.has(scene.id);
  }
  for (const graphic of doc.graphics || []) {
    graphic.locked = locked.has(graphic.id);
  }
}

export function createInitialRevisionState(
  doc: EditDocumentInput,
  ownerId = "owner-1",
): LocalRevisionState {
  const snapshot = cloneDoc(doc);
  const revId = "revision-1";
  const rev: LocalRevision = {
    id: revId,
    revisionNumber: 1,
    parentRevisionId: null,
    operationId: null,
    actor: ownerId,
    summary: "Initial draft",
    document: snapshot,
    docHash: computeDocHash(snapshot),
    sceneHashes: computeSceneHashes(snapshot),
  };
  return {
    ownerId,
    revisions: [rev],
    latestRevisionId: revId,
    appliedOpIds: {},
  };
}

export function getLatestRevision(state: LocalRevisionState): LocalRevision {
  return state.revisions[state.revisions.length - 1];
}

function findSceneAndGraphic(
  doc: EditDocumentInput,
  targetId: string,
): { scene: EditSceneSpec | null; graphic: EditGraphicEvent | null } {
  const scene = (doc.scenes || []).find((s) => s.id === targetId) ?? null;
  const graphic =
    (doc.graphics || []).find((g) => g.id === targetId || g.scene_id === targetId) ?? null;
  return { scene, graphic };
}

function isTargetLocked(doc: EditDocumentInput, targetId: string): boolean {
  const locked = getLockedIds(doc);
  if (locked.has(targetId)) return true;
  const { scene, graphic } = findSceneAndGraphic(doc, targetId);
  if (scene && locked.has(scene.id)) return true;
  if (graphic && (locked.has(graphic.id) || (graphic.scene_id && locked.has(graphic.scene_id)))) {
    return true;
  }
  return false;
}

function appendRevision(
  state: LocalRevisionState,
  doc: EditDocumentInput,
  operationId: string | null,
  actor: string,
  summary: string,
): { state: LocalRevisionState; revision: LocalRevision } {
  const num = state.revisions.length + 1;
  const id = `revision-${num}`;
  const parentId = state.latestRevisionId;
  const revision: LocalRevision = {
    id,
    revisionNumber: num,
    parentRevisionId: parentId,
    operationId,
    actor,
    summary,
    document: doc,
    docHash: computeDocHash(doc),
    sceneHashes: computeSceneHashes(doc),
  };
  return {
    state: {
      ...state,
      revisions: [...state.revisions, revision],
      latestRevisionId: id,
      appliedOpIds: operationId
        ? { ...state.appliedOpIds, [operationId]: id }
        : state.appliedOpIds,
    },
    revision,
  };
}

function applyDeletePhraseCut(
  doc: EditDocumentInput,
  removeStartMs: number,
  removeEndMs: number,
): { doc: EditDocumentInput; summary: string } {
  const fps = Math.max(1, doc.fps || 30);
  const totalMs = Math.round((doc.duration || 0) * 1000);
  const cut0 = Math.max(0, Math.min(totalMs, Math.round(removeStartMs)));
  const cut1 = Math.max(cut0, Math.min(totalMs, Math.round(removeEndMs)));
  if (cut1 <= cut0 || cut1 - cut0 >= totalMs) {
    return { doc, summary: "No phrase removed" };
  }

  const keepMs: Array<[number, number]> = [];
  if (cut0 > 0) keepMs.push([0, cut0]);
  if (cut1 < totalMs) keepMs.push([cut1, totalMs]);
  const newDurationMs = keepMs.reduce((acc, [a, b]) => acc + (b - a), 0);
  const nextDoc = cloneDoc(doc);
  nextDoc.duration = Math.max(0.1, newDurationMs / 1000);

  // Recompute captions and preserve surviving words with exact rational cut mapping.
  const nextCaptions: EditCaption[] = [];
  for (const cap of nextDoc.captions || []) {
    const mappedWords = mapWordsThroughCuts(
      cap.words.map((w, idx) => ({
        ...w,
        id: w.id || `w_${idx}_${Math.round(w.t0 * 1000)}`,
        source_ms: Math.round(w.t0 * 1000),
      })),
      keepMs,
      fps,
    ).filter((w) => w.frame !== null);

    if (mappedWords.length === 0) continue;
    const span = mapSourceIntervalToFrames(cap.t0 * 1000, cap.t1 * 1000, keepMs, fps);
    if (!span) continue;
    nextCaptions.push({
      ...cap,
      t0: span[0] / fps,
      t1: span[1] / fps,
      words: mappedWords.map((w) => {
        const wSpan = mapSourceIntervalToFrames(w.t0 * 1000, w.t1 * 1000, keepMs, fps);
        const f0 = wSpan ? wSpan[0] : (w.frame as number);
        const f1 = wSpan ? wSpan[1] : f0 + 1;
        return { w: w.w, id: w.id, t0: f0 / fps, t1: Math.max(f0 + 1, f1) / fps };
      }),
    });
  }
  nextDoc.captions = nextCaptions;

  // Recompute scene frame intervals; drop scenes completely deleted.
  const nextScenes: EditSceneSpec[] = [];
  for (const scene of nextDoc.scenes || []) {
    const s0Ms = (scene.frames[0] / fps) * 1000;
    const s1Ms = (scene.frames[1] / fps) * 1000;
    const mapped = mapSourceIntervalToFrames(s0Ms, s1Ms, keepMs, fps);
    if (!mapped) continue;
    nextScenes.push({ ...scene, frames: mapped });
  }
  nextDoc.scenes = nextScenes;

  // Recompute graphic windows and drop any anchors inside the deleted phrase.
  const nextGraphics: EditGraphicEvent[] = [];
  for (const graphic of nextDoc.graphics || []) {
    const mappedSpan = mapSourceIntervalToFrames(graphic.t0 * 1000, graphic.t1 * 1000, keepMs, fps);
    if (!mappedSpan) continue;
    let nextAnchors: EditGraphicAnchor[] | undefined;
    if (graphic.anchors && graphic.anchors.length > 0) {
      const remapped = mapWordsThroughCuts(
        graphic.anchors.map((a) => ({ ...a, id: a.word_id, source_ms: Math.round(a.source_seconds * 1000) })),
        keepMs,
        fps,
      )
        .filter((a) => a.frame !== null)
        .map((a) => ({
          word_id: a.word_id,
          text: a.text,
          source_seconds: a.source_seconds,
          frame: a.frame as number,
        }));
      nextAnchors = remapped;
    }
    nextGraphics.push({
      ...graphic,
      t0: mappedSpan[0] / fps,
      t1: mappedSpan[1] / fps,
      start_frame: mappedSpan[0],
      end_frame: mappedSpan[1],
      anchors: nextAnchors,
    });
  }
  nextDoc.graphics = nextGraphics;

  // Recompute B-roll cutaways.
  if (nextDoc.meta?.style_overrides?.broll_cutaways) {
    nextDoc.meta.style_overrides.broll_cutaways = nextDoc.meta.style_overrides.broll_cutaways
      .map((cut) => {
        const mapped = mapSourceIntervalToFrames(cut.t0 * 1000, cut.t1 * 1000, keepMs, fps);
        if (!mapped) return null;
        return { ...cut, t0: mapped[0] / fps, t1: mapped[1] / fps };
      })
      .filter((c): c is NonNullable<typeof c> => c !== null);
  }

  return {
    doc: nextDoc,
    summary: `Removed ${((cut1 - cut0) / 1000).toFixed(1)}s phrase and recomputed anchors`,
  };
}

export function applyLocalOperation(
  state: LocalRevisionState,
  input: {
    operationId: string;
    baseRevisionId: string;
    actor: string;
    op: LocalPatchOp;
  },
): PatchOutcome {
  // Ownership check matches cases.json `op3` -> reject
  if (input.actor !== state.ownerId) {
    return {
      status: "reject",
      state,
      revision: null,
      message: `Actor "${input.actor}" does not own this project.`,
    };
  }

  // Idempotent retry replay matches cases.json `op1` duplicate -> replay
  const existingRevId = state.appliedOpIds[input.operationId];
  if (existingRevId) {
    const rev = state.revisions.find((r) => r.id === existingRevId) ?? null;
    return {
      status: "replay",
      state,
      revision: rev,
      message: `Replayed existing operation ${input.operationId}.`,
    };
  }

  // Stale base check matches cases.json `op2` -> conflict
  if (input.baseRevisionId !== state.latestRevisionId) {
    return {
      status: "conflict",
      state,
      revision: null,
      message: `Revision conflict: expected base ${state.latestRevisionId}, got ${input.baseRevisionId}.`,
    };
  }

  const latest = getLatestRevision(state);
  const nextDoc = cloneDoc(latest.document);
  const fps = Math.max(1, nextDoc.fps || 30);
  const totalFrames = Math.max(1, Math.round((nextDoc.duration || 12) * fps));
  const { op } = input;

  if (op.kind === "lock_target") {
    const locked = getLockedIds(nextDoc);
    locked.add(op.targetId);
    const { scene, graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (scene) locked.add(scene.id);
    if (graphic) locked.add(graphic.id);
    syncLockList(nextDoc, locked);
    const appended = appendRevision(state, nextDoc, input.operationId, input.actor, `Locked ${op.targetId}`);
    return { status: "applied", ...appended, message: `Locked ${op.targetId}.` };
  }

  if (op.kind === "unlock_target") {
    const locked = getLockedIds(nextDoc);
    locked.delete(op.targetId);
    const { scene, graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (scene) locked.delete(scene.id);
    if (graphic) locked.delete(graphic.id);
    syncLockList(nextDoc, locked);
    const appended = appendRevision(state, nextDoc, input.operationId, input.actor, `Unlocked ${op.targetId}`);
    return { status: "applied", ...appended, message: `Unlocked ${op.targetId}.` };
  }

  // Enforce lock protection unless explicit unlock flag is passed.
  const locked = isTargetLocked(nextDoc, op.targetId);
  if (locked && !("unlock" in op && op.unlock)) {
    return {
      status: "locked",
      state,
      revision: null,
      message: `Target "${op.targetId}" is locked. Unlock it before editing.`,
    };
  }
  if (locked && "unlock" in op && op.unlock) {
    const set = getLockedIds(nextDoc);
    set.delete(op.targetId);
    const { scene, graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (scene) set.delete(scene.id);
    if (graphic) set.delete(graphic.id);
    syncLockList(nextDoc, set);
  }

  let summary = "Applied patch";

  if (op.kind === "simplify_to_speaker" || op.kind === "show_speaker") {
    const { graphic, scene } = findSceneAndGraphic(nextDoc, op.targetId);
    if (graphic) {
      graphic.enabled = false;
      summary = `Simplified ${graphic.id} to speaker A-roll`;
    } else if (scene) {
      for (const g of nextDoc.graphics || []) {
        if (g.scene_id === scene.id) g.enabled = false;
      }
      if (nextDoc.meta?.style_overrides?.broll_cutaways && scene.id === "proof") {
        nextDoc.meta.style_overrides.broll_cutaways = [];
      }
      summary = `Kept speaker visible in ${scene.id}`;
    } else {
      return {
        status: "invalid",
        state,
        revision: null,
        message: `Unknown target "${op.targetId}".`,
      };
    }
  } else if (op.kind === "replace_graphic") {
    const { graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (!graphic) {
      return { status: "invalid", state, revision: null, message: `No graphic found for "${op.targetId}".` };
    }
    graphic.spec_id = op.specId;
    graphic.enabled = true;
    graphic.kind = op.specId.startsWith("bd_") ? "backdrop" : "overlay";
    if (op.specId === "gfx_kinetic_stat" && !graphic.slots.value) {
      graphic.slots = { ...graphic.slots, value: "92%", label: graphic.slots.title || "Highlight" };
    } else if (op.specId === "gfx_quote_card" && !graphic.slots.quote) {
      graphic.slots = { ...graphic.slots, quote: graphic.slots.item_1 || graphic.slots.title || "Key takeaway" };
    } else if (op.specId === "gfx_chapter_card" && !graphic.slots.title) {
      graphic.slots = { ...graphic.slots, number: "02", title: graphic.slots.item_1 || "Section" };
    } else if (op.specId === "gfx_callout_arrow" && !graphic.slots.label) {
      graphic.slots = { ...graphic.slots, label: graphic.slots.item_1 || "Look here" };
    } else if (op.specId === "bd_word_behind" && !graphic.slots.word) {
      graphic.slots = { ...graphic.slots, word: (graphic.slots.item_1 || "FOCUS").toUpperCase() };
    }
    summary = `Replaced ${graphic.id} with ${op.specId}`;
  } else if (op.kind === "move_timing") {
    const { graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (!graphic) {
      return { status: "invalid", state, revision: null, message: `No graphic found for "${op.targetId}".` };
    }
    const baseStart = typeof graphic.start_frame === "number" ? graphic.start_frame : Math.round(graphic.t0 * fps);
    const baseEnd = typeof graphic.end_frame === "number" ? graphic.end_frame : Math.round(graphic.t1 * fps);
    const span = Math.max(10, baseEnd - baseStart);
    const nextStart = Math.max(0, Math.min(totalFrames - span, baseStart + op.deltaFrames));
    const nextEnd = nextStart + span;
    const appliedDelta = nextStart - baseStart;
    graphic.start_frame = nextStart;
    graphic.end_frame = nextEnd;
    graphic.t0 = nextStart / fps;
    graphic.t1 = nextEnd / fps;
    if (graphic.anchors) {
      graphic.anchors = graphic.anchors.map((a) => ({
        ...a,
        frame: Math.max(nextStart, Math.min(nextEnd - 1, a.frame + appliedDelta)),
      }));
    }
    summary = `Shifted ${graphic.id} by ${appliedDelta >= 0 ? "+" : ""}${appliedDelta}f`;
  } else if (op.kind === "reanchor_word") {
    const { graphic } = findSceneAndGraphic(nextDoc, op.targetId);
    if (!graphic || !graphic.anchors || !graphic.anchors[op.anchorIndex]) {
      return { status: "invalid", state, revision: null, message: `Anchor index ${op.anchorIndex} not found.` };
    }
    const prev = graphic.anchors[op.anchorIndex];
    const updatedAnchors = [...graphic.anchors];
    updatedAnchors[op.anchorIndex] = {
      word_id: op.wordId,
      text: prev.text || op.text,
      source_seconds: op.sourceSeconds,
      frame: op.frame,
    };
    graphic.anchors = updatedAnchors.sort((a, b) => a.frame - b.frame);
    summary = `Re-anchored "${prev.text}" to ${op.text} (f${op.frame})`;
  } else if (op.kind === "delete_phrase") {
    const cut = applyDeletePhraseCut(nextDoc, op.removeStartMs, op.removeEndMs);
    const appended = appendRevision(state, cut.doc, input.operationId, input.actor, cut.summary);
    return { status: "applied", ...appended, message: cut.summary };
  } else if (op.kind === "move_caption") {
    const match = /^captions\[(\d+)\]$/.exec(op.targetId);
    const idx = match ? Number(match[1]) : 0;
    const cap = nextDoc.captions?.[idx];
    if (!cap) {
      return { status: "invalid", state, revision: null, message: `Caption "${op.targetId}" not found.` };
    }
    cap.y_pct = Math.max(10, Math.min(76, op.yPct));
    summary = `Moved ${op.targetId} to y=${cap.y_pct}%`;
  }

  const appended = appendRevision(state, nextDoc, input.operationId, input.actor, summary);
  return { status: "applied", ...appended, message: summary };
}

export function undoLocalRevision(
  state: LocalRevisionState,
  operationId: string,
  targetRevisionId?: string,
): PatchOutcome {
  if (state.revisions.length <= 1) {
    return {
      status: "invalid",
      state,
      revision: null,
      message: "Already at the initial revision.",
    };
  }
  const existing = state.appliedOpIds[operationId];
  if (existing) {
    return {
      status: "replay",
      state,
      revision: state.revisions.find((r) => r.id === existing) ?? null,
      message: `Replayed undo ${operationId}.`,
    };
  }
  const target = targetRevisionId
    ? state.revisions.find((r) => r.id === targetRevisionId)
    : state.revisions[state.revisions.length - 2];
  if (!target) {
    return { status: "invalid", state, revision: null, message: "Target revision not found." };
  }
  const appended = appendRevision(
    state,
    cloneDoc(target.document),
    operationId,
    state.ownerId,
    `Undid back to ${target.id}`,
  );
  return { status: "applied", ...appended, message: `Restored ${target.id} as ${appended.revision.id}.` };
}

export function translateScopedPrompt(
  prompt: string,
  doc: EditDocumentInput,
  selectedTargetId?: string | null,
): ScopedPromptPreview {
  const text = prompt.trim();
  const lower = text.toLowerCase();
  const scenes = doc.scenes || [];
  let targetScene: EditSceneSpec | null = null;

  if (lower.includes("intro") || lower.includes("first")) {
    targetScene = scenes[0] ?? null;
  } else if (lower.includes("second") || lower.includes("list")) {
    targetScene = scenes[1] ?? scenes[0] ?? null;
  } else if (lower.includes("proof") || lower.includes("third")) {
    targetScene = scenes[2] ?? scenes[0] ?? null;
  } else if (lower.includes("return") || lower.includes("end") || lower.includes("last")) {
    targetScene = scenes[scenes.length - 1] ?? null;
  } else if (selectedTargetId) {
    const found = findSceneAndGraphic(doc, selectedTargetId);
    targetScene =
      found.scene ??
      (found.graphic?.scene_id
        ? scenes.find((s) => s.id === found.graphic?.scene_id) ?? null
        : null);
  } else {
    targetScene = scenes[1] ?? scenes[0] ?? null;
  }

  const targetId = targetScene?.id || selectedTargetId || "list";
  const locked = isTargetLocked(doc, targetId);

  let op: LocalPatchOp | null = null;
  let summary = "";

  if (!text) {
    return {
      op: null,
      affectedSceneIds: [],
      affectedRangeFrames: null,
      lockedBlockedIds: [],
      summary: "Describe a scoped change for one beat.",
    };
  }

  if (lower.includes("unlock")) {
    op = { kind: "unlock_target", targetId };
    summary = `Unlock "${targetId}" so it can be edited.`;
  } else if (lower.includes("lock")) {
    op = { kind: "lock_target", targetId };
    summary = `Lock "${targetId}" against future automatic changes.`;
  } else if (
    lower.includes("calm") ||
    lower.includes("simplify") ||
    lower.includes("speaker") ||
    lower.includes("remove") ||
    lower.includes("quiet")
  ) {
    op = { kind: "simplify_to_speaker", targetId };
    summary = `Simplify "${targetId}" to speaker A-roll while leaving all other scenes untouched.`;
  } else if (lower.includes("earlier") || lower.includes("back")) {
    op = { kind: "move_timing", targetId, deltaFrames: -6 };
    summary = `Shift "${targetId}" earlier by 6 frames.`;
  } else if (lower.includes("later") || lower.includes("forward")) {
    op = { kind: "move_timing", targetId, deltaFrames: 6 };
    summary = `Shift "${targetId}" later by 6 frames.`;
  } else {
    op = { kind: "simplify_to_speaker", targetId };
    summary = `Apply scoped simplification to "${targetId}" (only unlocked elements in range change).`;
  }

  return {
    op,
    affectedSceneIds: targetScene ? [targetScene.id] : [targetId],
    affectedRangeFrames: targetScene ? [targetScene.frames[0], targetScene.frames[1]] : null,
    lockedBlockedIds:
      locked && op.kind !== "unlock_target" && op.kind !== "lock_target" ? [targetId] : [],
    summary,
  };
}
