"use client";

import { useCallback, useState } from "react";
import { Loader2, SlidersHorizontal, Undo2, VolumeX, Waves } from "lucide-react";
import {
  applyLocalLookAndDensity,
  auditionEditRun,
  undoEditRun,
  type AuditionVariant,
  type EditLookName,
} from "@/lib/edit-api";
import type { EditDocument } from "@/lib/edit-document";

interface EditLookControlsProps {
  runId?: string;
  isDemo: boolean;
  doc: EditDocument | null | undefined;
  onApplyDoc: (nextDoc: EditDocument | null) => void;
  onSeekTo?: (timeSec: number) => void;
}

const LOOK_OPTIONS: Array<{ id: EditLookName; label: string; density: number }> = [
  { id: "original", label: "Original", density: 0 },
  { id: "quiet", label: "Quiet", density: 0.45 },
  { id: "illustrated", label: "Illustrated", density: 1 },
];

export function EditLookControls({
  runId,
  isDemo,
  doc,
  onApplyDoc,
  onSeekTo,
}: EditLookControlsProps) {
  const [look, setLook] = useState<EditLookName>("illustrated");
  const [density, setDensity] = useState<number>(1);
  const [reducedMotion, setReducedMotion] = useState<boolean>(false);
  const [muteDecorativeSfx, setMuteDecorativeSfx] = useState<boolean>(false);
  const [auditionVariants, setAuditionVariants] = useState<AuditionVariant[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [localHistory, setLocalHistory] = useState<EditDocument[]>([]);

  const pushLocalAndApply = useCallback(
    (next: EditDocument, note?: string) => {
      if (doc) {
        setLocalHistory((prev) => [...prev.slice(-14), doc]);
      }
      onApplyDoc(next);
      if (note) setStatusNote(note);
    },
    [doc, onApplyDoc],
  );

  const handleSelectLook = useCallback(
    async (nextLook: EditLookName) => {
      if (!doc) return;
      const preset = LOOK_OPTIONS.find((item) => item.id === nextLook);
      const nextDensity = preset?.density ?? density;
      setLook(nextLook);
      setDensity(nextDensity);
      setStatusNote(null);

      // If we already fetched audition variants for this run, apply immediately.
      const cachedVariant = auditionVariants?.find((v) => v.look === nextLook);
      if (cachedVariant?.document) {
        pushLocalAndApply(
          applyLocalLookAndDensity(cachedVariant.document, {
            look: nextLook,
            density: nextDensity,
            reducedMotion,
            muteDecorativeSfx,
          }),
          `Applied ${nextLook} audition`,
        );
        return;
      }

      if (!isDemo && runId) {
        setBusy(true);
        try {
          const res = await auditionEditRun(runId);
          setAuditionVariants(res.variants);
          if (typeof res.passage?.t0 === "number" && onSeekTo) {
            onSeekTo(res.passage.t0);
          }
          const matched = res.variants.find((v) => v.look === nextLook);
          if (matched?.document) {
            pushLocalAndApply(
              applyLocalLookAndDensity(matched.document, {
                look: nextLook,
                density: nextDensity,
                reducedMotion,
                muteDecorativeSfx,
              }),
              `Audition ${res.passage.t0.toFixed(1)}s–${res.passage.t1.toFixed(1)}s`,
            );
            return;
          }
        } catch {
          // Fall back to deterministic client-side Look filter below.
        } finally {
          setBusy(false);
        }
      }

      pushLocalAndApply(
        applyLocalLookAndDensity(doc, {
          look: nextLook,
          density: nextDensity,
          reducedMotion,
          muteDecorativeSfx,
        }),
        `Look: ${nextLook}`,
      );
    },
    [
      auditionVariants,
      density,
      doc,
      isDemo,
      muteDecorativeSfx,
      onSeekTo,
      pushLocalAndApply,
      reducedMotion,
      runId,
    ],
  );

  const handleDensityChange = useCallback(
    (nextDensity: number) => {
      setDensity(nextDensity);
      if (!doc) return;
      onApplyDoc(
        applyLocalLookAndDensity(doc, {
          look,
          density: nextDensity,
          reducedMotion,
          muteDecorativeSfx,
        }),
      );
      setStatusNote(`Density ${Math.round(nextDensity * 100)}%`);
    },
    [doc, look, muteDecorativeSfx, onApplyDoc, reducedMotion],
  );

  const handleToggleReducedMotion = useCallback(() => {
    const next = !reducedMotion;
    setReducedMotion(next);
    if (!doc) return;
    pushLocalAndApply(
      applyLocalLookAndDensity(doc, {
        look,
        density,
        reducedMotion: next,
        muteDecorativeSfx,
      }),
      next ? "Reduced motion on" : "Reduced motion off",
    );
  }, [density, doc, look, muteDecorativeSfx, pushLocalAndApply, reducedMotion]);

  const handleToggleMuteSfx = useCallback(() => {
    const next = !muteDecorativeSfx;
    setMuteDecorativeSfx(next);
    if (!doc) return;
    pushLocalAndApply(
      applyLocalLookAndDensity(doc, {
        look,
        density,
        reducedMotion,
        muteDecorativeSfx: next,
      }),
      next ? "Decorative SFX muted" : "Decorative SFX unmuted",
    );
  }, [density, doc, look, muteDecorativeSfx, pushLocalAndApply, reducedMotion]);

  const handleUndo = useCallback(async () => {
    if (!isDemo && runId) {
      setBusy(true);
      try {
        const res = await undoEditRun(runId);
        if (res.document) {
          onApplyDoc(res.document);
          setStatusNote("Reverted to previous snapshot");
          return;
        }
      } catch {
        // Fall through to local history stack.
      } finally {
        setBusy(false);
      }
    }
    if (localHistory.length > 0) {
      const prevDoc = localHistory[localHistory.length - 1];
      setLocalHistory((prev) => prev.slice(0, -1));
      onApplyDoc(prevDoc);
      setStatusNote("Undid last Look change");
    } else {
      onApplyDoc(null);
      setStatusNote("Reset to base document");
    }
  }, [isDemo, localHistory, onApplyDoc, runId]);

  const graphicCount = Array.isArray(doc?.meta?.style_overrides?.graphics)
    ? doc.meta.style_overrides.graphics.length
    : 0;

  return (
    <section className="rounded-xl border border-white/[0.08] bg-[#0E0F13]">
      <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3">
        <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[#C9CAD0]">
          <SlidersHorizontal className="size-3.5 text-[#E7B84B]" /> Look &amp; Motion
        </h2>
        <button
          type="button"
          onClick={handleUndo}
          disabled={busy || !doc}
          className="inline-flex items-center gap-1 rounded border border-white/10 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-[#C9CAD0] transition hover:bg-white/5 hover:text-white disabled:opacity-40"
          aria-label="Undo last look change"
        >
          {busy ? <Loader2 className="size-2.5 animate-spin" /> : <Undo2 className="size-2.5" />}
          Undo
        </button>
      </div>

      <div className="space-y-3.5 p-4">
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[10px] text-[#8B8D95]">
            <span>Audition Look</span>
            <span className="font-mono text-[9px] text-amber-200/80">{graphicCount} cues</span>
          </div>
          <div className="grid grid-cols-3 gap-1 rounded-lg border border-white/10 bg-white/[0.03] p-1">
            {LOOK_OPTIONS.map((opt) => {
              const active = look === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => void handleSelectLook(opt.id)}
                  disabled={busy || !doc}
                  className={`rounded-md px-2 py-1.5 text-[11px] font-medium transition ${
                    active
                      ? "bg-[#E7B84B] font-semibold text-black"
                      : "text-[#9A9CA3] hover:bg-white/[0.05] hover:text-white"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] text-[#8B8D95]">
            <label htmlFor="edit-density-slider">Graphic density</label>
            <span className="font-mono tabular-nums text-[#E8E6DF]">{Math.round(density * 100)}%</span>
          </div>
          <input
            id="edit-density-slider"
            type="range"
            min={0}
            max={100}
            step={5}
            value={Math.round(density * 100)}
            disabled={!doc}
            onChange={(e) => handleDensityChange(Number(e.target.value) / 100)}
            className="h-1.5 w-full cursor-pointer accent-[#E7B84B]"
          />
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            role="switch"
            aria-checked={reducedMotion}
            onClick={handleToggleReducedMotion}
            disabled={!doc}
            className={`flex items-center justify-center gap-1.5 rounded-lg border px-2.5 py-2 text-[10px] font-medium transition ${
              reducedMotion
                ? "border-amber-300/40 bg-amber-300/15 text-amber-200"
                : "border-white/10 bg-white/[0.03] text-[#9A9CA3] hover:text-white"
            }`}
          >
            <Waves className="size-3" />
            <span>Reduced motion</span>
          </button>

          <button
            type="button"
            role="switch"
            aria-checked={muteDecorativeSfx}
            onClick={handleToggleMuteSfx}
            disabled={!doc}
            className={`flex items-center justify-center gap-1.5 rounded-lg border px-2.5 py-2 text-[10px] font-medium transition ${
              muteDecorativeSfx
                ? "border-amber-300/40 bg-amber-300/15 text-amber-200"
                : "border-white/10 bg-white/[0.03] text-[#9A9CA3] hover:text-white"
            }`}
          >
            <VolumeX className="size-3" />
            <span>Mute SFX</span>
          </button>
        </div>

        {statusNote && (
          <p className="font-mono text-[10px] text-emerald-300/85">{statusNote}</p>
        )}
      </div>
    </section>
  );
}
