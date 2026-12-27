"use client";

/**
 * Studio editor shell: proxy-first player, live stage feed, layer toggles,
 * style presets and the one-shot export button.
 *
 * All edits happen on the in-memory edit.json handed to the preview and to the
 * export call. Layer toggles are view state; style changes rewrite
 * captions[].style in that document.
 */

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  ChevronRight,
  CircleAlert,
  Download,
  Layers,
  Loader2,
  Palette,
  Pause,
  Play,
  RotateCcw,
  Signal,
  Sparkles,
} from "lucide-react";
import type { Clip, FormatStyleOverrides } from "@/types";
import { apiPath } from "@/lib/apiBase";
import { useDirectMediaUrl } from "@/lib/directMedia";
import {
  gradeFilterForDocument,
  resolvePreviewLayersForSource,
  resolveStyleMeta,
  timelineBands,
  type TimelineBand,
} from "@/lib/edit-composition";
import {
  documentLayers,
  formatEditTime,
  type EditDocument,
  type EditLayer,
  type EditStyleId,
} from "@/lib/edit-document";
import {
  editRenderDownloadUrl,
  exportEditRender,
  watchEditRender,
  idempotencyKeyFor,
  isEditRenderComplete,
  isEditRenderFailed,
  recordEditCorrections,
  recordEditSignal,
  type EditRenderStatus,
} from "@/lib/edit-api";
import { useEditFeed, type LayerStatus } from "@/hooks/useEditFeed";
import {
  enqueuePreference,
  flushPreferenceQueue,
  readPreferenceQueue,
} from "@/lib/preferences";
import { transportLabel } from "@/lib/stage-events";
import { EditLookControls } from "./EditLookControls";
import CopyFormatModal, {
  COPIED_FORMAT_STORAGE_PREFIX,
  type CopiedFormatAppliedResult,
} from "@/components/CopyFormatModal";
import RemotionEditPreview, { type CompositionHandle } from "./RemotionEditPreview";

const LAYER_COPY: Record<EditLayer, { title: string; body: string }> = {
  layout: { title: "Layout", body: "Crop, stack and blur-fit panels" },
  captions: { title: "Captions", body: "Word groups, emphasis and animation" },
  hero: { title: "Text behind", body: "Hero words and QC-approved subject matte" },
  fx: { title: "Camera FX", body: "Seeded shake and punch zoom" },
  sfx: { title: "SFX cues", body: "Timed sound cues from the edit" },
};

const BAND_STYLE: Record<TimelineBand["kind"], string> = {
  layout: "bg-sky-400/70",
  caption: "bg-amber-300/80",
  hero: "bg-fuchsia-400/80",
  fx: "bg-rose-400/70",
  sfx: "bg-emerald-400/70",
};

const STATUS_COPY: Record<LayerStatus | "demo", string> = {
  live: "from server",
  draft: "local draft",
  missing: "not received",
  demo: "in document",
};

interface ExportRecord {
  jobId: string;
  endpoint: string;
  fallback: boolean;
  at: number;
}

function normalizeAssetUrl(value?: string | null): string | undefined {
  if (!value) return undefined;
  if (/^https?:\/\//i.test(value)) return value;
  return value.startsWith("/api/proxy/") ? value : apiPath(value.startsWith("/") ? value : `/${value}`);
}

function readStoredExport(clipId: string): ExportRecord | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(`relativ:edit-export:${clipId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as ExportRecord;
    return parsed && typeof parsed.jobId === "string" ? parsed : null;
  } catch {
    return null;
  }
}

type FormatOverrideState =
  | {
      mode: "applied";
      style: EditStyleId;
      styleOverrides: FormatStyleOverrides;
      doc?: EditDocument;
    }
  | {
      mode: "reset";
      aiStyle?: EditStyleId;
    }
  | null;

export default function EditStudio({
  clip,
  demoDoc,
  demoSource,
  initialTime = 0,
  initialPaused = false,
}: {
  clip: Clip;
  demoDoc?: EditDocument;
  demoSource?: string;
  initialTime?: number;
  initialPaused?: boolean;
}) {
  const isDemo = Boolean(demoDoc);
  const directUrl = useDirectMediaUrl(isDemo ? null : clip.clip_id);
  const proxyUrl = normalizeAssetUrl(clip.download_url) || (clip.clip_id ? apiPath(`/download/${clip.clip_id}`) : null);
  const fallbackSourceUrl = isDemo ? demoSource || null : directUrl || proxyUrl;
  const feedClip = useMemo(
    () => (isDemo && demoDoc ? { ...clip, clip_id: demoDoc.clip_id, duration_s: demoDoc.duration } : clip),
    [clip, demoDoc, isDemo],
  );
  const feed = useEditFeed(feedClip, { sourceUrl: fallbackSourceUrl, enabled: !isDemo });
  const sourceUrl = isDemo ? demoSource || null : feed.cleanSourceUrl || directUrl || proxyUrl;
  const hasCleanSource = Boolean(isDemo || feed.cleanSourceUrl);
  const [demoEdit, setDemoEdit] = useState<EditDocument | null>(demoDoc || null);
  const liveDoc = (isDemo ? demoEdit : feed.doc) as EditDocument;

  const [copyFormatOpen, setCopyFormatOpen] = useState(false);
  const [formatOverride, setFormatOverride] = useState<FormatOverrideState>(null);
  const [lookDocOverride, setLookDocOverride] = useState<EditDocument | null>(null);
  const baseAiStyleRef = useRef<EditStyleId | undefined>(undefined);
  const [layers, setLayers] = useState<Record<EditLayer, boolean>>({
    layout: true,
    captions: true,
    hero: true,
    fx: true,
    sfx: true,
  });
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(Math.max(0.5, liveDoc.duration));
  const [playing, setPlaying] = useState(false);
  const [preferenceCount, setPreferenceCount] = useState(0);
  const [queued, setQueued] = useState(false);
  const [exportRecord, setExportRecord] = useState<ExportRecord | null>(null);
  const [exportStatus, setExportStatus] = useState<EditRenderStatus | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [editorMode, setEditorMode] = useState<"studio" | "preview">("studio");
  const [editBriefNote, setEditBriefNote] = useState<{ prompt: string; tier?: string; referenceLabel?: string | null } | null>(null);
  const previewRef = useRef<CompositionHandle>(null);
  const didSeekInitial = useRef(false);

  const studioUrl = useMemo(() => {
    const params = new URLSearchParams();
    params.set("embed", "1");
    params.set("title", clip.viral_title || `Clip ${clip.clip_id}`);
    if (sourceUrl) {
      const resolved =
        typeof window !== "undefined" && sourceUrl.startsWith("/")
          ? `${window.location.origin}${sourceUrl}`
          : sourceUrl;
      params.set("src", resolved);
    }
    return `/studio-editor/index.html?${params.toString()}`;
  }, [clip.clip_id, clip.viral_title, sourceUrl]);

  const posterUrl = normalizeAssetUrl(clip.thumbnail_url) || (clip.clip_id ? apiPath(`/thumbnail/${clip.clip_id}`) : undefined);

  useEffect(() => {
    if (!liveDoc?.meta?.style_overrides && liveDoc?.style) {
      baseAiStyleRef.current = liveDoc.style;
    }
  }, [liveDoc?.meta?.style_overrides, liveDoc?.style]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const briefRaw = window.sessionStorage.getItem(`relativ:edit-brief:${clip.clip_id}`);
      if (briefRaw) {
        const parsedBrief = JSON.parse(briefRaw) as { prompt?: string; tier?: string; referenceLabel?: string | null };
        if (parsedBrief?.prompt) {
          queueMicrotask(() =>
            setEditBriefNote({
              prompt: parsedBrief.prompt!,
              tier: parsedBrief.tier,
              referenceLabel: parsedBrief.referenceLabel,
            }),
          );
        }
      }
      const raw = window.sessionStorage.getItem(`${COPIED_FORMAT_STORAGE_PREFIX}${clip.clip_id}`);
      if (!raw) return;
      const parsed = JSON.parse(raw) as CopiedFormatAppliedResult;
      if (parsed && parsed.style && parsed.styleOverrides) {
        queueMicrotask(() =>
          setFormatOverride({
            mode: "applied",
            style: parsed.style,
            styleOverrides: parsed.styleOverrides,
            doc: parsed.document,
          }),
        );
      }
    } catch {
      // Ignore invalid stored handoff state.
    }
  }, [clip.clip_id]);

  const displayDoc = useMemo<EditDocument>(() => {
    if (!liveDoc) return liveDoc;
    let nextDoc: EditDocument = liveDoc;
    if (formatOverride?.mode === "applied") {
      const base = formatOverride.doc ? { ...liveDoc, ...formatOverride.doc } : liveDoc;
      nextDoc = {
        ...base,
        style: formatOverride.style,
        captions: base.captions.map((caption) => ({ ...caption, style: formatOverride.style })),
        meta: {
          ...(base.meta || {}),
          style_overrides: formatOverride.styleOverrides,
        },
      };
    } else if (formatOverride?.mode === "reset") {
      const restMeta = { ...(liveDoc.meta || {}) };
      delete restMeta.style_overrides;
      const restoredStyle = formatOverride.aiStyle || liveDoc.style;
      nextDoc = {
        ...liveDoc,
        ...(restMeta ? { meta: restMeta } : {}),
        ...(restoredStyle
          ? {
              style: restoredStyle,
              captions: liveDoc.captions.map((caption) => ({ ...caption, style: restoredStyle })),
            }
          : {}),
      };
    }
    const effectiveDoc = lookDocOverride ?? nextDoc;
    return {
      ...effectiveDoc,
      // The effect switch changes edit JSON only. Preview updates instantly;
      // the final MP4 is still rendered once, on approve/download.
      hero_text: effectiveDoc.hero_text.map((hero) => ({ ...hero, enabled: layers.hero && hero.enabled })),
    };
  }, [formatOverride, layers.hero, liveDoc, lookDocOverride]);

  const previewLayerResolution = useMemo(
    () =>
      displayDoc
        ? resolvePreviewLayersForSource(displayDoc, {
            hasCleanSource,
            isDemo,
            requestedLayers: layers,
          })
        : { layers, bakedLayersDisabled: false },
    [displayDoc, hasCleanSource, isDemo, layers],
  );

  const previewLayerResolution = useMemo(
    () =>
      displayDoc
        ? resolvePreviewLayersForSource(displayDoc, {
            hasCleanSource,
            isDemo,
            requestedLayers: layers,
          })
        : { layers, bakedLayersDisabled: false },
    [displayDoc, hasCleanSource, isDemo, layers],
  );

  const activeStyle =
    displayDoc?.meta?.style_overrides?.style ||
    displayDoc?.style ||
    displayDoc?.captions.find((caption) => caption.style)?.style ||
    "p1";
  const styleMeta = resolveStyleMeta(activeStyle);
  const activeStyleOverrides = displayDoc?.meta?.style_overrides;
  const activeGrade = activeStyleOverrides?.grade;
  const activeGradeCss = gradeFilterForDocument(displayDoc);

  const bandList = useMemo(() => (displayDoc ? timelineBands(displayDoc) : []), [displayDoc]);
  const effectiveDuration = Math.max(0.5, duration || displayDoc?.duration || 1);

  const displayClipId = displayDoc?.clip_id;
  const displayDuration = displayDoc?.duration;

  useEffect(() => {
    if (!displayClipId || displayDuration === undefined) return;
    queueMicrotask(() => {
      setDuration(Math.max(0.5, displayDuration));
      setCurrentTime(0);
      previewRef.current?.seek(0);
    });
  }, [displayClipId, displayDuration]);

  useEffect(() => {
    queueMicrotask(() => setPreferenceCount(readPreferenceQueue().length));
    void flushPreferenceQueue().then((result) => setPreferenceCount(result.remaining));
    const onOnline = () => void flushPreferenceQueue().then((result) => setPreferenceCount(result.remaining));
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, []);

  useEffect(() => {
    queueMicrotask(() => {
      setExportRecord(readStoredExport(clip.clip_id));
      setExportStatus(null);
    });
  }, [clip.clip_id]);

  useEffect(() => {
    if (!exportRecord || exportRecord.fallback || exportRecord.endpoint !== "edit/render") return;
    return watchEditRender(exportRecord.jobId, setExportStatus);
  }, [exportRecord]);

  useEffect(() => {
    if (didSeekInitial.current || !displayDoc || initialTime <= 0) return;
    const timer = window.setTimeout(() => {
      if (!previewRef.current) return;
      didSeekInitial.current = true;
      previewRef.current.seek(initialTime);
      if (initialPaused) previewRef.current.pause();
    }, 250);
    return () => window.clearTimeout(timer);
  }, [displayDoc, initialPaused, initialTime]);

  const seek = useCallback((time: number) => {
    previewRef.current?.seek(time);
  }, []);

  const togglePlay = useCallback(() => {
    previewRef.current?.toggle();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.matches("input, textarea, select, button[contenteditable=true]")) return;
      if (event.code === "Space") {
        event.preventDefault();
        togglePlay();
      } else if (event.key === "ArrowLeft" || event.key.toLowerCase() === "j") {
        previewRef.current?.seekRelative(-1);
      } else if (event.key === "ArrowRight" || event.key.toLowerCase() === "l") {
        previewRef.current?.seekRelative(1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [togglePlay]);

  const logPreference = useCallback(
    (signal: Parameters<typeof enqueuePreference>[0]) => {
      enqueuePreference(signal);
      setPreferenceCount(readPreferenceQueue().length);
      void flushPreferenceQueue().then((result) => setPreferenceCount(result.remaining));
    },
    [],
  );

  const toggleLayer = useCallback(
    (layer: EditLayer) => {
      const next = !layers[layer];
      setLayers((previous) => ({ ...previous, [layer]: next }));
      logPreference({
        clip_id: clip.clip_id,
        kind: "layer_toggle",
        target: layer,
        enabled: next,
      });
      // A toggle is instant: rebuild the paused timeline and keep the frame.
      previewRef.current?.seek(previewRef.current.getTime());
    },
    [clip.clip_id, layers, logPreference],
  );

  const liveDocStyle = liveDoc?.style;

  const handleCopyFormatApplied = useCallback(
    (result: CopiedFormatAppliedResult) => {
      if (!baseAiStyleRef.current && liveDocStyle) {
        baseAiStyleRef.current = liveDocStyle;
      }
      setFormatOverride({
        mode: "applied",
        style: result.style,
        styleOverrides: result.styleOverrides,
        doc: result.document,
      });
      if (isDemo) {
        setDemoEdit((previous) => {
          if (!previous) return previous;
          const base = result.document ? { ...previous, ...result.document } : previous;
          return {
            ...base,
            style: result.style,
            captions: base.captions.map((caption) => ({ ...caption, style: result.style })),
            meta: {
              ...(base.meta || {}),
              style_overrides: result.styleOverrides,
            },
          };
        });
      } else {
        feed.refetch();
        // The ledger is the product's memory: record the diff on the same save
        // that changes the document. Failures never block the editor.
        const after = {
          ...displayDoc,
          ...(result.document || {}),
          style: result.style,
          meta: {
            ...(displayDoc.meta || {}),
            style_overrides: result.styleOverrides,
          },
        };
        void recordEditCorrections(clip.clip_id, {
          before: displayDoc,
          after,
        }).catch(() => {});
      }
      logPreference({
        clip_id: clip.clip_id,
        kind: "style_change",
        target: "copy_format",
        value: result.style,
      });
      window.setTimeout(() => {
        if (previewRef.current) previewRef.current.seek(previewRef.current.getTime());
      }, 0);
    },
    [clip.clip_id, displayDoc, feed, isDemo, liveDocStyle, logPreference],
  );

  const handleResetToAiStyle = useCallback(() => {
    if (typeof window !== "undefined") {
      try {
        window.sessionStorage.removeItem(`${COPIED_FORMAT_STORAGE_PREFIX}${clip.clip_id}`);
      } catch {}
    }
    const aiStyle = baseAiStyleRef.current;
    setFormatOverride({ mode: "reset", aiStyle });
    if (isDemo) {
      setDemoEdit((previous) => {
        if (!previous) return previous;
        const restMeta = { ...(previous.meta || {}) };
        delete restMeta.style_overrides;
        return {
          ...previous,
          meta: restMeta,
          ...(aiStyle
            ? {
                style: aiStyle,
                captions: previous.captions.map((caption) => ({ ...caption, style: aiStyle })),
              }
            : {}),
        };
      });
    }
    logPreference({
      clip_id: clip.clip_id,
      kind: "style_change",
      target: "copy_format",
      value: "reset",
    });
    window.setTimeout(() => {
      if (previewRef.current) previewRef.current.seek(previewRef.current.getTime());
    }, 0);
  }, [clip.clip_id, isDemo, logPreference]);

  const handleExport = useCallback(async () => {
    if (queued || exportRecord || !displayDoc) return;
    setQueued(true);
    setExportError(null);
    try {
      const result = await exportEditRender(clip, displayDoc, {
        styleId: activeStyle,
        idempotencyKey: idempotencyKeyFor(clip.clip_id, displayDoc),
      });
      const record: ExportRecord = {
        jobId: result.jobId,
        endpoint: result.endpoint,
        fallback: result.fallback,
        at: Date.now(),
      };
      setExportRecord(record);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(`relativ:edit-export:${clip.clip_id}`, JSON.stringify(record));
      }
      if (!isDemo) {
        void recordEditSignal(clip.clip_id, "export").catch(() => {});
      }
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "The final render could not be queued.");
    } finally {
      setQueued(false);
    }
  }, [activeStyle, clip, displayDoc, exportRecord, isDemo, queued]);

  const resetExport = useCallback(() => {
    setExportRecord(null);
    setExportStatus(null);
    setExportError(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(`relativ:edit-export:${clip.clip_id}`);
    }
  }, [clip.clip_id]);

  const layerStatusFor = useCallback(
    (layer: EditLayer): LayerStatus | "demo" => {
      if (isDemo) return documentLayers(liveDoc).includes(layer) ? "demo" : "missing";
      return feed.layerStatus[layer];
    },
    [feed.layerStatus, isDemo, liveDoc],
  );

  const transport = isDemo ? "offline" : feed.transport;
  const warnings = feed.warnings;

  return (
    <div className="min-h-screen bg-[#08090C] text-[#F4F1E8]">
      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#0A0B0E]/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-3 px-4 py-3 sm:px-6">
          <Link
            href={editBriefNote ? "/edit" : "/dashboard"}
            className="grid size-9 place-items-center rounded-lg border border-white/10 text-[#9A9CA3] transition hover:bg-white/5 hover:text-white"
            aria-label={editBriefNote ? "Back to Edit" : "Back to dashboard"}
          >
            <ArrowLeft className="size-4" />
          </Link>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-sm font-semibold sm:text-base">
                {clip.viral_title || `Clip ${clip.clip_id}`}
              </h1>
              {editBriefNote && (
                <Link
                  href="/edit"
                  className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2 py-0.5 text-[11px] text-emerald-300 hover:bg-emerald-400/15"
                  title={editBriefNote.prompt}
                >
                  <Sparkles className="size-3 shrink-0" />
                  <span className="max-w-[240px] truncate">{editBriefNote.prompt}</span>
                </Link>
              )}
            </div>
          </div>
          <div className="hidden items-center rounded-lg border border-white/10 bg-white/[0.03] p-0.5 sm:flex">
            <button
              type="button"
              onClick={() => setEditorMode("studio")}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                editorMode === "studio" ? "bg-[#E7B84B] text-black font-semibold" : "text-[#9A9CA3] hover:text-white"
              }`}
            >
              Studio Editor
            </button>
            <button
              type="button"
              onClick={() => setEditorMode("preview")}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                editorMode === "preview" ? "bg-[#E7B84B] text-black font-semibold" : "text-[#9A9CA3] hover:text-white"
              }`}
            >
              AI Layers
            </button>
          </div>
          <button
            type="button"
            onClick={handleExport}
            disabled={queued || Boolean(exportRecord) || !displayDoc}
            className="inline-flex h-9 items-center gap-2 rounded-lg bg-[#E7B84B] px-3 text-xs font-bold text-black transition hover:bg-[#F0C96A] disabled:cursor-not-allowed disabled:opacity-55"
          >
            {queued ? <Loader2 className="size-3.5 animate-spin" /> : <Download className="size-3.5" />}
            {queued ? "Queueing render…" : exportRecord ? `Job ${exportRecord.jobId.slice(0, 10)}` : "Export final render"}
          </button>
        </div>
      </header>

      {editorMode === "studio" ? (
        <div className="h-[calc(100vh-61px)] w-full bg-[#08090C]">
          <iframe
            key={studioUrl}
            src={studioUrl}
            title="RelatiV Studio Editor"
            className="h-full w-full border-0"
            allow="clipboard-read; clipboard-write"
          />
        </div>
      ) : (
      <main className="mx-auto grid max-w-[1500px] gap-5 px-4 py-5 sm:px-6 lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start">
        <section className="min-w-0 space-y-4">
          <div className="relative overflow-hidden rounded-2xl border border-white/[0.08] bg-[#101116] p-4 sm:p-6">
            <div
              aria-hidden
              className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_50%_0%,rgba(231,184,75,.08),transparent_62%)]"
            />
            <div className="relative">
              {displayDoc ? (
                <RemotionEditPreview
                  ref={previewRef}
                  doc={displayDoc}
                  sourceUrl={sourceUrl}
                  posterUrl={posterUrl}
                  styleId={activeStyle}
                  layers={previewLayerResolution.layers}
                  sfxUrls={feed.sfxUrls}
                  autoPlay={!initialPaused && initialTime <= 0}
                  onTimeUpdate={setCurrentTime}
                  onPlayingChange={setPlaying}
                  onDuration={setDuration}
                />
              ) : (
                <div className="mx-auto aspect-[9/16] w-full max-w-[420px] animate-pulse rounded-[20px] border border-white/10 bg-white/[0.03]" />
              )}
              {previewLayerResolution.bakedLayersDisabled && (
                <p className="mx-auto mt-2 max-w-[420px] text-center font-mono text-[10px] text-amber-200/80">
                  Showing the finished clip. Its captions and framing are already applied.
                </p>
              )}
            </div>

            <div className="relative mx-auto mt-5 max-w-[560px]">
              <div className="mb-2 flex items-center gap-2">
                <button
                  type="button"
                  onClick={togglePlay}
                  className="grid size-9 place-items-center rounded-lg border border-white/12 bg-white/[0.04] text-white transition hover:bg-white/[0.09]"
                  aria-label={playing ? "Pause preview" : "Play preview"}
                >
                  {playing ? <Pause className="size-4" /> : <Play className="ml-0.5 size-4 fill-current" />}
                </button>
                <button
                  type="button"
                  onClick={() => previewRef.current?.seekRelative(-1)}
                  className="grid h-8 place-items-center rounded-md border border-white/10 px-2 font-mono text-[10px] text-[#9A9CA3] hover:bg-white/5 hover:text-white"
                  aria-label="Back one second"
                >
                  −1s
                </button>
                <button
                  type="button"
                  onClick={() => previewRef.current?.seekRelative(1)}
                  className="grid h-8 place-items-center rounded-md border border-white/10 px-2 font-mono text-[10px] text-[#9A9CA3] hover:bg-white/5 hover:text-white"
                  aria-label="Forward one second"
                >
                  +1s
                </button>
                <span className="ml-auto font-mono text-[10px] tracking-[0.08em] text-[#8B8D95]">
                  {formatEditTime(currentTime)} / {formatEditTime(effectiveDuration)}
                </span>
              </div>

              <div className="relative flex h-5 items-center">
                <div className="relative h-2 w-full overflow-hidden rounded-full bg-white/[0.08]">
                  {bandList.map((band, index) => (
                    <span
                      key={`${band.kind}-${band.t0}-${index}`}
                      title={`${band.kind}: ${band.label} @ ${band.t0.toFixed(2)}s`}
                      className={`absolute top-0 h-full ${BAND_STYLE[band.kind]}`}
                      style={{
                        left: `${Math.max(0, Math.min(100, (band.t0 / effectiveDuration) * 100))}%`,
                        width: `${Math.max(0.35, Math.min(100, ((band.t1 - band.t0) / effectiveDuration) * 100))}%`,
                      }}
                    />
                  ))}
                  <span
                    className="absolute top-0 h-full bg-[#E7B84B]/35"
                    style={{ width: `${Math.max(0, Math.min(100, (currentTime / effectiveDuration) * 100))}%` }}
                  />
                </div>
                <span
                  className="pointer-events-none absolute top-1/2 z-10 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[#08090C] bg-[#E7B84B] shadow"
                  style={{ left: `${Math.max(0, Math.min(100, (currentTime / effectiveDuration) * 100))}%` }}
                />
                <input
                  type="range"
                  min={0}
                  max={effectiveDuration}
                  step={0.01}
                  value={Math.min(currentTime, effectiveDuration)}
                  onChange={(event) => seek(Number(event.target.value))}
                  aria-label="Seek preview"
                  className="absolute inset-0 z-20 h-full w-full cursor-pointer opacity-0"
                />
              </div>
              <div className="mt-1 flex flex-wrap gap-3 font-mono text-[9px] uppercase tracking-[0.12em] text-[#66686F]">
                <span className="flex items-center gap-1"><i className="size-1.5 bg-sky-400" /> layout</span>
                <span className="flex items-center gap-1"><i className="size-1.5 bg-amber-300" /> captions</span>
                <span className="flex items-center gap-1"><i className="size-1.5 bg-rose-400" /> fx</span>
                <span className="flex items-center gap-1"><i className="size-1.5 bg-emerald-400" /> sfx</span>
              </div>
            </div>
          </div>

          <details className="group rounded-xl border border-white/[0.08] bg-[#0E0F13] px-4 py-3 text-xs text-[#9A9CA3]">
            <summary className="flex cursor-pointer list-none items-center gap-2 font-medium text-[#C9CAD0]">
              <ChevronRight className="size-3.5 transition group-open:rotate-90" />
              What this preview is, and where it can differ from the final render
            </summary>
            <div className="mt-3 space-y-2 leading-5">
              <p>
                The stage is a live <code className="text-amber-200">@remotion/player</code> composition driven by the
                same <code className="text-amber-200">edit.json</code>: 1080×1920, crop windows from{" "}
                <code>layout_segments</code>, B-roll cutaways, hero matte cutouts, captions in the bottom safe zone,
                and camera FX. No server render is used for preview.
              </p>
              <p>
                When you approve an export, the Remotion renderer compiles the same composition into the final MP4.
                SFX cues are previewed when served to the browser, and baked-clip fallbacks automatically suppress
                duplicate overlays.
              </p>
              {displayDoc?.source?.proxy_path ? (
                <p className="font-mono text-[10px] text-[#71737B]">source: {displayDoc.source.proxy_path}</p>
              ) : null}
            </div>
          </details>
        </section>

        <aside className="space-y-4">
          <section className="rounded-xl border border-white/[0.08] bg-[#0E0F13]">
            <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3">
              <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[#C9CAD0]">
                <Layers className="size-3.5 text-amber-200" /> Layers
              </h2>
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-[#66686F]">
                {preferenceCount} prefs queued
              </span>
            </div>
            <div className="divide-y divide-white/[0.06]">
              {(Object.keys(LAYER_COPY) as EditLayer[]).map((layer) => {
                const status = layerStatusFor(layer);
                const enabled = layers[layer];
                const unavailable = status === "missing";
                return (
                  <div key={layer} className="flex items-center gap-3 px-4 py-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-medium text-[#E8E6DF]">{LAYER_COPY[layer].title}</span>
                        <span
                          className={`rounded border px-1 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] ${
                            status === "live" || status === "demo"
                              ? "border-emerald-300/25 bg-emerald-300/10 text-emerald-200"
                              : status === "draft"
                                ? "border-amber-300/25 bg-amber-300/10 text-amber-200"
                                : "border-white/10 text-[#66686F]"
                          }`}
                        >
                          {STATUS_COPY[status]}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[10px] leading-4 text-[#71737B]">{LAYER_COPY[layer].body}</p>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={enabled}
                      aria-label={`Toggle ${LAYER_COPY[layer].title}`}
                      disabled={unavailable}
                      onClick={() => toggleLayer(layer)}
                      className={`relative h-5 w-9 shrink-0 rounded-full border transition ${
                        enabled && !unavailable
                          ? "border-amber-300/40 bg-amber-300/80"
                          : "border-white/15 bg-white/[0.06]"
                      } disabled:opacity-40`}
                    >
                      <span
                        className={`absolute top-0.5 size-3.5 rounded-full bg-black/80 transition-all ${
                          enabled ? "left-[18px]" : "left-0.5"
                        }`}
                      />
                    </button>
                  </div>
                );
              })}
            </div>
          </section>

          <EditLookControls
            runId={clip.task_id || clip.clip_id}
            isDemo={isDemo}
            doc={displayDoc}
            onApplyDoc={setLookDocOverride}
            onSeekTo={(t) => previewRef.current?.seek(t)}
          />

          <section className="rounded-xl border border-white/[0.08] bg-[#0E0F13]">
            <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3">
              <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[#C9CAD0]">
                <Sparkles className="size-3.5 text-amber-200" /> AI Niche Style
              </h2>
              <span className="rounded border border-amber-300/35 bg-amber-300/15 px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase tracking-[0.12em] text-amber-200">
                {styleMeta.badge}
              </span>
            </div>
            <div className="space-y-3 p-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-[#F4F1E8]">{styleMeta.label}</span>
                  {displayDoc?.meta?.niche && (
                    <span className="rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-zinc-300">
                      {displayDoc.meta.niche}
                    </span>
                  )}
                </div>
                <p className="mt-1 text-[11px] leading-4 text-[#8B8D95]">
                  {displayDoc?.meta?.style_reason || styleMeta.description}
                </p>
              </div>

              {activeStyleOverrides && (
                <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-amber-300/25 bg-amber-300/[0.07] px-2.5 py-2 text-[10px]">
                  <Palette className="size-3 shrink-0 text-amber-300" />
                  <span className="font-semibold text-amber-200">Copied Format</span>
                  {activeGrade?.look && (
                    <span className="font-mono text-zinc-300">
                      · {activeGrade.look}
                      {activeGrade.tone ? ` (${activeGrade.tone})` : ""}
                    </span>
                  )}
                  {activeGradeCss && (
                    <span className="ml-auto font-mono text-[9px] text-zinc-400">grade live</span>
                  )}
                </div>
              )}

              <button
                type="button"
                onClick={() => setCopyFormatOpen(true)}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#E7B84B] px-3 py-2 text-xs font-bold text-black transition hover:bg-[#F0C96A] cursor-pointer"
              >
                <Sparkles className="size-3.5" />
                <span>Copy Format from Video</span>
              </button>

              {activeStyleOverrides && (
                <button
                  type="button"
                  onClick={handleResetToAiStyle}
                  className="block w-full text-center font-mono text-[10px] uppercase tracking-[0.1em] text-zinc-400 underline-offset-4 transition hover:text-white hover:underline cursor-pointer"
                >
                  Reset to AI Niche Style
                </button>
              )}
            </div>
          </section>

          <EditLookControls
            runId={clip.task_id || clip.clip_id}
            isDemo={isDemo}
            doc={displayDoc}
            onApplyDoc={setLookDocOverride}
            onSeekTo={(t) => previewRef.current?.seek(t)}
          />

          <section className="rounded-xl border border-white/[0.08] bg-[#0E0F13]">
            <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3">
              <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[#C9CAD0]">
                <Signal className="size-3.5 text-emerald-300" /> Stage feed
              </h2>
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-[#66686F]">{transportLabel(transport)}</span>
            </div>
            <div className="px-4 py-3">
              {isDemo ? (
                <p className="text-[11px] leading-5 text-[#71737B]">
                  Demo edit document. No backend stages are shown because none were received.
                </p>
              ) : feed.stages.length === 0 ? (
                <p className="text-[11px] leading-5 text-[#71737B]">
                  No stage events received yet. Polling the edit document every 3s; SSE is used when
                  <code className="mx-1 text-amber-200/80">/api/v1/edit/&lt;clip&gt;/events</code>
                  is available.
                </p>
              ) : (
                <ol className="space-y-2">
                  {feed.stages.map((stage) => (
                    <li key={stage.name} className="flex items-center gap-2">
                      <span className="grid size-4 place-items-center rounded-full border border-emerald-300/30 bg-emerald-300/10">
                        <Check className="size-2.5 text-emerald-300" />
                      </span>
                      <span className="font-mono text-[10px] text-[#E8E6DF]">{stage.name}</span>
                      <span className="ml-auto font-mono text-[9px] text-[#66686F]">
                        {new Date(stage.at).toLocaleTimeString()} · {stage.source}
                      </span>
                    </li>
                  ))}
                </ol>
              )}
              {!isDemo && feed.observed.length > 0 && (
                <div className="mt-4 border-t border-white/[0.06] pt-3">
                  <p className="mb-1.5 font-mono text-[8px] uppercase tracking-[0.14em] text-[#66686F]">
                    latest backend steps (verbatim)
                  </p>
                  <ul className="space-y-1">
                    {feed.observed.map((step) => (
                      <li key={`${step.name}-${step.at}`} className="truncate font-mono text-[9px] text-[#8B8D95]">
                        {step.name}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {feed.error && (
                <p className="mt-3 flex items-start gap-1.5 text-[10px] leading-4 text-rose-300">
                  <CircleAlert className="mt-0.5 size-3 shrink-0" /> {feed.error}
                </p>
              )}
            </div>
          </section>

          <section className="rounded-xl border border-white/[0.08] bg-[#0E0F13] p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-[#C9CAD0]">Final render</h2>
              {exportRecord && (
                <button
                  type="button"
                  onClick={resetExport}
                  className="inline-flex items-center gap-1 font-mono text-[9px] uppercase tracking-[0.1em] text-[#8B8D95] hover:text-white"
                >
                  <RotateCcw className="size-3" /> render again
                </button>
              )}
            </div>
            {exportRecord ? (
              <div className="mt-3 space-y-1.5">
                <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-emerald-300">
                  {exportStatus?.status || "queued"}
                </p>
                <p className="break-all font-mono text-[11px] text-[#E8E6DF]">job {exportRecord.jobId}</p>
                {exportStatus && isEditRenderComplete(exportStatus.status) && (
                  <a
                    href={editRenderDownloadUrl(exportRecord.jobId, exportStatus.download_url)}
                    download
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#E7B84B] px-3 py-1.5 text-xs font-bold text-black no-underline hover:bg-[#F0C96A]"
                  >
                    <Download className="size-3.5" />
                    Download MP4
                  </a>
                )}
                {exportStatus && isEditRenderFailed(exportStatus.status) && (
                  <p className="text-[11px] text-rose-300">
                    {exportStatus.error || "Render failed. Click render again to retry."}
                  </p>
                )}
                <p className="text-[10px] leading-4 text-[#71737B]">
                  endpoint <span className="font-mono">{exportRecord.endpoint}</span>
                  {exportRecord.fallback
                    ? " · edit-engine render route absent, used the existing clips/remake endpoint"
                    : ""}
                </p>
              </div>
            ) : (
              <p className="mt-2 text-[11px] leading-5 text-[#71737B]">
                One render per export. The button is disabled while the request is in flight and after a job id is
                returned.
              </p>
            )}
            {exportError && (
              <p className="mt-2 flex items-start gap-1.5 text-[10px] leading-4 text-rose-300">
                <CircleAlert className="mt-0.5 size-3 shrink-0" /> {exportError}
              </p>
            )}
          </section>

          {warnings.length > 0 && (
            <details className="rounded-xl border border-white/[0.08] bg-[#0E0F13] px-4 py-3 text-[10px] text-[#9A9CA3]">
              <summary className="cursor-pointer text-[11px] font-medium text-[#C9CAD0]">
                edit.json warnings ({warnings.length})
              </summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 leading-4">
                {warnings.slice(0, 8).map((warning, index) => (
                  <li key={`${warning}-${index}`}>{warning}</li>
                ))}
              </ul>
            </details>
          )}
        </aside>
      </main>
      )}

      <CopyFormatModal
        isOpen={copyFormatOpen}
        onClose={() => setCopyFormatOpen(false)}
        clip={clip}
        runId={clip.task_id || clip.clip_id}
        currentDoc={displayDoc}
        inStudio
        onApplied={handleCopyFormatApplied}
      />
    </div>
  );
}
