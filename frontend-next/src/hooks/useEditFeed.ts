"use client";

/**
 * Live edit feed for the studio preview.
 *
 * Transport order:
 *   1. GET the current edit.json (server truth if it exists)
 *   2. EventSource on /api/v1/edit/{clip}/events
 *   3. Polling fallback (status + edit.json) if SSE is absent or drops
 *
 * Stage chips are rendered from `stages` verbatim. Nothing here invents a
 * stage name or a percentage.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import type { Clip } from "@/types";
import { checkProcessingStatus } from "@/lib/api";
import { apiPath } from "@/lib/apiBase";
import {
  applyEditPatch,
  buildDraftEditDocument,
  documentLayers,
  isStageName,
  readEditDocument,
  type EditDocument,
  type EditLayer,
  type StageName,
} from "@/lib/edit-document";
import { fetchEditDocument, resolveEditCleanSource } from "@/lib/edit-api";
import {
  canonicalStage,
  mergeObservedStep,
  mergeStageSample,
  parseStagePayload,
  type FeedTransport,
  type ObservedStep,
  type StageSample,
} from "@/lib/stage-events";

export type LayerStatus = "live" | "draft" | "missing";

export interface EditFeed {
  doc: EditDocument;
  /** True once any payload came from the backend. */
  serverDoc: boolean;
  /** Playable clean (unbaked) video URL from GET /api/v1/edit/{clip_id} or /source. */
  cleanSourceUrl: string | null;
  sfxUrls?: Record<string, string>;
  transport: FeedTransport;
  stages: StageSample[];
  observed: ObservedStep[];
  layerStatus: Record<EditLayer, LayerStatus>;
  warnings: string[];
  error: string | null;
  refetch: () => void;
}

interface FeedSnapshot {
  doc: EditDocument;
  serverDoc: boolean;
  cleanSourceUrl: string | null;
  sfxUrls?: Record<string, string>;
  receivedLayers: EditLayer[];
  transport: FeedTransport;
  stages: StageSample[];
  observed: ObservedStep[];
  warnings: string[];
}

function withoutLayers(doc: EditDocument): EditDocument {
  return {
    ...doc,
    layout_segments: [],
    captions: [],
    matte_ranges: [],
    hero_text: [],
    fx: [],
    sfx: [],
  };
}

function stageFromPayloadName(value: unknown): StageName | null {
  if (typeof value !== "string") return null;
  return isStageName(value) ? value : canonicalStage(value);
}

export function useEditFeed(clip: Clip, options: { sourceUrl: string | null; enabled?: boolean }): EditFeed {
  const enabled = options.enabled ?? true;
  const draft = useRef<EditDocument>(buildDraftEditDocument(clip, { sourceUrl: options.sourceUrl }));
  const [snapshot, setSnapshot] = useState<FeedSnapshot>(() => ({
    doc: buildDraftEditDocument(clip, { sourceUrl: options.sourceUrl }),
    serverDoc: false,
    cleanSourceUrl: null,
    receivedLayers: [],
    transport: "connecting",
    stages: [],
    observed: [],
    warnings: [],
  }));
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const serverStarted = useRef(false);
  const cleanSourceRef = useRef<string | null>(null);

  const refetch = useCallback(() => setReloadKey((value) => value + 1), []);

  useEffect(() => {
    draft.current = buildDraftEditDocument(clip, { sourceUrl: options.sourceUrl });
  }, [clip, options.sourceUrl]);

  const applyPayload = useCallback((payload: unknown, stage: StageName, at: number) => {
    setSnapshot((previous) => {
      const base = serverStarted.current ? previous.doc : withoutLayers(previous.doc);
      serverStarted.current = true;
      const patched = applyEditPatch(base, payload, stage);
      const mergedLayers = Array.from(new Set([...previous.receivedLayers, ...documentLayers(patched)]));
      return {
        ...previous,
        doc: patched,
        serverDoc: true,
        receivedLayers: mergedLayers,
        stages: mergeStageSample(previous.stages, { name: stage, at, source: "sse" }),
        transport: "sse",
      };
    });
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let eventSource: EventSource | null = null;
    let pollTimer: number | null = null;
    let statusTimer: number | null = null;
    let polling = false;
    let sseFailed = false;

    const addStage = (name: StageName, at: number, source: StageSample["source"]) => {
      setSnapshot((previous) => ({
        ...previous,
        stages: mergeStageSample(previous.stages, { name, at, source }),
      }));
    };

    const pollOnce = async () => {
      if (cancelled || polling) return;
      polling = true;
      try {
        const result = await fetchEditDocument(clip.clip_id);
        if (cancelled) return;
        if (result.ok) {
          const read = readEditDocument(result.doc, clip.clip_id);
          const resolvedClean =
            cleanSourceRef.current ?? (await resolveEditCleanSource(clip.clip_id, result, read.doc));
          if (cancelled) return;
          if (resolvedClean) cleanSourceRef.current = resolvedClean;
          setSnapshot((previous) => {
            // A poll returns the full document: it is server truth for every
            // layer present in the payload.
            const layers = documentLayers(read.doc);
            const mergedLayers = Array.from(new Set([...previous.receivedLayers, ...layers]));
            serverStarted.current = true;
            return {
              ...previous,
              doc: read.doc,
              serverDoc: true,
              cleanSourceUrl: result.sourceAvailable === false ? null : resolvedClean,
              sfxUrls: result.sfxUrls,
              receivedLayers: mergedLayers,
              transport: sseFailed ? "polling" : previous.transport,
              warnings: read.warnings,
              stages: (result.stages || []).reduce((stages, item) => {
                const name = stageFromPayloadName(item.name || item.stage);
                if (!name) return stages;
                const at = typeof item.at === "number" ? item.at : item.at ? Date.parse(item.at) : Date.now();
                return mergeStageSample(stages, {
                  name,
                  at: Number.isFinite(at) ? at : Date.now(),
                  source: "poll",
                });
              }, previous.stages),
            };
          });
        }

        await pollStatusOnce();
      } catch {
        // Polling stays quiet: the UI already shows the last known state.
      } finally {
        polling = false;
      }
    };

    const pollStatusOnce = async () => {
      const taskId = clip.task_id;
      if (!taskId || cancelled) return;
      try {
        const status = await checkProcessingStatus(taskId);
        if (cancelled) return;
        const stepName = status.step_name || status.current_step || null;
        if (!stepName) return;
        setSnapshot((previous) => ({
          ...previous,
          observed: mergeObservedStep(previous.observed, {
            name: stepName,
            at: Date.now(),
            source: "poll",
          }),
        }));
        const canonical = canonicalStage(stepName);
        if (canonical) addStage(canonical, Date.now(), "poll");
      } catch {
        // Status polling stays quiet; the feed keeps its last known state.
      }
    };

    const startPolling = () => {
      if (pollTimer !== null) return;
      void pollOnce();
      pollTimer = window.setInterval(() => void pollOnce(), 3000);
    };

    const startSse = () => {
      if (typeof EventSource === "undefined") {
        sseFailed = true;
        setSnapshot((previous) => ({ ...previous, transport: "polling" }));
        startPolling();
        return;
      }
      try {
        eventSource = new EventSource(apiPath(`/api/v1/edit/${encodeURIComponent(clip.clip_id)}/events`), {
          withCredentials: true,
        });
      } catch {
        sseFailed = true;
        setSnapshot((previous) => ({ ...previous, transport: "polling" }));
        startPolling();
        return;
      }
      eventSource.onopen = () => {
        if (cancelled) return;
        setSnapshot((previous) => ({ ...previous, transport: "sse" }));
        setError(null);
      };
      eventSource.onerror = () => {
        if (cancelled) return;
        sseFailed = true;
        eventSource?.close();
        setSnapshot((previous) => ({ ...previous, transport: "polling" }));
        startPolling();
      };
      const handle = (eventName: string) => (event: MessageEvent) => {
        const parsed = parseStagePayload(eventName, event.data);
        if (!parsed) return;
        applyPayload(parsed.edit, parsed.stage, parsed.at);
      };
      for (const eventName of [
        "clip_selected",
        "transcribed",
        "layout_ready",
        "captions_ready",
        "matte_started",
        "hero_text_ready",
        "matte_ready",
        "fx_ready",
        "preview_ready",
        "render_done",
        "stage",
        "message",
      ]) {
        eventSource.addEventListener(eventName, handle(eventName) as EventListener);
      }
    };

    void (async () => {
      setError(null);
      setSnapshot((previous) => ({ ...previous, transport: "connecting", observed: [] }));
      const initial = await fetchEditDocument(clip.clip_id);
      if (cancelled) return;
      if (initial.ok) {
        const read = readEditDocument(initial.doc, clip.clip_id);
        const resolvedClean =
          cleanSourceRef.current ?? (await resolveEditCleanSource(clip.clip_id, initial, read.doc));
        if (cancelled) return;
        if (resolvedClean) cleanSourceRef.current = resolvedClean;
        const layers = documentLayers(read.doc);
        serverStarted.current = true;
        setSnapshot((previous) => ({
          ...previous,
          doc: read.doc,
          serverDoc: true,
          cleanSourceUrl: initial.sourceAvailable === false ? null : resolvedClean,
          sfxUrls: initial.sfxUrls,
          receivedLayers: Array.from(new Set([...previous.receivedLayers, ...layers])),
          warnings: read.warnings,
          stages: (initial.stages || []).reduce((stages, item) => {
            const name = stageFromPayloadName(item.name || item.stage);
            if (!name) return stages;
            const at = typeof item.at === "number" ? item.at : item.at ? Date.parse(item.at) : Date.now();
            return mergeStageSample(stages, {
              name,
              at: Number.isFinite(at) ? at : Date.now(),
              source: "initial",
            });
          }, previous.stages),
        }));
      } else if (initial.status !== 404 && initial.status !== 405 && initial.status !== 0) {
        setError(`edit.json unavailable (HTTP ${initial.status})`);
      }
      if (cancelled) return;
      startSse();
      // Polling also runs as a slow safety net while SSE is live: the edit doc
      // may be written by a stage that does not emit an event.
      statusTimer = window.setInterval(() => void pollStatusOnce(), 5000);
    })();

    return () => {
      cancelled = true;
      eventSource?.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
      if (statusTimer !== null) window.clearInterval(statusTimer);
    };
  }, [applyPayload, clip.clip_id, clip.task_id, enabled, reloadKey]);

  // Reset counters when the clip changes.
  useEffect(() => {
    serverStarted.current = false;
    cleanSourceRef.current = null;
    queueMicrotask(() => {
      setSnapshot((previous) => ({ ...previous, receivedLayers: [], cleanSourceUrl: null, sfxUrls: undefined }));
    });
  }, [clip.clip_id]);

  const receivedSet = new Set(snapshot.receivedLayers);
  const layerStatus = (["layout", "captions", "hero", "fx", "sfx"] as EditLayer[]).reduce(
    (acc, layer) => {
      if (receivedSet.has(layer)) acc[layer] = "live";
      else if (
        (layer === "layout" && snapshot.doc.layout_segments.length > 0) ||
        (layer === "captions" && snapshot.doc.captions.length > 0) ||
        (layer === "hero" && (snapshot.doc.hero_text.length > 0 || snapshot.doc.matte_ranges.length > 0)) ||
        (layer === "fx" && snapshot.doc.fx.length > 0) ||
        (layer === "sfx" && snapshot.doc.sfx.length > 0)
      ) acc[layer] = "draft";
      else acc[layer] = "missing";
      return acc;
    },
    {} as Record<EditLayer, LayerStatus>,
  );

  return {
    ...snapshot,
    layerStatus,
    error,
    refetch,
  };
}
