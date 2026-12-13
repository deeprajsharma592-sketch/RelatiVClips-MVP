"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  Check,
  Film,
  Link2,
  Loader2,
  Palette,
  Sparkles,
  Upload,
  X,
  ArrowUpRight,
} from "lucide-react";
import type {
  Clip,
  FormatBlueprint,
  FormatStyleId,
  FormatStyleOverrides,
} from "@/types";
import {
  analyzeReferenceFormat,
  applyCopiedFormatToRun,
  FORMAT_MAX_UPLOAD_BYTES,
  getFormatTaskStatus,
} from "@/lib/api";
import { PRIMARY_STYLE_META } from "@/lib/edit-composition";
import { readEditDocument, type EditDocument } from "@/lib/edit-document";

export const COPIED_FORMAT_STORAGE_PREFIX = "relativ:copied-format:";

export interface CopiedFormatAppliedResult {
  style: FormatStyleId;
  styleOverrides: FormatStyleOverrides;
  blueprint: FormatBlueprint;
  document?: EditDocument;
}

export interface CopyFormatModalProps {
  isOpen: boolean;
  onClose: () => void;
  clip: Clip | null;
  runId?: string | null;
  currentDoc?: EditDocument | null;
  onApplied?: (result: CopiedFormatAppliedResult) => void;
  onOpenStudio?: (clip: Clip) => void;
  inStudio?: boolean;
}

type InputTab = "upload" | "url";
type QueueStepStatus = "pending" | "active" | "done" | "error";

const QUEUE_STEP_LABELS = [
  "Extracting cuts & color grade",
  "Mapping P1/P2/P3 tokens",
  "Updating edit.json",
  "Ready to preview & approve",
] as const;

function computeShotsPerMin(blueprint: FormatBlueprint): string {
  const { pacing, duration_s } = blueprint;
  const raw =
    typeof pacing.shots_per_min === "number"
      ? pacing.shots_per_min
      : typeof pacing.cuts_per_min === "number"
        ? pacing.cuts_per_min
        : typeof pacing.shot_count === "number" && duration_s > 0
          ? (pacing.shot_count / duration_s) * 60
          : null;
  if (raw === null || !Number.isFinite(raw)) return "—";
  return `${raw.toFixed(1)} / min`;
}

function buildLocalAppliedDocument(
  baseDoc: EditDocument,
  blueprint: FormatBlueprint,
): EditDocument {
  const style = blueprint.recommended_style;
  const overrides = blueprint.style_overrides;
  return readEditDocument(
    {
      ...baseDoc,
      style,
      captions: baseDoc.captions.map((caption) => ({ ...caption, style })),
      meta: {
        ...(baseDoc.meta || {}),
        style_overrides: overrides,
      },
    },
    baseDoc.clip_id,
  ).doc;
}

function stashAppliedFormat(
  clipId: string,
  result: CopiedFormatAppliedResult,
): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(
      `${COPIED_FORMAT_STORAGE_PREFIX}${clipId}`,
      JSON.stringify(result),
    );
  } catch {
    // Ignore storage quota / private-browsing failures.
  }
}

export default function CopyFormatModal({
  isOpen,
  onClose,
  clip,
  runId,
  currentDoc,
  onApplied,
  onOpenStudio,
  inStudio = false,
}: CopyFormatModalProps) {
  const router = useRouter();
  const [tab, setTab] = useState<InputTab>("upload");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileDurationWarning, setFileDurationWarning] = useState<string | null>(null);
  const [referenceUrl, setReferenceUrl] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [applied, setApplied] = useState(false);
  const [appliedResult, setAppliedResult] = useState<CopiedFormatAppliedResult | null>(null);
  const [formatTaskId, setFormatTaskId] = useState<string | null>(null);
  const [analysisPhase, setAnalysisPhase] = useState<"idle" | "extracting" | "mapping" | "ready">("idle");
  const [blueprint, setBlueprint] = useState<FormatBlueprint | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const cancelledRef = useRef(false);

  useEffect(() => {
    if (!isOpen) {
      cancelledRef.current = true;
      return;
    }
    cancelledRef.current = false;
    setError(null);
    setApplied(false);
    setAppliedResult(null);
    setBlueprint(null);
    setFormatTaskId(null);
    setAnalysisPhase("idle");
    setSelectedFile(null);
    setFileDurationWarning(null);
    setReferenceUrl("");
    setAnalyzing(false);
    setApplying(false);
  }, [isOpen, clip?.clip_id]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  const handleFilePicked = useCallback((file: File | null) => {
    setError(null);
    setFileDurationWarning(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const lower = file.name.toLowerCase();
    const validType =
      file.type === "video/mp4" ||
      file.type === "video/quicktime" ||
      lower.endsWith(".mp4") ||
      lower.endsWith(".mov");
    if (!validType) {
      setError("Please upload an MP4 or MOV reference video.");
      return;
    }
    if (file.size > FORMAT_MAX_UPLOAD_BYTES) {
      setError("Reference video must be 100 MB or smaller.");
      return;
    }
    setSelectedFile(file);

    // Non-blocking client duration check for <= 60s guidance.
    const probeUrl = URL.createObjectURL(file);
    const probe = document.createElement("video");
    probe.preload = "metadata";
    probe.onloadedmetadata = () => {
      const dur = probe.duration;
      URL.revokeObjectURL(probeUrl);
      if (Number.isFinite(dur) && dur > 60) {
        setFileDurationWarning(`This clip is ${Math.round(dur)}s long — only the first 60s are analyzed.`);
      }
    };
    probe.onerror = () => URL.revokeObjectURL(probeUrl);
    probe.src = probeUrl;
  }, []);

  const handleAnalyze = useCallback(async () => {
    if (analyzing) return;
    if (tab === "upload" && !selectedFile) {
      setError("Choose an MP4 or MOV reference video first.");
      return;
    }
    if (tab === "url" && !referenceUrl.trim()) {
      setError("Paste a YouTube, Shorts, Reels, or TikTok URL first.");
      return;
    }

    setError(null);
    setBlueprint(null);
    setApplied(false);
    setAppliedResult(null);
    setAnalyzing(true);
    setAnalysisPhase("extracting");

    try {
      const init = await analyzeReferenceFormat(
        tab === "upload"
          ? { file: selectedFile! }
          : { referenceUrl: referenceUrl.trim() },
      );
      if (cancelledRef.current) return;
      setFormatTaskId(init.task_id);

      if (init.blueprint) {
        setBlueprint(init.blueprint);
        setAnalysisPhase("ready");
        setAnalyzing(false);
        return;
      }

      setAnalysisPhase("mapping");
      for (let attempt = 0; attempt < 90; attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        if (cancelledRef.current) return;

        const status = await getFormatTaskStatus(init.task_id);
        if (cancelledRef.current) return;

        if (typeof status.progress === "number" && status.progress < 45) {
          setAnalysisPhase("extracting");
        } else {
          setAnalysisPhase("mapping");
        }

        const normalized = status.status.toLowerCase();
        if (normalized === "failed" || normalized === "error") {
          throw new Error(status.error || "Reference analysis failed.");
        }
        if (status.blueprint && ["complete", "completed", "ready", "done"].includes(normalized)) {
          setBlueprint(status.blueprint);
          setAnalysisPhase("ready");
          setAnalyzing(false);
          return;
        }
      }
      throw new Error("Reference analysis timed out. Please try again.");
    } catch (err) {
      if (cancelledRef.current) return;
      setError(err instanceof Error ? err.message : "Could not analyze reference video.");
      setAnalysisPhase("idle");
      setAnalyzing(false);
    }
  }, [analyzing, referenceUrl, selectedFile, tab]);

  const applyFormat = useCallback(async (): Promise<CopiedFormatAppliedResult | null> => {
    if (!clip || !blueprint) return null;
    if (applied && appliedResult) return appliedResult;

    setError(null);
    setApplying(true);

    const targetRunId = runId || clip.task_id || clip.clip_id;
    const isDemoClip = clip.clip_id.startsWith("demo");

    try {
      let result: CopiedFormatAppliedResult;
      if (isDemoClip && currentDoc) {
        const merged = buildLocalAppliedDocument(currentDoc, blueprint);
        result = {
          style: blueprint.recommended_style,
          styleOverrides: blueprint.style_overrides,
          blueprint,
          document: merged,
        };
      } else {
        const res = await applyCopiedFormatToRun(targetRunId, {
          taskId: formatTaskId || undefined,
          blueprint,
          clipId: clip.clip_id,
        });
        const parsedDoc = res.document
          ? readEditDocument(res.document, clip.clip_id).doc
          : currentDoc
            ? buildLocalAppliedDocument(currentDoc, blueprint)
            : undefined;
        result = {
          style: res.style || blueprint.recommended_style,
          styleOverrides: res.style_overrides || blueprint.style_overrides,
          blueprint: res.blueprint || blueprint,
          document: parsedDoc,
        };
      }

      stashAppliedFormat(clip.clip_id, result);
      setApplied(true);
      setAppliedResult(result);
      onApplied?.(result);
      return result;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update edit.json with copied format.");
      return null;
    } finally {
      setApplying(false);
    }
  }, [applied, appliedResult, blueprint, clip, currentDoc, formatTaskId, onApplied, runId]);

  const handleApplyToPreview = useCallback(async () => {
    const res = await applyFormat();
    if (res && inStudio) {
      onClose();
    }
  }, [applyFormat, inStudio, onClose]);

  const handleOpenInStudio = useCallback(async () => {
    if (!clip) return;
    if (blueprint && !applied) {
      const res = await applyFormat();
      if (!res) return;
    }
    onClose();
    if (onOpenStudio) {
      onOpenStudio(clip);
    } else {
      router.push(`/editor/${encodeURIComponent(clip.clip_id)}`);
    }
  }, [applied, applyFormat, blueprint, clip, onClose, onOpenStudio, router]);

  if (!isOpen || !clip) return null;

  const stepStatuses: QueueStepStatus[] = (() => {
    if (applied) return ["done", "done", "done", "done"];
    if (applying) return ["done", "done", "active", "pending"];
    if (blueprint || analysisPhase === "ready") return ["done", "done", "pending", "pending"];
    if (analysisPhase === "mapping") return ["done", "active", "pending", "pending"];
    if (analysisPhase === "extracting") return ["active", "pending", "pending", "pending"];
    return ["pending", "pending", "pending", "pending"];
  })();

  const matchedMeta = blueprint
    ? PRIMARY_STYLE_META[blueprint.recommended_style] || PRIMARY_STYLE_META.p1
    : null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="copy-format-title"
    >
      <div
        onClick={onClose}
        className="fixed inset-0 bg-black/80 backdrop-blur-md cursor-pointer"
        aria-hidden="true"
      />

      <div className="relative z-10 w-full max-w-xl rounded-2xl border border-[#141519]/10 bg-white p-6 text-[#141519] shadow-[0_28px_80px_rgba(20,21,25,0.24)] font-sans">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[#141519]/10 pb-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.14em] text-amber-700">
              <Sparkles className="size-3" />
              <span>Next Step · Copy Video Format</span>
            </div>
            <h2 id="copy-format-title" className="mt-1 truncate text-base font-semibold text-[#141519]">
              Match pacing, grade &amp; style to {clip.viral_title || `Clip ${clip.clip_id}`}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close copy format modal"
            className="rounded-lg p-1.5 text-[#666E7D] transition hover:bg-[#141519]/[0.06] hover:text-[#141519] cursor-pointer"
          >
            <X className="size-4" />
          </button>
        </div>

        {/* Input tabs */}
        <div className="mt-4 grid grid-cols-2 gap-1.5 rounded-xl border border-[#141519]/10 bg-[#F3EFE6] p-1">
          <button
            type="button"
            onClick={() => { setTab("upload"); setError(null); }}
            className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition cursor-pointer ${
              tab === "upload"
                ? "bg-white text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.08)]"
                : "text-[#666E7D] hover:text-[#141519]"
            }`}
          >
            <Upload className="size-3.5" />
            <span>Upload MP4 / MOV</span>
          </button>
          <button
            type="button"
            onClick={() => { setTab("url"); setError(null); }}
            className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition cursor-pointer ${
              tab === "url"
                ? "bg-white text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.08)]"
                : "text-[#666E7D] hover:text-[#141519]"
            }`}
          >
            <Link2 className="size-3.5" />
            <span>Paste YouTube / short URL</span>
          </button>
        </div>

        {/* Input panel */}
        <div className="mt-4">
          {tab === "upload" ? (
            <div>
              <input
                ref={fileInputRef}
                type="file"
                accept="video/mp4,video/quicktime,.mp4,.mov"
                className="hidden"
                onChange={(event) => handleFilePicked(event.target.files?.[0] || null)}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(event) => { event.preventDefault(); setIsDragging(true); }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setIsDragging(false);
                  handleFilePicked(event.dataTransfer.files?.[0] || null);
                }}
                className={`flex w-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-4 py-6 text-center transition cursor-pointer ${
                  isDragging
                    ? "border-[#2546D8]/50 bg-[#2546D8]/[0.05]"
                    : "border-[#141519]/15 bg-[#FAF8F3] hover:border-[#141519]/25 hover:bg-[#F6F3EC]"
                }`}
              >
                <Film className="size-5 text-amber-600" />
                {selectedFile ? (
                  <>
                    <span className="text-xs font-medium text-[#141519]">{selectedFile.name}</span>
                    <span className="font-mono text-[10px] text-[#666E7D]">
                      {(selectedFile.size / (1024 * 1024)).toFixed(1)} MB · click to replace
                    </span>
                  </>
                ) : (
                  <>
                    <span className="text-xs font-medium text-[#141519]">
                      Drop a reference MP4/MOV or click to browse
                    </span>
                    <span className="font-mono text-[10px] text-[#8A919E]">
                      Up to 60s · max 100 MB · cuts, color grade &amp; caption cadence
                    </span>
                  </>
                )}
              </button>
              {fileDurationWarning && (
                <p className="mt-2 text-[11px] text-amber-700">{fileDurationWarning}</p>
              )}
            </div>
          ) : (
            <div className="space-y-2">
              <label htmlFor="copy-format-url" className="block font-mono text-[10px] uppercase tracking-[0.12em] text-[#666E7D]">
                Reference Short or YouTube URL
              </label>
              <input
                id="copy-format-url"
                type="url"
                value={referenceUrl}
                onChange={(event) => setReferenceUrl(event.target.value)}
                placeholder="https://www.youtube.com/shorts/..."
                className="w-full rounded-xl border border-[#141519]/12 bg-white px-3.5 py-2.5 text-xs text-[#141519] placeholder:text-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
              />
            </div>
          )}

          <button
            type="button"
            onClick={handleAnalyze}
            disabled={analyzing || (tab === "upload" ? !selectedFile : !referenceUrl.trim())}
            className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#141519] px-4 py-2.5 text-xs font-bold text-[#FAF8F3] transition hover:bg-[#2546D8] disabled:cursor-not-allowed disabled:opacity-45 cursor-pointer"
          >
            {analyzing ? (
              <>
                <Loader2 className="size-3.5 animate-spin" />
                <span>Analyzing reference format…</span>
              </>
            ) : (
              <>
                <Sparkles className="size-3.5" />
                <span>{blueprint ? "Re-analyze Reference" : "Analyze Reference Format"}</span>
              </>
            )}
          </button>
        </div>

        {/* Task-queue step readout */}
        {(analyzing || blueprint || applying || applied) && (
          <div className="mt-4 rounded-xl border border-[#141519]/10 bg-[#FAF8F3] px-4 py-3">
            <div className="mb-2 flex items-center justify-between font-mono text-[9px] uppercase tracking-[0.14em] text-[#8A919E]">
              <span>Format Queue</span>
              <span>{applied ? "Preview ready · no render queued" : "Live edit.json preview only"}</span>
            </div>
            <ol className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {QUEUE_STEP_LABELS.map((label, index) => {
                const status = stepStatuses[index];
                return (
                  <li key={label} className="flex items-center gap-2 text-[11px]">
                    <span
                      className={`grid size-4 shrink-0 place-items-center rounded-full border font-mono text-[9px] ${
                        status === "done"
                          ? "border-emerald-600/35 bg-emerald-50 text-emerald-700"
                          : status === "active"
                            ? "border-amber-600/35 bg-amber-50 text-amber-700"
                            : "border-[#141519]/10 bg-white text-[#8A919E]"
                      }`}
                    >
                      {status === "done" ? (
                        <Check className="size-2.5" />
                      ) : status === "active" ? (
                        <Loader2 className="size-2.5 animate-spin" />
                      ) : (
                        index + 1
                      )}
                    </span>
                    <span
                      className={
                        status === "done"
                          ? "text-[#323741]"
                          : status === "active"
                            ? "text-amber-700 font-medium"
                            : "text-[#8A919E]"
                      }
                    >
                      {index + 1}. {label}
                    </span>
                  </li>
                );
              })}
            </ol>
          </div>
        )}

        {/* Blueprint summary card */}
        {blueprint && matchedMeta && (
          <div
            className="mt-4 rounded-xl border border-amber-600/25 bg-amber-50 p-4 space-y-3"
            data-testid="format-blueprint-card"
          >
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-lg border border-[#141519]/10 bg-white px-3 py-2">
                <div className="font-mono text-[9px] uppercase tracking-[0.12em] text-[#666E7D]">
                  Shots / min
                </div>
                <div className="mt-1 text-xs font-semibold text-[#141519]">
                  {computeShotsPerMin(blueprint)}
                </div>
              </div>
              <div className="rounded-lg border border-[#141519]/10 bg-white px-3 py-2">
                <div className="font-mono text-[9px] uppercase tracking-[0.12em] text-[#666E7D]">
                  Detected Look
                </div>
                <div className="mt-1 flex items-center gap-1 truncate text-xs font-semibold text-[#141519]">
                  <Palette className="size-3 shrink-0 text-amber-600" />
                  <span className="truncate">
                    {blueprint.grade?.look || "Balanced"}
                    {blueprint.grade?.tone ? ` · ${blueprint.grade.tone}` : ""}
                  </span>
                </div>
              </div>
              <div className="rounded-lg border border-[#141519]/10 bg-white px-3 py-2">
                <div className="font-mono text-[9px] uppercase tracking-[0.12em] text-[#666E7D]">
                  Matched Style
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-xs font-semibold text-amber-800">
                  <span className="rounded border border-amber-600/30 bg-amber-100 px-1 py-0.5 font-mono text-[9px]">
                    {matchedMeta.badge}
                  </span>
                  <span className="truncate">{matchedMeta.label}</span>
                </div>
              </div>
            </div>

            <p className="text-xs leading-relaxed text-[#4B5260]">
              {blueprint.match_reason}
            </p>
          </div>
        )}

        {error && (
          <p role="alert" className="mt-3 flex items-start gap-2 rounded-xl border border-rose-600/25 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
            <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
            <span>{error}</span>
          </p>
        )}

        {/* Footer actions */}
        {blueprint && (
          <div className="mt-5 flex flex-wrap items-center justify-end gap-2.5 border-t border-[#141519]/10 pt-4">
            <button
              type="button"
              onClick={handleApplyToPreview}
              disabled={applying}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#141519] px-4 py-2.5 text-xs font-bold text-[#FAF8F3] transition hover:bg-[#2546D8] disabled:opacity-50 cursor-pointer"
            >
              {applying ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : applied ? (
                <Check className="size-3.5" />
              ) : (
                <Sparkles className="size-3.5" />
              )}
              <span>{applied ? "Applied to Studio Preview" : "Apply to Studio Preview"}</span>
            </button>

            {!inStudio && (
              <button
                type="button"
                onClick={handleOpenInStudio}
                disabled={applying}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-[#141519]/12 bg-[#FAF8F3] px-4 py-2.5 text-xs font-semibold text-[#141519] transition hover:bg-[#F1EDE3] disabled:opacity-50 cursor-pointer"
              >
                <span>Open in Studio</span>
                <ArrowUpRight className="size-3.5" />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
