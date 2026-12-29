"use client";

import { CueEditor } from "./CreativeControls";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, Download, Film, Loader2, RotateCcw, Sparkles } from "lucide-react";
import RemotionEditPreview, { type CompositionHandle } from "@/components/studio/RemotionEditPreview";
import { apiPath } from "@/lib/apiBase";
import { useDirectMediaUrl } from "@/lib/directMedia";
import {
  editRenderDownloadUrl,
  exportEditRender,
  fetchEditDocument,
  watchEditRender,
  idempotencyKeyFor,
  isEditRenderComplete,
  isEditRenderFailed,
  resolveEditCleanSource,
  type EditRenderStatus,
} from "@/lib/edit-api";
import { resolveCutaways, resolvePreviewLayersForSource } from "@/lib/edit-composition";
import {
  buildDraftEditDocument,
  formatEditTime,
  readEditDocument,
  type EditDocument,
} from "@/lib/edit-document";
import type { Clip, TaskStatus } from "@/types";

/**
 * Edit owns its own media resolution. A rendered clip arrives as an explicitly
 * attached asset, so read the URL off the clip instead of importing vault
 * helpers (docs/EDIT-PIVOT.md §1: no clip-cloud imports in this workspace).
 */
function attachedMediaUrl(clip: Clip): string | undefined {
  const storage = (clip as { storage_url?: unknown }).storage_url;
  for (const candidate of [storage, clip.download_url]) {
    if (typeof candidate === "string" && /^https?:\/\//i.test(candidate.trim())) {
      return candidate.trim();
    }
  }
  return undefined;
}

function attachedThumbnailUrl(clip: Clip): string | undefined {
  const thumb = clip.thumbnail_url;
  return typeof thumb === "string" && /^https?:\/\//i.test(thumb.trim()) ? thumb.trim() : undefined;
}

interface ActiveJobClipCardProps {
  library?: import("@/lib/creative-profile").Reference[];
  clip: Clip;
  jobStatus: TaskStatus;
  brollUrls?: Record<string, string>;
  onOpenInStudio: (clip: Clip) => void;
}

export default function ActiveJobClipCard({
  library,
  clip,
  jobStatus,
  brollUrls,
  onOpenInStudio,
}: ActiveJobClipCardProps) {
  const originalRef = useRef<HTMLVideoElement>(null);
  const previewRef = useRef<CompositionHandle>(null);
  const directClipUrl = useDirectMediaUrl(clip.clip_id);

  const [editState, setEditState] = useState<{
    loadedKey: string;
    doc: EditDocument | null;
    cleanSourceUrl: string | null;
    sfxUrls?: Record<string, string>;
    serverReady: boolean;
    error: string | null;
  }>({
    loadedKey: "",
    doc: null,
    cleanSourceUrl: null,
    serverReady: false,
    error: null,
  });

  const [exporting, setExporting] = useState(false);
  const [renderJobId, setRenderJobId] = useState<string | null>(null);
  const [renderStatus, setRenderStatus] = useState<EditRenderStatus | null>(null);
  const [renderError, setRenderError] = useState<string | null>(null);

  const fallbackClipUrl = useMemo(() => {
    const attached = attachedMediaUrl(clip);
    if (attached) return attached;
    if (directClipUrl) return directClipUrl;
    if (clip.download_url) {
      return /^https?:\/\//i.test(clip.download_url)
        ? clip.download_url
        : apiPath(clip.download_url.startsWith("/") ? clip.download_url : `/${clip.download_url}`);
    }
    return clip.clip_id ? apiPath(`/download/${encodeURIComponent(clip.clip_id)}`) : null;
  }, [clip, directClipUrl]);

  const posterUrl = useMemo(() => {
    const attachedThumb = attachedThumbnailUrl(clip);
    if (attachedThumb) return attachedThumb;
    return clip.clip_id ? apiPath(`/thumbnail/${encodeURIComponent(clip.clip_id)}`) : undefined;
  }, [clip]);

  const clipRef = useRef(clip);
  useEffect(() => {
    clipRef.current = clip;
  }, [clip]);

  const fetchKey = `${clip.clip_id}:${jobStatus}`;
  const editLoading = Boolean(clip.clip_id) && editState.loadedKey !== fetchKey;
  const editDoc = editState.doc;
  const cleanSourceUrl = editState.cleanSourceUrl;
  const editServerReady = editState.serverReady;
  const editError = editState.error;

  // Fetch edit.json + clean source URL once the clip appears and re-check when job completes.
  useEffect(() => {
    if (!clip.clip_id) return;
    let active = true;

    void (async () => {
      try {
        const result = await fetchEditDocument(clip.clip_id);
        if (!active) return;
        if (result.ok && result.doc) {
          const parsed = readEditDocument(result.doc, clip.clip_id);
          const settings = parsed.doc.meta?.style_overrides;
          const clean = settings?.creative
            ? null
            : await resolveEditCleanSource(clip.clip_id, result, parsed.doc);
          if (!active) return;
          setEditState({
            loadedKey: fetchKey,
            doc: parsed.doc,
            cleanSourceUrl: clean,
            sfxUrls: result.sfxUrls,
            serverReady: settings?.creative
              ? settings.creative.revisions === true && !!settings.library_cues?.length && result.sourceAvailable === true
              : result.sourceAvailable !== false,
            error: null,
          });
        } else {
          setEditState({
            loadedKey: fetchKey,
            doc: buildDraftEditDocument(clipRef.current, { sourceUrl: fallbackClipUrl }),
            cleanSourceUrl: null,
            serverReady: false,
            error:
              result.status !== 404 && result.status !== 405 && result.status !== 0
                ? `Edit timeline unavailable (HTTP ${result.status})`
                : null,
          });
        }
      } catch (err) {
        if (!active) return;
        setEditState({
          loadedKey: fetchKey,
          doc: buildDraftEditDocument(clipRef.current, { sourceUrl: fallbackClipUrl }),
          cleanSourceUrl: null,
          serverReady: false,
          error: err instanceof Error ? err.message : "Could not load edit document.",
        });
      }
    })();

    return () => {
      active = false;
    };
  }, [clip.clip_id, fallbackClipUrl, fetchKey]);

  // Poll GET /api/v1/edit/renders/{job_id} until completion or failure.
  useEffect(() => {
    if (!renderJobId) return;
    return watchEditRender(renderJobId, (next) => {
      setRenderStatus(next);
      setRenderError(isEditRenderFailed(next.status) ? next.error || "Remotion render failed." : null);
    });
  }, [renderJobId]);

  const activeDoc = useMemo(
    () => editDoc ?? buildDraftEditDocument(clip, { sourceUrl: fallbackClipUrl }),
    [clip, editDoc, fallbackClipUrl],
  );

  const settings = activeDoc.meta?.style_overrides;
  const cues = settings?.library_cues;
  const previewResolution = useMemo(
    () =>
      resolvePreviewLayersForSource(activeDoc, {
        hasCleanSource: Boolean(cleanSourceUrl),
      }),
    [activeDoc, cleanSourceUrl],
  );

  const cutaways = useMemo(() => resolveCutaways(activeDoc), [activeDoc]);
  const previewSourceUrl = cleanSourceUrl || fallbackClipUrl;

  const renderComplete = isEditRenderComplete(renderStatus?.status);
  const renderFailed = isEditRenderFailed(renderStatus?.status);
  const renderInFlight = Boolean(renderJobId && !renderComplete && !renderFailed);
  const remotionDownloadHref = renderJobId
    ? editRenderDownloadUrl(renderJobId, renderStatus?.download_url)
    : null;
  const fallbackDownloadHref =
    attachedMediaUrl(clip) ||
    (clip.clip_id ? apiPath(`/download/${encodeURIComponent(clip.clip_id)}?download=1`) : undefined);

  const handleApproveAndExport = useCallback(async () => {
    if (exporting || renderInFlight) return;
    setExporting(true);
    setRenderError(null);
    setRenderStatus(null);
    setRenderJobId(null);
    try {
      const styleId = activeDoc.meta?.style_overrides?.style || activeDoc.style;
      const result = await exportEditRender(clip, activeDoc, {
        styleId,
        idempotencyKey: idempotencyKeyFor(clip.clip_id, activeDoc),
        requireRemotion: true,
      });
      setRenderJobId(result.jobId);
      setRenderStatus({
        job_id: result.jobId,
        status: "queued",
        download_url: result.downloadUrl ?? null,
      });
    } catch (err) {
      setRenderError(err instanceof Error ? err.message : "Could not start Remotion export.");
    } finally {
      setExporting(false);
    }
  }, [activeDoc, clip, exporting, renderInFlight]);

  return (
    <div className="rounded-xl border border-white/10 bg-[#181b1b] p-3 flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-xs font-medium text-[#f3f5f4] truncate">
            {clip.viral_title || clip.caption || "Rendered cut"}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-[#a5aeaa] font-mono">
            <span>{formatEditTime(activeDoc.duration)}</span>
            {editServerReady && (
              <span className="rounded border border-emerald-400/25 bg-emerald-400/10 px-1.5 py-0.5 text-[9.5px] text-emerald-300">
                {settings?.creative ? "Original export" : cleanSourceUrl ? "Remotion live" : "Edit synced"}
              </span>
            )}
            {cutaways.length > 0 && (
              <span className="rounded border border-sky-400/25 bg-sky-400/10 px-1.5 py-0.5 text-[9.5px] text-sky-300">
                {cutaways.length} B-roll
              </span>
            )}
          </div>
        </div>
        {editLoading && <Loader2 size={13} className="animate-spin text-[#6c7672] shrink-0" />}
      </div>

      {settings?.creative && fallbackClipUrl ? (
        <video ref={originalRef} src={fallbackClipUrl} poster={posterUrl} controls playsInline preload="metadata"
          className="mx-auto w-full max-w-[260px] rounded-xl" />
      ) : previewSourceUrl ? (
        <div className="relative">
          <RemotionEditPreview
            ref={previewRef}
            doc={activeDoc}
            sourceUrl={previewSourceUrl}
            posterUrl={posterUrl}
            styleId={activeDoc.meta?.style_overrides?.style || activeDoc.style}
            layers={previewResolution.layers}
            brollUrls={brollUrls}
            sfxUrls={editState.sfxUrls}
            autoPlay={false}
            initiallyMuted
            showControls
            compact
            maxWidthPx={260}
          />
          {previewResolution.bakedLayersDisabled && (
            <p className="mt-1.5 text-center font-mono text-[10px] text-amber-200/75 m-0">
              Showing the finished clip with its original captions and framing.
            </p>
          )}
        </div>
      ) : (
        <div className="mx-auto flex aspect-[9/16] w-full max-w-[260px] flex-col items-center justify-center rounded-[20px] border border-white/10 bg-black/40 p-4 text-center">
          {posterUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={posterUrl} alt="" className="h-full w-full rounded-[16px] object-cover" />
          ) : (
            <>
              <Film size={20} className="text-[#6c7672]" />
              <span className="mt-2 text-[11px] text-[#6c7672]">Waiting for clip video…</span>
            </>
          )}
        </div>
      )}

      {cues?.length && library?.length && editServerReady ? (
        <CueEditor
          cues={cues}
          library={library}
          duration={activeDoc.duration}
          disabled={editLoading || exporting || renderInFlight}
          seek={(time) => {
            if (originalRef.current) originalRef.current.currentTime = time;
          }}
          apply={(next) => {
            setEditState((prev) => ({
              ...prev,
              doc: {
                ...activeDoc,
                meta: {
                  ...activeDoc.meta,
                  style_overrides: { ...settings, library_cues: next },
                },
              },
            }));
            setRenderJobId(null);
            setRenderStatus(null);
            setRenderError(null);
          }}
        />
      ) : null}
      {cues?.length && settings?.creative?.revisions && !editServerReady ? (
        <p className="text-xs text-amber-200">
          The original is available. The clean source for revisions is unavailable or expired.
        </p>
      ) : null}
      {editError && (
        <p className="m-0 text-[11px] text-amber-300/90">{editError}</p>
      )}
      {renderError && (
        <p className="m-0 text-[11px] text-rose-300" role="alert">
          {renderError}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        {editServerReady && (
          <button
            type="button"
            disabled={exporting || renderInFlight || renderComplete}
            onClick={() => void handleApproveAndExport()}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#34d399] px-2.5 py-1.5 text-[11px] font-semibold text-[#062118] hover:bg-[#4ade80] disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer border-0"
          >
            {exporting || renderInFlight ? (
              <Loader2 size={12} className="animate-spin" />
            ) : renderComplete ? (
              <Check size={12} />
            ) : (
              <Sparkles size={12} />
            )}
            <span>
              {exporting
                ? "Queueing…"
                : renderInFlight
                  ? `Rendering (${renderStatus?.status || "queued"})…`
                  : renderComplete
                    ? "Remotion MP4 Ready"
                    : "Approve & Export Remotion MP4"}
            </span>
          </button>
        )}

        {renderComplete && remotionDownloadHref && (
          <a
            href={remotionDownloadHref}
            download
            className="inline-flex items-center gap-1.5 rounded-md bg-[#E7B84B] px-2.5 py-1.5 text-[11px] font-semibold text-black no-underline hover:bg-[#F0C96A]"
          >
            <Download size={12} />
            <span>Download MP4</span>
          </a>
        )}

        {renderFailed && (
          <button
            type="button"
            onClick={() => void handleApproveAndExport()}
            className="inline-flex items-center gap-1 rounded-md border border-white/15 bg-white/5 px-2 py-1 text-[11px] text-[#f3f5f4] hover:bg-white/10 cursor-pointer"
          >
            <RotateCcw size={11} />
            <span>Retry Export</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => onOpenInStudio(clip)}
          className="rounded-md bg-white/10 px-2.5 py-1.5 text-[11px] font-medium text-[#f3f5f4] hover:bg-white/20 cursor-pointer border-0"
        >
          Open in Studio
        </button>

        {!renderComplete && fallbackDownloadHref && (
          <a
            href={fallbackDownloadHref}
            className="ml-auto text-[11px] text-[#a5aeaa] hover:text-[#f3f5f4] no-underline"
          >
            Download
          </a>
        )}
      </div>
    </div>
  );
}
