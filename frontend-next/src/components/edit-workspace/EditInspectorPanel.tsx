"use client";

import { useMemo, useState, type DragEvent } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Lock,
  RefreshCw,
  Scissors,
  Sparkles,
  Undo2,
  Unlock,
  User,
} from "lucide-react";
import {
  getLockedIds,
  translateScopedPrompt,
  type EditDocumentInput,
  type EditGraphicEvent,
  type LocalPatchOp,
  type ScopedPromptPreview,
} from "@/lib/edit-studio";
import catalogJson from "@/lib/edit-graphics/catalog.json";
import { resolveSceneAtFrame } from "@/lib/edit-studio/renderer/fixture-adapter";
import styles from "./edit-studio.module.css";

interface CatalogEntry {
  id: string;
  label: string;
  kind: "overlay" | "backdrop";
}

function getCatalogChoices(): CatalogEntry[] {
  const overlays = (catalogJson.classes.overlay.ids as string[]).map((id) => ({
    id,
    label: (catalogJson.classes.overlay.specs as Record<string, { label: string }>)[id]?.label || id,
    kind: "overlay" as const,
  }));
  const backdrops = (catalogJson.classes.backdrop.ids as string[]).map((id) => ({
    id,
    label: (catalogJson.classes.backdrop.specs as Record<string, { label: string }>)[id]?.label || id,
    kind: "backdrop" as const,
  }));
  return [...overlays, ...backdrops];
}

const CATALOG_CHOICES = getCatalogChoices();

export interface ConflictNotice {
  kind: "conflict" | "locked" | "reject";
  message: string;
  blockedTargetId?: string;
}

interface EditInspectorPanelProps {
  doc: EditDocumentInput;
  currentFrame: number;
  selectedGraphicId: string | null;
  onSelectGraphic: (id: string | null) => void;
  canUndo: boolean;
  revisionLabel: string;
  conflict: ConflictNotice | null;
  onDismissConflict: () => void;
  onReloadLatest: () => void;
  onUnlockAndRetry: (targetId: string) => void;
  onSimulateConflict: () => void;
  onApplyOp: (op: LocalPatchOp) => void;
  onUndo: () => void;
  onPreviewRangeChange: (range: [number, number] | null) => void;
}

export default function EditInspectorPanel({
  doc,
  currentFrame,
  selectedGraphicId,
  onSelectGraphic,
  canUndo,
  revisionLabel,
  conflict,
  onDismissConflict,
  onReloadLatest,
  onUnlockAndRetry,
  onSimulateConflict,
  onApplyOp,
  onUndo,
  onPreviewRangeChange,
}: EditInspectorPanelProps) {
  const [promptInput, setPromptInput] = useState("");
  const [selectedAnchorIdx, setSelectedAnchorIdx] = useState(0);
  const [focusedWordIdx, setFocusedWordIdx] = useState(0);
  const [dragAnchorIdx, setDragAnchorIdx] = useState<number | null>(null);

  const fps = Math.max(1, doc.fps || 30);
  const graphics = useMemo(() => doc.graphics || [], [doc.graphics]);
  const activeScene = resolveSceneAtFrame(doc.scenes || [], currentFrame);
  const lockedIds = useMemo(() => getLockedIds(doc), [doc]);

  const selectedGraphic: EditGraphicEvent | null = useMemo(() => {
    if (selectedGraphicId) {
      const exact = graphics.find((g) => g.id === selectedGraphicId);
      if (exact) return exact;
    }
    if (activeScene) {
      return graphics.find((g) => g.scene_id === activeScene.id) ?? graphics[0] ?? null;
    }
    return graphics[0] ?? null;
  }, [activeScene, graphics, selectedGraphicId]);

  const targetId = selectedGraphic?.id || activeScene?.id || "list";
  const targetLocked =
    lockedIds.has(targetId) ||
    Boolean(selectedGraphic?.scene_id && lockedIds.has(selectedGraphic.scene_id));

  const hasAcceptedMatte = (doc.matte_ranges || []).some(
    (m) => m.enabled && m.qc?.accepted === true,
  );

  // Collect timed words in the active beat for keyboard + drag-and-drop word anchoring.
  const beatWords = useMemo(() => {
    const t0 = selectedGraphic?.t0 ?? (activeScene ? activeScene.frames[0] / fps : 0);
    const t1 = selectedGraphic?.t1 ?? (activeScene ? activeScene.frames[1] / fps : doc.duration || 12);
    const out: Array<{ id: string; w: string; sourceSeconds: number; frame: number }> = [];
    let counter = 0;
    for (const cap of doc.captions || []) {
      for (const word of cap.words || []) {
        if (word.t0 >= t0 - 0.1 && word.t0 < t1 + 0.1) {
          out.push({
            id: word.id || `word_${counter}_${Math.round(word.t0 * 1000)}`,
            w: word.w,
            sourceSeconds: word.t0,
            frame: Math.round(word.t0 * fps),
          });
          counter += 1;
        }
      }
    }
    return out;
  }, [activeScene, doc.captions, doc.duration, fps, selectedGraphic]);

  const promptPreview: ScopedPromptPreview = useMemo(
    () => translateScopedPrompt(promptInput, doc, targetId),
    [doc, promptInput, targetId],
  );

  const handlePromptInputChange = (value: string) => {
    setPromptInput(value);
    const preview = translateScopedPrompt(value, doc, targetId);
    onPreviewRangeChange(value.trim() ? preview.affectedRangeFrames : null);
  };

  const handleApplyPrompt = () => {
    if (!promptPreview.op) return;
    onApplyOp(promptPreview.op);
    setPromptInput("");
    onPreviewRangeChange(null);
  };

  const handleAnchorDrop = (wordIdx: number) => (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault();
    const rawIdx = event.dataTransfer.getData("text/plain");
    const anchorIdx = dragAnchorIdx ?? (rawIdx !== "" ? Number(rawIdx) : selectedAnchorIdx);
    const word = beatWords[wordIdx];
    if (!selectedGraphic || !word || !Number.isInteger(anchorIdx)) return;
    onApplyOp({
      kind: "reanchor_word",
      targetId: selectedGraphic.id,
      anchorIndex: anchorIdx,
      wordId: word.id,
      text: word.w,
      sourceSeconds: word.sourceSeconds,
      frame: word.frame,
    });
    setDragAnchorIdx(null);
  };

  const handleWordKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      setFocusedWordIdx(Math.min(beatWords.length - 1, idx + 1));
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      setFocusedWordIdx(Math.max(0, idx - 1));
    } else if (event.key === "Enter" && selectedGraphic && selectedGraphic.anchors?.[selectedAnchorIdx]) {
      event.preventDefault();
      const word = beatWords[idx];
      onApplyOp({
        kind: "reanchor_word",
        targetId: selectedGraphic.id,
        anchorIndex: selectedAnchorIdx,
        wordId: word.id,
        text: word.w,
        sourceSeconds: word.sourceSeconds,
        frame: word.frame,
      });
    }
  };

  return (
    <section className={styles.editorDock} aria-label="Graphic controls, word anchors, and scoped patches">
      {conflict && (
        <div className={styles.conflictBanner} role="alert">
          <div className={styles.conflictBody}>
            <AlertTriangle size={14} aria-hidden="true" />
            <span>
              <strong>
                {conflict.kind === "conflict"
                  ? "Revision conflict (409)"
                  : conflict.kind === "locked"
                    ? "Target locked (423)"
                    : "Access rejected (403)"}
              </strong>{" "}
              {conflict.message}
            </span>
          </div>
          <div className={styles.statusActions}>
            {conflict.kind === "conflict" && (
              <button type="button" className={styles.secondaryBtn} onClick={onReloadLatest}>
                <RefreshCw size={12} aria-hidden="true" />
                Reload latest
              </button>
            )}
            {conflict.kind === "locked" && conflict.blockedTargetId && (
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={() => onUnlockAndRetry(conflict.blockedTargetId!)}
              >
                <Unlock size={12} aria-hidden="true" />
                Unlock &amp; retry
              </button>
            )}
            <button type="button" className={styles.ghostBtn} onClick={onDismissConflict}>
              Dismiss
            </button>
          </div>
        </div>
      )}

      <div className={styles.dockHeader}>
        <div>
          <h2 className={styles.railHeading}>Beat &amp; graphic controls</h2>
          <p className={styles.railHint}>
            Active revision <strong className={styles.tabular}>{revisionLabel}</strong> · click any graphic in preview or choose below.
          </p>
        </div>
        <div className={styles.statusActions}>
          <button
            type="button"
            className={styles.ghostBtn}
            onClick={onUndo}
            disabled={!canUndo}
            title="Undo last revision"
          >
            <Undo2 size={12} aria-hidden="true" />
            Undo
          </button>
          <button
            type="button"
            className={styles.ghostBtn}
            onClick={onSimulateConflict}
            title="Verify stale revision conflict banner without leaving the studio"
          >
            Test 409 conflict
          </button>
        </div>
      </div>

      {/* Graphic selector chips */}
      {graphics.length > 0 && (
        <div className={styles.chipRow} role="listbox" aria-label="Graphics in this cut">
          {graphics.map((graphic) => {
            const isSel = selectedGraphic?.id === graphic.id;
            const isGfxLocked =
              lockedIds.has(graphic.id) ||
              Boolean(graphic.scene_id && lockedIds.has(graphic.scene_id));
            return (
              <button
                key={graphic.id}
                type="button"
                role="option"
                aria-selected={isSel}
                onClick={() => onSelectGraphic(graphic.id)}
                className={`${styles.selectChip} ${isSel ? styles.selectChipActive : ""}`}
              >
                {isGfxLocked ? <Lock size={11} aria-hidden="true" /> : null}
                <span>{graphic.spec_id}</span>
                <span className={styles.kindTag}>
                  {graphic.enabled === false ? "hidden" : graphic.kind}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* Direct action bar */}
      <div className={styles.actionGrid}>
        <button
          type="button"
          className={styles.secondaryBtn}
          onClick={() => onApplyOp({ kind: "simplify_to_speaker", targetId })}
        >
          <User size={12} aria-hidden="true" />
          Simplify / Speaker
        </button>
        <button
          type="button"
          className={styles.secondaryBtn}
          disabled={!selectedGraphic}
          onClick={() =>
            selectedGraphic &&
            onApplyOp({ kind: "move_timing", targetId: selectedGraphic.id, deltaFrames: -5 })
          }
        >
          <ArrowLeft size={12} aria-hidden="true" />
          Earlier (−5f)
        </button>
        <button
          type="button"
          className={styles.secondaryBtn}
          disabled={!selectedGraphic}
          onClick={() =>
            selectedGraphic &&
            onApplyOp({ kind: "move_timing", targetId: selectedGraphic.id, deltaFrames: 5 })
          }
        >
          <ArrowRight size={12} aria-hidden="true" />
          Later (+5f)
        </button>
        <button
          type="button"
          className={styles.secondaryBtn}
          onClick={() =>
            onApplyOp({
              kind: targetLocked ? "unlock_target" : "lock_target",
              targetId,
            })
          }
        >
          {targetLocked ? <Unlock size={12} aria-hidden="true" /> : <Lock size={12} aria-hidden="true" />}
          {targetLocked ? "Unlock beat" : "Lock beat"}
        </button>
        <button
          type="button"
          className={styles.ghostBtn}
          onClick={() =>
            onApplyOp({
              kind: "delete_phrase",
              targetId,
              removeStartMs: 3000,
              removeEndMs: 4000,
            })
          }
          title="Delete 3.0–4.0s to verify surviving anchors and locked neighbors recompute cleanly"
        >
          <Scissors size={12} aria-hidden="true" />
          Test cut 3–4s
        </button>
      </div>

      {/* Swap / replace catalog picker */}
      {selectedGraphic && (
        <label className={styles.swapRow}>
          <span className={styles.swapLabel}>Swap graphic</span>
          <select
            aria-label="Swap graphic preset"
            className={styles.selectInput}
            value={selectedGraphic.spec_id}
            onChange={(event) =>
              onApplyOp({
                kind: "replace_graphic",
                targetId: selectedGraphic.id,
                specId: event.target.value,
              })
            }
          >
            {CATALOG_CHOICES.map((choice) => {
              const disabled = choice.kind === "backdrop" && !hasAcceptedMatte;
              return (
                <option key={choice.id} value={choice.id} disabled={disabled}>
                  {choice.label} ({choice.kind}
                  {disabled ? " — matte required" : ""})
                </option>
              );
            })}
          </select>
        </label>
      )}

      {/* Transcript Word Anchor Strip (drag-and-drop + keyboard Enter) */}
      {selectedGraphic?.anchors && selectedGraphic.anchors.length > 0 && beatWords.length > 0 && (
        <div className={styles.anchorStripBox}>
          <div className={styles.anchorStripHead}>
            <span>Reveal word anchors</span>
            <small>Drag a reveal pill onto a word, or focus a word and press Enter.</small>
          </div>
          <div className={styles.chipRow}>
            {selectedGraphic.anchors.map((anchor, idx) => (
              <button
                key={`${anchor.word_id}-${idx}`}
                type="button"
                draggable
                onDragStart={(event) => {
                  setDragAnchorIdx(idx);
                  setSelectedAnchorIdx(idx);
                  event.dataTransfer.setData("text/plain", String(idx));
                }}
                onClick={() => setSelectedAnchorIdx(idx)}
                className={`${styles.anchorDragPill} ${selectedAnchorIdx === idx ? styles.anchorDragPillActive : ""}`}
              >
                {idx + 1}. {anchor.text} (f{anchor.frame})
              </button>
            ))}
          </div>
          <div className={styles.wordStrip} role="group" aria-label="Timed transcript words">
            {beatWords.map((word, idx) => (
              <button
                key={word.id}
                type="button"
                tabIndex={idx === focusedWordIdx ? 0 : -1}
                onFocus={() => setFocusedWordIdx(idx)}
                onDragOver={(event) => event.preventDefault()}
                onDrop={handleAnchorDrop(idx)}
                onKeyDown={(event) => handleWordKeyDown(event, idx)}
                onClick={() => {
                  setFocusedWordIdx(idx);
                  onApplyOp({
                    kind: "reanchor_word",
                    targetId: selectedGraphic.id,
                    anchorIndex: selectedAnchorIdx,
                    wordId: word.id,
                    text: word.w,
                    sourceSeconds: word.sourceSeconds,
                    frame: word.frame,
                  });
                }}
                className={styles.wordToken}
                title={`Bind reveal ${selectedAnchorIdx + 1} to "${word.w}" (f${word.frame})`}
              >
                {word.w} <span className={styles.wordFrame}>f{word.frame}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Scoped Conversational Patch Box */}
      <div className={styles.patchBox}>
        <label htmlFor="scoped-patch-prompt" className={styles.swapLabel}>
          <Sparkles size={12} className={styles.cobaltIcon} aria-hidden="true" />
          Scoped patch request
        </label>
        <div className={styles.patchInputRow}>
          <input
            id="scoped-patch-prompt"
            type="text"
            className={styles.textInput}
            value={promptInput}
            onChange={(event) => handlePromptInputChange(event.target.value)}
            placeholder='e.g. "make the second example calmer"'
          />
          <button
            type="button"
            className={styles.primaryBtn}
            disabled={!promptInput.trim() || !promptPreview.op}
            onClick={handleApplyPrompt}
          >
            Apply patch
          </button>
        </div>
        {promptInput.trim() && (
          <p className={styles.patchPreviewNote} role="status">
            {promptPreview.summary}
            {promptPreview.affectedRangeFrames
              ? ` Highlighted frames ${promptPreview.affectedRangeFrames[0]}–${promptPreview.affectedRangeFrames[1] - 1}.`
              : ""}
            {promptPreview.lockedBlockedIds.length > 0
              ? ` Locked: ${promptPreview.lockedBlockedIds.join(", ")}.`
              : ""}
          </p>
        )}
      </div>
    </section>
  );
}
