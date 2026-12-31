"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Lock,
  Pause,
  Play,
  Redo2,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  Undo2,
  Unlock,
  Upload,
  Volume2,
  VolumeX,
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import {
  createUnifiedSession,
  exportUnifiedSession,
  getCreatorMemory,
  getUnifiedEditStatus,
  getUnifiedSession,
  listUnifiedSessions,
  redoUnifiedSession,
  resetCreatorMemory,
  restoreUnifiedAlternateTake,
  reviseUnifiedSession,
  toggleUnifiedSceneLock,
  undoUnifiedSession,
  UnifiedEditApiError,
  unifiedMediaUrl,
  updateCreatorMemory,
  uploadUnifiedMedia,
  type CreatorMemoryState,
  type UnifiedCameraSegment,
  type UnifiedCaptionBeat,
  type UnifiedContentType,
  type UnifiedEditStatus,
  type UnifiedExportResult,
  type UnifiedScene,
  type UnifiedSessionState,
  type UnifiedSessionSummary,
  type UnifiedSourceSpan,
  type UnifiedStyleInfluence,
  type UploadedMediaItem,
} from "@/lib/unified-edit-api";
import styles from "./unified-talking-head.module.css";

function formatTime(sec: number): string {
  const safe = Number.isFinite(sec) && sec > 0 ? sec : 0;
  const mins = Math.floor(safe / 60);
  const rem = safe - mins * 60;
  return `${String(mins).padStart(2, "0")}:${rem.toFixed(1).padStart(4, "0")}`;
}

function humanizePrimitive(primitive: string): string {
  switch (primitive) {
    case "speaker_camera":
      return "Speaker camera";
    case "kinetic_typo":
      return "Kinetic type";
    case "editorial_cutout":
      return "Editorial cutout";
    case "concept_diagram":
      return "Concept diagram";
    case "split_overlay":
      return "Card over speaker";
    case "full_bleed_broll":
      return "Full-bleed visual";
    case "cutout_hero":
      return "Cutout visual";
    default:
      return primitive.replace(/_/g, " ");
  }
}

function seekVideoElement(el: HTMLVideoElement | null, sec: number): void {
  if (!el) return;
  try {
    if (Math.abs(el.currentTime - sec) > 0.06) {
      el.currentTime = sec;
    }
  } catch {
    // ignore seek before metadata load
  }
}

export function findSpanAtCutTime(
  spans: UnifiedSourceSpan[],
  tCut: number,
): UnifiedSourceSpan | null {
  if (!spans.length) return null;
  const hit = spans.find((sp) => tCut >= sp.cut_start - 0.005 && tCut < sp.cut_end - 0.002);
  if (hit) return hit;
  if (tCut < spans[0].cut_start) return spans[0];
  return spans[spans.length - 1];
}

export function mapCutTimeToSourceTime(
  span: UnifiedSourceSpan | null,
  tCut: number,
): number {
  if (!span) return Math.max(0, tCut);
  const offset = Math.max(0, tCut - span.cut_start);
  return Math.min(span.source_end, span.source_start + offset);
}

function surfaceColorsFor(
  surfaceKey: string | undefined,
  palette?: {
    primary: string;
    paper: string;
    ink: string;
    accent: string;
    dark: string;
    light_text: string;
    muted_text: string;
  },
) {
  const p = palette ?? {
    primary: "#1B43D6",
    paper: "#F4F1EA",
    ink: "#141519",
    accent: "#2546D8",
    dark: "#0D0E12",
    light_text: "#F4F1EA",
    muted_text: "#8A857C",
  };
  if (surfaceKey === "paper") {
    return { bg: p.paper, text: p.ink, accent: p.accent, muted: p.muted_text };
  }
  if (surfaceKey === "primary" || surfaceKey === "cobalt") {
    return { bg: p.primary, text: p.light_text, accent: p.paper, muted: p.light_text };
  }
  return { bg: p.dark, text: p.light_text, accent: p.accent, muted: p.muted_text };
}

interface UnifiedTalkingHeadWorkspaceProps {
  owner: string;
  onSwitchClassic?: () => void;
  initialStatus?: UnifiedEditStatus | null;
  initialSession?: UnifiedSessionState | null;
  initialExportResult?: UnifiedExportResult | null;
}

export default function UnifiedTalkingHeadWorkspace({
  owner,
  onSwitchClassic,
  initialStatus = null,
  initialSession = null,
  initialExportResult = null,
}: UnifiedTalkingHeadWorkspaceProps) {
  const [status, setStatus] = useState<UnifiedEditStatus | null>(initialStatus);
  const [recentSessions, setRecentSessions] = useState<UnifiedSessionSummary[]>(
    [],
  );
  const [memory, setMemory] = useState<CreatorMemoryState | null>(null);
  const [session, setSession] = useState<UnifiedSessionState | null>(
    initialSession,
  );
  const [selectedSceneId, setSelectedSceneId] = useState<string>(
    initialSession?.timeline?.scenes?.[0]?.id ?? "",
  );
  const [exportResult, setExportResult] = useState<UnifiedExportResult | null>(
    initialExportResult,
  );
  const [rightTab, setRightTab] = useState<"director" | "memory">("director");

  // Intake form state ("Just edit it" works with raw upload + ZERO manual transcript!)
  const [title, setTitle] = useState("Talking-Head Edit");
  const [prompt, setPrompt] = useState("");
  const [contentType, setContentType] =
    useState<UnifiedContentType>("educational");
  const [styleInfluence, setStyleInfluence] =
    useState<UnifiedStyleInfluence>("auto");
  const [referenceNotes, setReferenceNotes] = useState("");
  const [transcriptJson, setTranscriptJson] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [transcriptFileName, setTranscriptFileName] = useState("");
  const [showOptions, setShowOptions] = useState(false);

  // Server-validated uploaded media items (opaque media_ids only)
  const [uploadedMedia, setUploadedMedia] = useState<UploadedMediaItem[]>([]);
  const [uploadingMedia, setUploadingMedia] = useState(false);

  // Revision & memory editor state
  const [revisionText, setRevisionText] = useState("");
  const [revisionScopeTarget, setRevisionScopeTarget] = useState<
    "selected" | "all_unlocked"
  >("selected");
  const [rememberChoice, setRememberChoice] = useState(false);
  const [memoryScope, setMemoryScope] = useState<
    "creator_defaults" | "content_type_prefs"
  >("creator_defaults");
  const [prefKey, setPrefKey] = useState("caption_position");
  const [prefValue, setPrefValue] = useState("lower_third");

  // Async flags & messages
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);

  // Continuous span-driven browser preview state
  const [currentTime, setCurrentTime] = useState(0);
  const currentTimeRef = useRef(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const videoRefs = useRef<Record<string, HTMLVideoElement | null>>({});

  useEffect(() => {
    currentTimeRef.current = currentTime;
  }, [currentTime]);

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      getUnifiedEditStatus(),
      listUnifiedSessions(),
      getCreatorMemory(),
    ]).then(([stRes, listRes, memRes]) => {
      if (!active) return;
      if (stRes.status === "fulfilled") setStatus(stRes.value);
      if (listRes.status === "fulfilled") setRecentSessions(listRes.value);
      if (memRes.status === "fulfilled") setMemory(memRes.value);
    });
    return () => {
      active = false;
    };
  }, [owner]);

  const scenes = useMemo(() => session?.timeline?.scenes ?? [], [session]);
  const spans = useMemo(() => session?.source_map?.spans ?? [], [session]);
  const captions = useMemo(
    () => session?.timeline?.captions ?? [],
    [session],
  );
  const cameraTracks = useMemo(
    () => session?.timeline?.camera_tracks ?? [],
    [session],
  );

  const totalDuration = useMemo(() => {
    if (!session) return 0;
    if (session.timeline.duration > 0) return session.timeline.duration;
    if (session.source_map?.cut_duration) return session.source_map.cut_duration;
    return scenes.reduce((acc, sc) => Math.max(acc, sc.end), 0);
  }, [session, scenes]);

  const activeScene: UnifiedScene | null = useMemo(() => {
    if (!scenes.length) return null;
    const byTime = scenes.find(
      (sc) => currentTime >= sc.start && currentTime < sc.end,
    );
    return byTime ?? scenes[scenes.length - 1];
  }, [scenes, currentTime]);

  const selectedScene: UnifiedScene | null = useMemo(() => {
    if (!scenes.length) return null;
    return scenes.find((sc) => sc.id === selectedSceneId) ?? scenes[0];
  }, [scenes, selectedSceneId]);

  const selectedSceneLocked = Boolean(
    selectedScene && session?.locked_scene_ids.includes(selectedScene.id),
  );

  const activeSpan = useMemo(
    () => findSpanAtCutTime(spans, currentTime),
    [spans, currentTime],
  );

  const activeSourceId = useMemo(() => {
    if (activeSpan?.source_id) return activeSpan.source_id;
    const firstKey = Object.keys(session?.media_urls ?? {})[0];
    return firstKey ?? "";
  }, [activeSpan, session]);

  const activeSourceTime = useMemo(
    () => mapCutTimeToSourceTime(activeSpan, currentTime),
    [activeSpan, currentTime],
  );

  const activeCamera: UnifiedCameraSegment | null = useMemo(() => {
    if (!cameraTracks.length) return null;
    return (
      cameraTracks.find(
        (seg) => currentTime >= seg.start && currentTime < seg.end,
      ) ?? cameraTracks[cameraTracks.length - 1]
    );
  }, [cameraTracks, currentTime]);

  const activeCaption: UnifiedCaptionBeat | null = useMemo(() => {
    if (!captions.length) return null;
    return (
      captions.find((c) => currentTime >= c.start && currentTime <= c.end) ??
      null
    );
  }, [captions, currentTime]);

  const mediaEntries = useMemo(() => {
    const entries: Array<{ sourceId: string; url: string }> = [];
    const seen = new Set<string>();
    for (const [sid, rawUrl] of Object.entries(session?.media_urls ?? {})) {
      const resolved = unifiedMediaUrl(rawUrl);
      if (resolved && !seen.has(sid)) {
        seen.add(sid);
        entries.push({ sourceId: sid, url: resolved });
      }
    }
    for (const sp of spans) {
      const resolved = unifiedMediaUrl(sp.media_url);
      if (resolved && !seen.has(sp.source_id)) {
        seen.add(sp.source_id);
        entries.push({ sourceId: sp.source_id, url: resolved });
      }
    }
    if (!entries.length && session?.source_url) {
      const resolved = unifiedMediaUrl(session.source_url);
      if (resolved) entries.push({ sourceId: "primary", url: resolved });
    }
    return entries;
  }, [session, spans]);

  // Synchronize ALL mounted `<video>` elements cleanly so audio stays continuous
  // across cuts, graphic cards, B-roll, pause/resume, and seeks!
  const seekToCutTime = useCallback(
    (nextCutTime: number) => {
      const clamped = Math.max(0, Math.min(totalDuration || 0, nextCutTime));
      currentTimeRef.current = clamped;
      setCurrentTime(clamped);
      const targetSpan = findSpanAtCutTime(spans, clamped);
      const targetSid =
        targetSpan?.source_id ||
        Object.keys(session?.media_urls ?? {})[0] ||
        "primary";
      const targetSrcT = mapCutTimeToSourceTime(targetSpan, clamped);

      for (const [sid, el] of Object.entries(videoRefs.current)) {
        if (!el) continue;
        if (sid === targetSid) {
          seekVideoElement(el, targetSrcT);
        } else if (!el.paused) {
          el.pause();
        }
      }
    },
    [spans, totalDuration, session],
  );

  // Drive playback clock directly from the active <video> element at real 1x speed
  useEffect(() => {
    if (!session || !totalDuration) return;
    const refs = videoRefs.current;
    const activeEl = refs[activeSourceId] ?? null;

    // Pause every non-active take video immediately
    for (const [sid, el] of Object.entries(refs)) {
      if (!el || sid === activeSourceId) continue;
      if (!el.paused) el.pause();
    }

    if (!isPlaying) {
      if (activeEl && !activeEl.paused) activeEl.pause();
      return;
    }

    if (activeEl) {
      const desiredSrc = mapCutTimeToSourceTime(
        activeSpan,
        currentTimeRef.current,
      );
      if (Math.abs(activeEl.currentTime - desiredSrc) > 0.25) {
        seekVideoElement(activeEl, desiredSrc);
      }
      activeEl.play().catch(() => {});
    }

    let rafId = 0;
    let lastPerf = performance.now();
    const tick = (now: number) => {
      const el = videoRefs.current[activeSourceId];
      if (el && !el.paused && el.readyState >= 2 && activeSpan) {
        const srcT = el.currentTime;
        if (srcT >= activeSpan.source_end - 0.025) {
          const idx = spans.findIndex((s) => s.span_id === activeSpan.span_id);
          const nextSpan = idx >= 0 ? spans[idx + 1] : undefined;
          if (nextSpan) {
            const nextEl = videoRefs.current[nextSpan.source_id];
            if (nextEl && nextSpan.source_id !== activeSourceId) {
              el.pause();
            }
            if (nextEl) {
              seekVideoElement(nextEl, nextSpan.source_start);
              nextEl.play().catch(() => {});
            }
            currentTimeRef.current = nextSpan.cut_start;
            setCurrentTime(nextSpan.cut_start);
          } else {
            el.pause();
            setIsPlaying(false);
            currentTimeRef.current = 0;
            setCurrentTime(0);
            return;
          }
        } else {
          const mappedCut =
            activeSpan.cut_start + Math.max(0, srcT - activeSpan.source_start);
          const clamped = Math.min(totalDuration, mappedCut);
          currentTimeRef.current = clamped;
          setCurrentTime(clamped);
        }
      } else {
        // Fallback clock ONLY when no playable video metadata is loaded (e.g. headless mock)
        const dt = (now - lastPerf) / 1000;
        lastPerf = now;
        setCurrentTime((prev) => {
          const next = prev + dt;
          if (next >= totalDuration) {
            setIsPlaying(false);
            currentTimeRef.current = 0;
            return 0;
          }
          currentTimeRef.current = next;
          return next;
        });
      }
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [isPlaying, activeSourceId, activeSpan, spans, totalDuration, session]);

  function applyUpdatedSession(next: UnifiedSessionState, notice?: string) {
    setSession(next);
    setExportResult((prev) =>
      prev &&
      prev.exported_version_id === next.version_id &&
      prev.timeline_hash === next.timeline_hash
        ? prev
        : null,
    );
    if (
      !selectedSceneId ||
      !next.timeline.scenes.some((s) => s.id === selectedSceneId)
    ) {
      setSelectedSceneId(next.timeline.scenes[0]?.id ?? "");
    }
    const nextDur = next.timeline.duration || 0;
    if (nextDur > 0 && currentTime > nextDur) {
      setCurrentTime(0);
    }
    if (notice) setInfoBanner(notice);
    setErrorBanner(null);
  }

  async function handleUploadRecordings(fileList: FileList) {
    const files = Array.from(fileList);
    if (!files.length) return;
    setUploadingMedia(true);
    setErrorBanner(null);
    setInfoBanner(null);
    try {
      const added = await uploadUnifiedMedia(files);
      setUploadedMedia((prev) => [...prev, ...added]);
      if (
        (!title || title === "Talking-Head Edit") &&
        added[0]?.filename
      ) {
        setTitle(added[0].filename.replace(/\.[^.]+$/, ""));
      }
      setInfoBanner(
        `Uploaded ${added.length} recording(s) into your isolated account storage.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not upload video file(s).",
      );
    } finally {
      setUploadingMedia(false);
    }
  }

  async function handleTranscriptJsonFile(file: File) {
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      setTranscriptJson(parsed);
      setTranscriptFileName(file.name);
      setInfoBanner(`Attached cached word-level transcript (${file.name}).`);
      setErrorBanner(null);
    } catch {
      setErrorBanner("Transcript file must be valid JSON.");
    }
  }

  async function handleStartEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadedMedia.length && !transcriptJson) {
      setErrorBanner("Upload at least one talking-head recording to begin.");
      return;
    }

    setBusyAction("planning");
    setErrorBanner(null);
    setInfoBanner(null);
    try {
      const created = await createUnifiedSession({
        title: title.trim() || "Untitled Talking-Head Edit",
        media_ids: uploadedMedia.map((m) => m.media_id),
        prompt: prompt.trim(),
        content_type: contentType,
        style_influence: styleInfluence,
        reference_notes: referenceNotes.trim(),
        transcript: transcriptJson,
      });
      setCurrentTime(0);
      setIsPlaying(false);
      applyUpdatedSession(
        created,
        `Browser preview ready (${created.version_id} · ${created.timeline.scenes.length} scenes). Zero full MP4 export has run yet.`,
      );
      setRecentSessions((prev) => [
        {
          session_id: created.session_id,
          title: created.timeline.title ?? title,
          version_id: created.version_id,
          timeline_hash: created.timeline_hash,
          model_mode: created.model_mode,
          model_used: created.model_used,
        },
        ...prev.filter((item) => item.session_id !== created.session_id),
      ]);
    } catch (err) {
      if (
        err instanceof UnifiedEditApiError &&
        err.code === "live_planner_unconfigured"
      ) {
        setErrorBanner(
          `Live planner unavailable (${status?.planner_model ?? "deepseek-v4.1-flash-1214"}): ${err.message} Fixtures are never substituted silently.`,
        );
      } else {
        setErrorBanner(
          err instanceof Error ? err.message : "Could not plan edit session.",
        );
      }
    } finally {
      setBusyAction(null);
    }
  }

  async function handleOpenExistingSession(sessionId: string) {
    setBusyAction("loading");
    setErrorBanner(null);
    try {
      const loaded = await getUnifiedSession(sessionId);
      setCurrentTime(0);
      setIsPlaying(false);
      applyUpdatedSession(loaded);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not load saved session.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleToggleLock(sceneId: string) {
    if (!session) return;
    const isLocked = session.locked_scene_ids.includes(sceneId);
    setBusyAction(`lock:${sceneId}`);
    setErrorBanner(null);
    try {
      const updated = await toggleUnifiedSceneLock(
        session.session_id,
        sceneId,
        !isLocked,
      );
      applyUpdatedSession(
        updated,
        !isLocked
          ? `Locked ${sceneId}. Revisions and take swaps will preserve it.`
          : `Unlocked ${sceneId}.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not update scene lock.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleConversationalRevise(e: React.FormEvent) {
    e.preventDefault();
    if (!session || !revisionText.trim()) return;
    const targets =
      revisionScopeTarget === "selected" && selectedScene
        ? [selectedScene.id]
        : undefined;

    setBusyAction("revising");
    setErrorBanner(null);
    try {
      const updated = await reviseUnifiedSession(session.session_id, {
        instruction: revisionText.trim(),
        target_scene_ids: targets,
        remember: rememberChoice,
        memory_scope: memoryScope,
        content_type: contentType,
      });
      setRevisionText("");
      applyUpdatedSession(
        updated,
        `Updated browser preview to ${updated.version_id} (${
          updated.changed_scene_ids?.join(", ") || "localized change"
        }). Zero full render triggered.`,
      );
      if (rememberChoice) {
        getCreatorMemory()
          .then(setMemory)
          .catch(() => {});
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not apply revision.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleQuickScenePatch(
    paramsPatch: Record<string, unknown>,
    label: string,
  ) {
    if (!session || !selectedScene) return;
    setBusyAction("patching");
    setErrorBanner(null);
    try {
      const updated = await reviseUnifiedSession(session.session_id, {
        scene_id: selectedScene.id,
        instruction: label,
        params_patch: paramsPatch,
        remember: rememberChoice,
        memory_scope: memoryScope,
        content_type: contentType,
      });
      applyUpdatedSession(
        updated,
        `Updated ${selectedScene.id} in browser preview (${updated.version_id}).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not update scene.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUndo() {
    if (!session || !session.can_undo) return;
    setBusyAction("undo");
    setErrorBanner(null);
    try {
      const updated = await undoUnifiedSession(session.session_id);
      setIsPlaying(false);
      applyUpdatedSession(
        updated,
        `Reverted browser preview to ${updated.version_id}.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not undo revision.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRedo() {
    if (!session || !session.can_redo) return;
    setBusyAction("redo");
    setErrorBanner(null);
    try {
      const updated = await redoUnifiedSession(session.session_id);
      setIsPlaying(false);
      applyUpdatedSession(
        updated,
        `Restored browser preview to ${updated.version_id}.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not redo revision.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRestoreTake(
    spanId: string,
    sourceId: string,
    sourceStart?: number,
    sourceEnd?: number,
  ) {
    if (!session) return;
    setBusyAction("restore-take");
    setErrorBanner(null);
    try {
      const updated = await restoreUnifiedAlternateTake(session.session_id, {
        span_id: spanId,
        alternate_source_id: sourceId,
        source_start: sourceStart,
        source_end: sourceEnd,
      });
      setIsPlaying(false);
      const restoredSpan = updated.source_map?.spans.find(
        (sp) => sp.span_id === spanId,
      );
      if (restoredSpan) {
        setCurrentTime(restoredSpan.cut_start);
      }
      applyUpdatedSession(
        updated,
        `Restored alternate take ${sourceId} into ${spanId} (${updated.version_id}). Preview audio, frames & captions updated (zero full render).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not restore alternate take.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExplicitExport() {
    if (!session) return;
    setBusyAction("exporting");
    setErrorBanner(null);
    try {
      const result = await exportUnifiedSession(
        session.session_id,
        session.version_id,
        session.timeline_hash,
        true,
      );
      setExportResult(result);
      setSession((prev) =>
        prev
          ? {
              ...prev,
              approved_version_id: result.exported_version_id,
              rendered_full_mp4: true,
              qa_report: result.qa_report,
              cost_ledger: result.cost_ledger,
            }
          : prev,
      );
      setInfoBanner(
        result.ok
          ? `Exported ${result.exported_version_id} matching cut ${result.source_map_hash ?? ""} with verified metadata parity.`
          : "Export completed with QA warnings; check parity details below.",
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Final export failed.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveMemoryPreference(e: React.FormEvent) {
    e.preventDefault();
    if (!prefKey.trim()) return;
    setBusyAction("memory");
    setErrorBanner(null);
    try {
      const updated = await updateCreatorMemory({
        scope: memoryScope,
        content_type:
          memoryScope === "content_type_prefs" ? contentType : undefined,
        key: prefKey.trim(),
        value: prefValue.trim(),
      });
      setMemory(updated);
      setInfoBanner(`Saved preference "${prefKey.trim()}" to ${memoryScope}.`);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not update memory.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleTogglePrivateConsent(nextConsent: boolean) {
    setBusyAction("memory");
    try {
      const updated = await updateCreatorMemory({
        consent_private_signals: nextConsent,
        purge_on_revoke: true,
      });
      setMemory(updated);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not update consent.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleResetMemory() {
    setBusyAction("memory-reset");
    try {
      const updated = await resetCreatorMemory({
        scope: "all",
        clear_signals: true,
      });
      setMemory(updated);
      setInfoBanner("Reset all saved creator preferences.");
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Could not reset memory.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  function renderPreviewOverlay(scene: UnifiedScene) {
    const params = scene.params ?? {};
    const palette = session?.timeline?.art_direction?.palette;
    const scSurface = String(
      params.surface ?? scene.surface ?? session?.timeline.surface_default ?? "paper",
    );
    const colors = surfaceColorsFor(scSurface, palette);
    const rel = Math.max(0, currentTime - scene.start);
    const dur = Math.max(0.1, scene.end - scene.start);
    const progress = Math.max(0, Math.min(1, rel / dur));

    if (scene.primitive === "kinetic_typo") {
      const rawLines = Array.isArray(params.lines) ? params.lines : [];
      const kicker = String(params.kicker ?? "");
      const hero = String(params.hero ?? "");
      const lines = rawLines.length
        ? rawLines
            .map((item) =>
              typeof item === "string"
                ? { text: item, stroke: "", accent: false, atRel: 0 }
                : {
                    text: String((item as Record<string, unknown>).text ?? ""),
                    stroke: String(
                      (item as Record<string, unknown>).stroke_kind ?? "",
                    ),
                    accent: Boolean(
                      (item as Record<string, unknown>).accent ||
                        (item as Record<string, unknown>).color === "accent",
                    ),
                    atRel: Number((item as Record<string, unknown>).at_rel ?? 0),
                  },
            )
            .filter((ln) => rel >= ln.atRel)
        : hero
          ? [{ text: hero, stroke: "underline", accent: true, atRel: 0 }]
          : [{ text: scene.caption_text || "Headline beat", stroke: "", accent: false, atRel: 0 }];

      const useAnchoredLayout = !rawLines.length && Boolean(hero);
      return (
        <div
          className={styles.previewCardSurface}
          style={{ background: colors.bg, color: colors.text }}
        >
          {kicker ? (
            <span
              className={`${styles.previewKicker} ${
                useAnchoredLayout ? styles.previewCardKickerAnchored : ""
              }`}
              style={{ color: colors.accent }}
            >
              {kicker}
            </span>
          ) : null}
          <div
            className={`${styles.previewOverlayKinetic} ${
              useAnchoredLayout ? styles.previewCardHeroAnchored : ""
            }`}
          >
            {lines.map((line, idx) => (
              <div key={idx} className={styles.previewHeroSerif}>
                <span
                  style={{
                    color:
                      line.accent && line.stroke !== "underline"
                        ? colors.accent
                        : colors.text,
                    textDecoration:
                      line.stroke === "strike" ? "line-through" : undefined,
                    borderBottom:
                      line.stroke === "underline"
                        ? `2px solid ${colors.accent}`
                        : undefined,
                    paddingBottom: line.stroke === "underline" ? 4 : undefined,
                  }}
                >
                  {line.text}
                </span>
              </div>
            ))}
          </div>
        </div>
      );
    }

    if (scene.primitive === "concept_diagram") {
      const dkind = String(params.diagram_kind ?? "arc_flow");
      const kicker = String(params.kicker ?? "");
      const hero = String(params.hero ?? "");
      const label = String(params.label ?? "");
      const suffix = String(params.suffix ?? "");
      const startVal = Number(params.start_value ?? 0);
      const endVal = Number(params.end_value ?? 100);
      const curVal = Math.round(startVal + (endVal - startVal) * Math.min(1, progress * 1.25));
      const nodes = Array.isArray(params.nodes)
        ? params.nodes.map((n) => String(n))
        : ["Idea", "System", "Result"];

      return (
        <div
          className={styles.previewCardSurface}
          style={{ background: colors.bg, color: colors.text }}
        >
          {kicker ? (
            <span className={styles.previewKicker} style={{ color: colors.accent }}>
              {kicker}
            </span>
          ) : null}
          {hero ? <div className={styles.previewHeroSerif}>{hero}</div> : null}

          {dkind === "counter" ? (
            <>
              <div
                className={styles.diagramValue}
                style={{ color: colors.accent, marginTop: 10 }}
              >
                {curVal}
                {suffix}
              </div>
              {label ? (
                <span style={{ fontSize: 13, fontWeight: 600, opacity: 0.85 }}>
                  {label}
                </span>
              ) : null}
            </>
          ) : (
            <div style={{ width: "92%", marginTop: 12 }}>
              <svg viewBox="0 0 280 86" width="100%" aria-hidden="true">
                <path
                  d="M 24 62 Q 140 16 256 62"
                  fill="none"
                  stroke={colors.muted}
                  strokeWidth="2"
                  opacity="0.45"
                />
                <path
                  d="M 24 62 Q 140 16 256 62"
                  fill="none"
                  stroke={colors.accent}
                  strokeWidth="3"
                  strokeDasharray="260"
                  strokeDashoffset={Math.round(260 * (1 - progress))}
                />
                {nodes.slice(0, 3).map((node, idx) => {
                  const cx = idx === 0 ? 24 : idx === 1 ? 140 : 256;
                  const cy = idx === 1 ? 39 : 62;
                  const lit = progress >= idx * 0.35;
                  return (
                    <g key={node}>
                      <circle
                        cx={cx}
                        cy={cy}
                        r={lit ? 5 : 3.5}
                        fill={lit ? colors.accent : colors.muted}
                      />
                      <text
                        x={cx}
                        y={cy - 12}
                        textAnchor="middle"
                        fontSize="10"
                        fontWeight="700"
                        fill={colors.text}
                        opacity={lit ? 1 : 0.45}
                      >
                        {node}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          )}
        </div>
      );
    }

    if (scene.primitive === "split_overlay") {
      const cardTitle = String(
        params.kicker ?? params.card_title ?? params.label ?? "Highlight",
      );
      const cardMetric = String(
        params.hero ?? params.card_metric ?? params.end_value ?? "",
      );
      return (
        <div className={styles.splitCardOverSpeaker}>
          <span className={styles.splitCardTitle}>{cardTitle}</span>
          {cardMetric ? (
            <span className={styles.splitCardMetric}>{cardMetric}</span>
          ) : null}
        </div>
      );
    }

    if (
      scene.primitive === "editorial_cutout" ||
      scene.primitive === "full_bleed_broll" ||
      scene.primitive === "cutout_hero"
    ) {
      const aid = String(params.asset_id ?? "");
      const assetRef = aid ? session?.timeline.assets?.[aid] : undefined;
      const assetUrl = unifiedMediaUrl(assetRef?.asset_url);
      const kicker = String(params.kicker ?? "");
      const hero = String(params.hero ?? humanizePrimitive(scene.primitive));

      if (scene.primitive === "full_bleed_broll" && assetUrl) {
        return (
          <div className={styles.previewCardSurface} style={{ background: colors.bg }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={assetUrl} alt={hero} className={styles.previewAssetImg} />
            <div style={{ position: "relative", zIndex: 4, color: "#fff" }}>
              {kicker ? <span className={styles.previewKicker}>{kicker}</span> : null}
              <div className={styles.previewHeroSerif}>{hero}</div>
            </div>
          </div>
        );
      }

      return (
        <div
          className={styles.previewCardSurface}
          style={{ background: colors.bg, color: colors.text }}
        >
          {kicker ? (
            <span className={styles.previewKicker} style={{ color: colors.accent }}>
              {kicker}
            </span>
          ) : null}
          {assetUrl ? (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img src={assetUrl} alt={hero} className={styles.previewCutoutImg} />
          ) : null}
          <div className={styles.previewHeroSerif}>{hero}</div>
        </div>
      );
    }

    return null;
  }

  function renderEditorialCaption() {
    if (!activeScene) return null;
    if (
      activeScene.primitive !== "speaker_camera" &&
      activeScene.primitive !== "split_overlay"
    ) {
      return null;
    }
    const lead = activeCaption?.lead?.trim() ?? "";
    const hero = activeCaption?.hero?.trim() ?? "";
    const fallbackText = !lead && !hero ? activeScene.caption_text?.trim() ?? "" : "";
    if (!lead && !hero && !fallbackText) return null;

    const topPct = Math.round(((activeCamera?.caption_y ?? 0.72) as number) * 100);
    return (
      <div
        className={styles.previewEditorialCaption}
        style={{ top: `${topPct}%` }}
        data-testid="active-caption"
      >
        {lead ? <span className={styles.previewCaptionLead}>{lead}</span> : null}
        {hero ? <span className={styles.previewCaptionHero}>{hero}</span> : null}
        {fallbackText ? (
          <span className={styles.previewCaptionLead}>{fallbackText}</span>
        ) : null}
      </div>
    );
  }

  function renderTransitionWash() {
    if (!activeScene) return null;
    const trans = String(activeScene.params?.transition_in ?? "cut");
    if (trans === "cut") return null;
    const rel = currentTime - activeScene.start;
    const tSec = session?.timeline.art_direction?.pacing?.transition_sec ?? 0.18;
    if (rel < 0 || rel >= tSec) return null;
    const alpha = Math.max(0, 1 - rel / Math.max(0.05, tSec));
    const color = trans === "dip_paper" ? "#F4F1EA" : "#0D0E12";
    return (
      <div
        className={styles.previewTransitionWash}
        style={{ background: color, opacity: alpha * 0.85 }}
      />
    );
  }

  const showSpeakerVisual =
    activeScene?.primitive === "speaker_camera" ||
    activeScene?.primitive === "split_overlay";

  const activeFitMode =
    String(
      activeScene?.params?.fit_mode ?? activeCamera?.fit_mode ?? "cover",
    ) === "fit_width" ||
    String(activeScene?.params?.fit_mode ?? "") === "contain";

  const activeFlipX = Boolean(
    activeScene?.params?.flip_x ?? activeCamera?.flip_x ?? false,
  );

  const cropX = Number(activeScene?.params?.crop_x ?? activeCamera?.crop_x ?? 0.5);
  const cropY = Number(activeScene?.params?.crop_y ?? activeCamera?.crop_y ?? 0.5);

  const qaErrors =
    session?.qa_report?.errors?.length ?? session?.qa_report?.error_count ?? 0;

  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.topLeft}>
          <Link href="/edit" className={styles.backLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            <span>Edit</span>
          </Link>
          <span className={styles.divider} aria-hidden="true" />
          <span className={styles.brandMark}>
            <BrandLogo onDark iconWidth={24} />
            <span className={styles.modeTag}>Talking Head</span>
          </span>
          {status ? (
            <span
              className={
                status.live_planner_configured
                  ? styles.statusPillOk
                  : styles.statusPillWarn
              }
              data-testid="planner-status-pill"
            >
              {status.live_planner_configured
                ? `Live · ${status.planner_model}`
                : `Live planner pending · ${status.planner_model}`}
            </span>
          ) : null}
          {session?.semantic_vision ? (
            <span
              className={
                session.semantic_vision.available
                  ? styles.statusPillOk
                  : styles.statusPillWarn
              }
              data-testid="vlm-status-pill"
            >
              {session.semantic_vision.available
                ? `VLM · ${session.semantic_vision.status}`
                : `VLM unavailable (${session.semantic_vision.unavailable_reason || "fallback"})`}
            </span>
          ) : null}
        </div>

        <div className={styles.topRight}>
          {session ? (
            <>
              <span className={styles.statusPill} data-testid="version-pill">
                {session.version_id} · {session.timeline_hash.slice(0, 8)}
              </span>
              <button
                type="button"
                className={styles.ghostBtn}
                onClick={handleUndo}
                disabled={!session.can_undo || busyAction !== null}
                aria-label="Undo revision"
              >
                <Undo2 size={14} aria-hidden="true" />
                <span>Undo</span>
              </button>
              <button
                type="button"
                className={styles.ghostBtn}
                onClick={handleRedo}
                disabled={!session.can_redo || busyAction !== null}
                aria-label="Redo revision"
              >
                <Redo2 size={14} aria-hidden="true" />
                <span>Redo</span>
              </button>
              <button
                type="button"
                className={styles.exportBtn}
                onClick={handleExplicitExport}
                disabled={busyAction !== null}
              >
                <Download size={14} aria-hidden="true" />
                <span>
                  {busyAction === "exporting"
                    ? "Exporting…"
                    : "Export approved video"}
                </span>
              </button>
              <button
                type="button"
                className={styles.ghostBtn}
                onClick={() => {
                  setIsPlaying(false);
                  setSession(null);
                  setExportResult(null);
                  setInfoBanner(null);
                  setErrorBanner(null);
                }}
              >
                New edit
              </button>
            </>
          ) : null}
          {onSwitchClassic ? (
            <button
              type="button"
              className={styles.ghostBtn}
              onClick={onSwitchClassic}
            >
              Classic Studio
            </button>
          ) : null}
        </div>
      </header>

      {!session ? (
        <main className={styles.intakeMain}>
          <div className={styles.intakeHeader}>
            <h1 className={styles.intakeTitle}>Edit a talking-head video</h1>
            <p className={styles.intakeLead}>
              Upload one or more raw recordings and click Just edit it. RelatiV
              runs cached word-level transcription, automatic best-take &amp;
              mistake cutting, live browser preview, and exports only when you
              approve.
            </p>
          </div>

          {status && !status.live_planner_configured ? (
            <div className={styles.bannerWarn} role="status">
              <AlertTriangle size={16} aria-hidden="true" />
              <div>
                <strong>Live DeepSeek planner is not configured yet.</strong>{" "}
                Model <code className={styles.mono}>{status.planner_model}</code>{" "}
                requires an authorized JarvisLabs API key on the backend.
                RelatiV never falls back silently to fake fixtures in product.
              </div>
            </div>
          ) : null}

          {errorBanner ? (
            <div className={styles.bannerError} role="alert">
              <AlertTriangle size={16} aria-hidden="true" />
              <span>{errorBanner}</span>
            </div>
          ) : null}

          {infoBanner ? (
            <div className={styles.bannerInfo} role="status">
              <CheckCircle2 size={16} aria-hidden="true" />
              <span>{infoBanner}</span>
            </div>
          ) : null}

          <form className={styles.intakeForm} onSubmit={handleStartEdit}>
            <div className={styles.field}>
              <label className={styles.label} htmlFor="th-title">
                Project title
              </label>
              <input
                id="th-title"
                className={styles.input}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Distribution reel"
              />
            </div>

            <div className={styles.uploadRow}>
              <div className={styles.uploadMeta}>
                <span className={styles.uploadName}>
                  {uploadedMedia.length
                    ? `${uploadedMedia.length} recording(s) ready`
                    : "Upload raw talking-head recording(s) (MP4 / MOV)"}
                </span>
                <span className={styles.hint}>
                  {uploadingMedia
                    ? "Uploading & probing geometry…"
                    : status?.transcription?.available
                      ? "No manual transcript needed — cached word-level Whisper & best-take selection run automatically."
                      : "Stored strictly in your isolated account space."}
                </span>
              </div>
              <label className={styles.secondaryBtn}>
                <Upload size={14} aria-hidden="true" />
                <span>{uploadingMedia ? "Uploading…" : "Choose video(s)"}</span>
                <input
                  type="file"
                  multiple
                  accept="video/mp4,video/quicktime,video/webm"
                  className={styles.fileInputHidden}
                  aria-label="Upload talking-head video files"
                  onChange={(e) => {
                    if (e.target.files?.length) {
                      void handleUploadRecordings(e.target.files);
                    }
                  }}
                />
              </label>
            </div>

            {uploadedMedia.length > 0 ? (
              <div className={styles.mediaChipList} data-testid="uploaded-media-list">
                {uploadedMedia.map((m) => (
                  <div key={m.media_id} className={styles.mediaChip}>
                    <span>{m.filename}</span>
                    <span className={`${styles.hint} ${styles.mono}`}>
                      {m.duration ? `${m.duration.toFixed(1)}s` : "ready"} ·{" "}
                      {m.media_id.slice(0, 12)}
                    </span>
                  </div>
                ))}
              </div>
            ) : null}

            <div className={styles.field}>
              <label className={styles.label} htmlFor="th-direction">
                Creative direction (optional)
              </label>
              <textarea
                id="th-direction"
                className={styles.textarea}
                rows={2}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Leave blank for 'Just edit it', or add guidance like 'keep the product visible on screen'…"
              />
            </div>

            <div>
              <button
                type="button"
                className={styles.ghostBtn}
                onClick={() => setShowOptions((v) => !v)}
                aria-expanded={showOptions}
              >
                <SlidersHorizontal size={14} aria-hidden="true" />
                <span>
                  {showOptions
                    ? "Hide content, reference & cached transcript options"
                    : "Content type, style influence & optional cached transcript"}
                </span>
              </button>
            </div>

            {showOptions ? (
              <>
                <div className={styles.fieldRow}>
                  <div className={styles.field}>
                    <label className={styles.label} htmlFor="th-content-type">
                      Content type
                    </label>
                    <select
                      id="th-content-type"
                      className={styles.select}
                      value={contentType}
                      onChange={(e) =>
                        setContentType(e.target.value as UnifiedContentType)
                      }
                    >
                      <option value="educational">Educational</option>
                      <option value="personal_brand">Personal brand</option>
                      <option value="product_showcase">Product showcase</option>
                    </select>
                  </div>

                  <div className={styles.field}>
                    <label className={styles.label} htmlFor="th-style">
                      Style influence
                    </label>
                    <select
                      id="th-style"
                      className={styles.select}
                      value={styleInfluence}
                      onChange={(e) =>
                        setStyleInfluence(
                          e.target.value as UnifiedStyleInfluence,
                        )
                      }
                    >
                      <option value="auto">Auto (story-driven)</option>
                      <option value="th1">TH1 editorial cutouts</option>
                      <option value="th2">TH2 clean speaker flow</option>
                      <option value="th3">TH3 high-contrast graphics</option>
                    </select>
                  </div>
                </div>

                <div className={styles.field}>
                  <label className={styles.label} htmlFor="th-ref-notes">
                    Reference note (optional)
                  </label>
                  <input
                    id="th-ref-notes"
                    className={styles.input}
                    value={referenceNotes}
                    onChange={(e) => setReferenceNotes(e.target.value)}
                    placeholder="Optional pacing or tone note (metadata only until analyzed)"
                  />
                </div>

                <div className={styles.transportRow}>
                  <span className={styles.hint}>
                    {transcriptFileName
                      ? `Cached transcript JSON: ${transcriptFileName}`
                      : "Optional: attach pre-cached Whisper word-level JSON"}
                  </span>
                  <label className={styles.ghostBtn}>
                    <span>Load transcript JSON</span>
                    <input
                      type="file"
                      accept="application/json"
                      className={styles.fileInputHidden}
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file) void handleTranscriptJsonFile(file);
                      }}
                    />
                  </label>
                </div>
              </>
            ) : null}

            <div className={styles.formActions}>
              <span className={styles.hint}>
                Instant browser preview first — zero full MP4 render until you
                click Export.
              </span>
              <button
                type="submit"
                className={styles.primaryBtn}
                disabled={busyAction !== null || uploadingMedia}
              >
                <Sparkles size={15} aria-hidden="true" />
                <span>
                  {busyAction === "planning"
                    ? "Transcribing & planning cut…"
                    : prompt.trim()
                      ? "Edit with direction"
                      : "Just edit it"}
                </span>
              </button>
            </div>
          </form>

          {recentSessions.length > 0 ? (
            <section
              className={styles.sessionsList}
              aria-label="Recent talking-head sessions"
            >
              <h2 className={styles.sectionHeading}>Recent sessions</h2>
              {recentSessions.map((item) => (
                <button
                  key={item.session_id}
                  type="button"
                  className={styles.sessionItem}
                  onClick={() => void handleOpenExistingSession(item.session_id)}
                >
                  <div>
                    <div>{item.title || item.session_id}</div>
                    <div className={styles.hint}>
                      {item.model_used || item.model_mode || "Saved session"}
                    </div>
                  </div>
                  <span className={styles.mono}>
                    {item.version_id ?? "v1"} ·{" "}
                    {(item.timeline_hash ?? "").slice(0, 8)}
                  </span>
                </button>
              ))}
            </section>
          ) : null}
        </main>
      ) : (
        <div className={styles.workspace}>
          {/* Left rail: story plan, ordered scenes with locks, preserved alternate takes */}
          <aside className={styles.leftRail} aria-label="Scenes and cut plan">
            {session.story_plan?.core_message ? (
              <div className={styles.storyCard}>
                <h2 className={styles.sectionHeading}>Story plan</h2>
                <p className={styles.hint} style={{ margin: 0 }}>
                  {session.story_plan.core_message}
                </p>
                {session.story_plan.desired_viewer_feeling ? (
                  <span className={styles.hint}>
                    Feeling: {session.story_plan.desired_viewer_feeling}
                  </span>
                ) : null}
              </div>
            ) : null}

            <div className={styles.transportRow}>
              <h2 className={styles.sectionHeading}>
                Scenes ({scenes.length})
              </h2>
              <span className={`${styles.hint} ${styles.mono}`}>
                {session.locked_scene_ids.length} locked
              </span>
            </div>

            <div className={styles.sceneList}>
              {scenes.map((scene, index) => {
                const isSelected = selectedScene?.id === scene.id;
                const isLocked = session.locked_scene_ids.includes(scene.id);
                return (
                  <div key={scene.id} className={styles.sceneRow}>
                    <button
                      type="button"
                      className={`${styles.sceneSelectBtn} ${
                        isSelected ? styles.sceneSelectBtnActive : ""
                      }`}
                      onClick={() => {
                        setSelectedSceneId(scene.id);
                        seekToCutTime(scene.start + 0.02);
                      }}
                    >
                      <span className={styles.sceneTopLine}>
                        <span>
                          {index + 1}. {humanizePrimitive(scene.primitive)}
                        </span>
                        <span className={styles.mono}>
                          {scene.start.toFixed(1)}s–{scene.end.toFixed(1)}s
                        </span>
                      </span>
                      <span className={styles.sceneCaptionSnippet}>
                        {String(
                          scene.params?.hero ??
                            scene.caption_text ??
                            scene.id,
                        )}
                      </span>
                    </button>
                    <button
                      type="button"
                      className={`${styles.lockBtn} ${
                        isLocked ? styles.lockBtnLocked : ""
                      }`}
                      onClick={() => void handleToggleLock(scene.id)}
                      disabled={busyAction !== null}
                      aria-label={
                        isLocked
                          ? `Unlock scene ${scene.id}`
                          : `Lock scene ${scene.id}`
                      }
                      aria-pressed={isLocked}
                      title={isLocked ? "Scene locked" : "Lock scene"}
                    >
                      {isLocked ? (
                        <Lock size={14} aria-hidden="true" />
                      ) : (
                        <Unlock size={14} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                );
              })}
            </div>

            {session.alternate_takes.length > 0 ? (
              <div className={styles.panelBox} data-testid="alternate-takes-panel">
                <h3 className={styles.sectionHeading}>
                  Alternate takes ({session.alternate_takes.length})
                </h3>
                {session.alternate_takes.map((take, idx) => (
                  <div key={take.take_id ?? idx} className={styles.panelBox}>
                    <div className={styles.transportRow}>
                      <span className={styles.mono} style={{ fontSize: 11 }}>
                        {take.source_id.slice(0, 14)} → {take.span_id}
                      </span>
                      <span className={`${styles.hint} ${styles.mono}`}>
                        {take.duration ? `${take.duration.toFixed(1)}s` : ""}
                      </span>
                    </div>
                    <span className={styles.hint}>
                      {take.text || take.reason || `Alternate take ${idx + 1}`}
                    </span>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      onClick={() =>
                        void handleRestoreTake(
                          take.span_id || spans[0]?.span_id || "span_1",
                          take.source_id,
                          take.source_start,
                          take.source_end,
                        )
                      }
                      disabled={busyAction !== null}
                    >
                      Restore take
                    </button>
                  </div>
                ))}
              </div>
            ) : null}
          </aside>

          {/* Center stage: continuous-audio span-driven 9:16 browser preview */}
          <main className={styles.stageColumn} aria-label="Browser preview">
            <div className={styles.stageHeader}>
              <h1 className={styles.stageTitle}>
                {session.timeline.title || "Talking-Head Edit"}
              </h1>
              <span className={styles.statusPill} data-testid="preview-mode-pill">
                {session.rendered_full_mp4
                  ? `Approved export ready · ${session.model_mode}`
                  : `Instant browser preview · ${session.model_mode}`}
              </span>
            </div>

            {errorBanner ? (
              <div
                className={styles.bannerError}
                style={{ width: "100%", maxWidth: 520 }}
                role="alert"
              >
                <AlertTriangle size={16} aria-hidden="true" />
                <span>{errorBanner}</span>
              </div>
            ) : null}

            {infoBanner ? (
              <div
                className={styles.bannerInfo}
                style={{ width: "100%", maxWidth: 520 }}
                role="status"
              >
                <CheckCircle2 size={16} aria-hidden="true" />
                <span>{infoBanner}</span>
              </div>
            ) : null}

            <div
              className={styles.previewFrame}
              data-testid="live-preview-stage"
              data-active-scene={activeScene?.id ?? ""}
              data-active-primitive={activeScene?.primitive ?? ""}
              data-active-source-id={activeSourceId}
              data-active-span-id={activeSpan?.span_id ?? ""}
              data-source-time={activeSourceTime.toFixed(3)}
              data-cut-time={currentTime.toFixed(3)}
              data-audio-continuous={mediaEntries.length > 0 ? "true" : "false"}
            >
              {activeScene ? (
                <span className={styles.sceneCornerBadge}>
                  {session.locked_scene_ids.includes(activeScene.id) ? (
                    <Lock size={11} aria-hidden="true" />
                  ) : null}
                  <span>{activeScene.id}</span>
                </span>
              ) : null}

              {/* ALWAYS keep per-source <video> elements mounted so narration audio
                  NEVER drops out during kinetic_typo / concept_diagram / B-roll cards! */}
              {mediaEntries.map(({ sourceId, url }) => {
                const isActiveTake = sourceId === activeSourceId;
                const hideVisual = !isActiveTake || !showSpeakerVisual;
                return (
                  <video
                    key={sourceId}
                    ref={(el) => {
                      videoRefs.current[sourceId] = el;
                    }}
                    src={url}
                    preload="auto"
                    playsInline
                    muted={!isActiveTake || isMuted}
                    data-source-id={sourceId}
                    style={{
                      objectPosition: `${Math.round(cropX * 100)}% ${Math.round(cropY * 100)}%`,
                    }}
                    className={`${styles.previewVideo} ${
                      activeFitMode ? styles.previewVideoContain : ""
                    } ${activeFlipX ? styles.previewVideoFlipped : ""} ${
                      hideVisual ? styles.previewVideoHiddenVisual : ""
                    }`}
                  />
                );
              })}

              {!mediaEntries.length && showSpeakerVisual ? (
                <div className={styles.previewFallbackStage}>
                  <strong>Speaker frame</strong>
                  <span className={styles.hint}>
                    {humanizePrimitive(activeScene?.primitive ?? "")}
                  </span>
                </div>
              ) : null}

              {showSpeakerVisual ? (
                <div className={styles.previewSpeakerScrim} aria-hidden="true" />
              ) : null}
              {activeScene ? renderPreviewOverlay(activeScene) : null}
              {renderEditorialCaption()}
              {renderTransitionWash()}
            </div>

            <div className={styles.transportBar}>
              <div className={styles.transportRow}>
                <div className={styles.topLeft}>
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => setIsPlaying((p) => !p)}
                    aria-label={isPlaying ? "Pause preview" : "Play preview"}
                  >
                    {isPlaying ? (
                      <Pause size={14} aria-hidden="true" />
                    ) : (
                      <Play size={14} aria-hidden="true" />
                    )}
                    <span>{isPlaying ? "Pause" : "Play preview"}</span>
                  </button>
                  <button
                    type="button"
                    className={styles.ghostBtn}
                    onClick={() => setIsMuted((m) => !m)}
                    aria-label={isMuted ? "Unmute narration" : "Mute narration"}
                  >
                    {isMuted ? (
                      <VolumeX size={14} aria-hidden="true" />
                    ) : (
                      <Volume2 size={14} aria-hidden="true" />
                    )}
                  </button>
                </div>
                <span className={styles.mono} data-testid="playhead-readout">
                  {formatTime(currentTime)} / {formatTime(totalDuration)}
                </span>
              </div>

              <input
                type="range"
                min={0}
                max={Math.max(0.1, totalDuration)}
                step={0.05}
                value={Math.min(currentTime, Math.max(0.1, totalDuration))}
                onChange={(e) => seekToCutTime(Number(e.target.value))}
                aria-label="Seek timeline"
                className={styles.scrubRange}
              />

              <div
                className={styles.timelineTrack}
                role="group"
                aria-label="Timeline scenes"
              >
                {scenes.map((sc) => {
                  const pct =
                    totalDuration > 0
                      ? Math.max(8, ((sc.end - sc.start) / totalDuration) * 100)
                      : 100 / Math.max(1, scenes.length);
                  const isAct = activeScene?.id === sc.id;
                  const isLocked = session.locked_scene_ids.includes(sc.id);
                  return (
                    <button
                      key={sc.id}
                      type="button"
                      style={{ flexBasis: `${pct}%`, flexGrow: pct }}
                      className={`${styles.trackSegment} ${
                        isAct ? styles.trackSegmentActive : ""
                      } ${isLocked ? styles.trackSegmentLocked : ""}`}
                      onClick={() => {
                        setSelectedSceneId(sc.id);
                        seekToCutTime(sc.start + 0.02);
                      }}
                    >
                      {isLocked ? <Lock size={10} aria-hidden="true" /> : null}
                      <span>{sc.id}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </main>

          {/* Right rail: localized revision, memory, explicit export + metadata/visual parity */}
          <aside className={styles.rightRail} aria-label="Director and export">
            <div className={styles.tabBar} role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "director"}
                className={`${styles.tabBtn} ${
                  rightTab === "director" ? styles.tabBtnActive : ""
                }`}
                onClick={() => setRightTab("director")}
              >
                Director &amp; Export
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "memory"}
                className={`${styles.tabBtn} ${
                  rightTab === "memory" ? styles.tabBtnActive : ""
                }`}
                onClick={() => setRightTab("memory")}
              >
                Preferences
              </button>
            </div>

            {rightTab === "director" ? (
              <>
                <form
                  className={styles.panelBox}
                  onSubmit={handleConversationalRevise}
                >
                  <div className={styles.transportRow}>
                    <h2 className={styles.sectionHeading}>
                      Localized revision
                    </h2>
                    <select
                      aria-label="Revision target"
                      className={styles.select}
                      style={{ width: "auto", padding: "4px 8px", fontSize: 12 }}
                      value={revisionScopeTarget}
                      onChange={(e) =>
                        setRevisionScopeTarget(
                          e.target.value as "selected" | "all_unlocked",
                        )
                      }
                    >
                      <option value="selected">
                        Selected ({selectedScene?.id || "scene"})
                      </option>
                      <option value="all_unlocked">All unlocked scenes</option>
                    </select>
                  </div>

                  <textarea
                    className={styles.textarea}
                    rows={3}
                    aria-label="Revision instruction"
                    value={revisionText}
                    onChange={(e) => setRevisionText(e.target.value)}
                    placeholder={
                      selectedSceneLocked && revisionScopeTarget === "selected"
                        ? `${selectedScene?.id} is locked — unlock it or switch target.`
                        : "Ask for a targeted change (e.g. 'switch this beat to dark kinetic type')…"
                    }
                  />

                  <label className={styles.checkboxRow}>
                    <input
                      type="checkbox"
                      checked={rememberChoice}
                      onChange={(e) => setRememberChoice(e.target.checked)}
                    />
                    <span>Remember this for future edits</span>
                  </label>

                  <button
                    type="submit"
                    className={styles.primaryBtn}
                    disabled={!revisionText.trim() || busyAction !== null}
                  >
                    <Send size={14} aria-hidden="true" />
                    <span>
                      {busyAction === "revising"
                        ? "Updating preview…"
                        : "Apply to preview"}
                    </span>
                  </button>
                </form>

                {selectedScene ? (
                  <div className={styles.panelBox}>
                    <div className={styles.transportRow}>
                      <h3 className={styles.sectionHeading}>
                        Quick tweak · {selectedScene.id}
                      </h3>
                      <span className={styles.hint}>
                        {selectedSceneLocked ? "Locked" : "Unlocked"}
                      </span>
                    </div>
                    <div className={styles.fieldRow}>
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        disabled={selectedSceneLocked || busyAction !== null}
                        onClick={() =>
                          void handleQuickScenePatch(
                            { motion: "push_in" },
                            "Add subtle push-in",
                          )
                        }
                      >
                        Subtle push-in
                      </button>
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        disabled={selectedSceneLocked || busyAction !== null}
                        onClick={() =>
                          void handleQuickScenePatch(
                            { surface: "dark" },
                            "Switch to dark surface",
                          )
                        }
                      >
                        Dark surface
                      </button>
                    </div>
                  </div>
                ) : null}

                {/* Explicit Export & Separated Metadata Parity vs Visual Evidence */}
                <div className={styles.panelBox} data-testid="export-panel">
                  <div className={styles.transportRow}>
                    <h3 className={styles.sectionHeading}>
                      Approved export &amp; QA
                    </h3>
                    <span
                      className={
                        session.qa_report.passed
                          ? styles.statusPillOk
                          : styles.statusPillWarn
                      }
                    >
                      {session.qa_report.passed
                        ? "Technical QA passed"
                        : `${qaErrors} QA issue(s)`}
                    </span>
                  </div>
                  <span className={`${styles.hint} ${styles.mono}`}>
                    Target: {session.version_id} ·{" "}
                    {session.timeline_hash.slice(0, 12)}
                    {session.source_map_hash
                      ? ` · cut ${session.source_map_hash.slice(0, 8)}`
                      : ""}
                  </span>

                  {exportResult ? (
                    <>
                      <ul
                        className={styles.parityList}
                        data-testid="parity-check-list"
                      >
                        <li className={styles.parityRow}>
                          <span>Metadata parity</span>
                          <span
                            className={
                              exportResult.parity_check.parity_passed
                                ? styles.parityPass
                                : styles.parityFail
                            }
                          >
                            {exportResult.parity_check.parity_passed
                              ? "Verified"
                              : "Check failed"}
                          </span>
                        </li>
                        <li className={styles.parityRow}>
                          <span>Approved version &amp; hash</span>
                          <span className={styles.mono}>
                            {exportResult.exported_version_id} ·{" "}
                            {exportResult.timeline_hash.slice(0, 8)}
                          </span>
                        </li>
                        <li className={styles.parityRow}>
                          <span>Duration</span>
                          <span className={styles.mono}>
                            {exportResult.parity_check.rendered_duration_sec.toFixed(
                              2,
                            )}
                            s /{" "}
                            {exportResult.parity_check.expected_duration_sec.toFixed(
                              2,
                            )}
                            s
                          </span>
                        </li>
                        <li className={styles.parityRow}>
                          <span>A/V sync delta</span>
                          <span className={styles.mono}>
                            {exportResult.parity_check.av_sync_delta_ms.toFixed(
                              2,
                            )}{" "}
                            ms
                          </span>
                        </li>
                        <li className={styles.parityRow}>
                          <span>Bundled fonts locked</span>
                          <span className={styles.mono}>
                            {exportResult.parity_check.font_manifest_locked
                              ? "Yes"
                              : "No"}
                          </span>
                        </li>
                      </ul>
                      {exportResult.contact_sheet_url ? (
                        /* eslint-disable-next-line @next/next/no-img-element */
                        <img
                          src={unifiedMediaUrl(exportResult.contact_sheet_url) ?? ""}
                          alt="Decoded export contact sheet"
                          className={styles.sheetPreview}
                        />
                      ) : null}
                      <a
                        href={unifiedMediaUrl(exportResult.download_url) ?? "#"}
                        download={`${exportResult.export_id}.mp4`}
                        className={styles.primaryBtn}
                      >
                        <Download size={14} aria-hidden="true" />
                        <span>Download approved MP4</span>
                      </a>
                    </>
                  ) : (
                    <span className={styles.hint}>
                      Revisions and take restores update the live preview only.
                      Click Export approved video above when ready to render.
                    </span>
                  )}
                </div>

                {/* Version history */}
                <div className={styles.panelBox}>
                  <h3 className={styles.sectionHeading}>Version history</h3>
                  <div className={styles.historyList}>
                    {session.history.map((h) => (
                      <div
                        key={h.version_id}
                        className={`${styles.historyRow} ${
                          h.version_id === session.version_id
                            ? styles.historyRowCurrent
                            : ""
                        }`}
                      >
                        <span className={styles.mono}>{h.version_id}</span>
                        <span>{h.reason}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <div className={styles.panelBox}>
                <h2 className={styles.sectionHeading}>
                  Editable creator memory
                </h2>
                <p className={styles.hint} style={{ margin: 0 }}>
                  Separate one-off corrections from defaults you explicitly want
                  remembered across future edits.
                </p>

                <label className={styles.checkboxRow}>
                  <input
                    type="checkbox"
                    checked={Boolean(memory?.consent_private_signals)}
                    onChange={(e) =>
                      void handleTogglePrivateConsent(e.target.checked)
                    }
                    disabled={busyAction !== null}
                  />
                  <span>Allow private edit-pattern learning (opt-in)</span>
                </label>

                <form
                  className={styles.field}
                  onSubmit={handleSaveMemoryPreference}
                >
                  <select
                    aria-label="Memory scope"
                    className={styles.select}
                    value={memoryScope}
                    onChange={(e) =>
                      setMemoryScope(
                        e.target.value as
                          | "creator_defaults"
                          | "content_type_prefs",
                      )
                    }
                  >
                    <option value="creator_defaults">Creator defaults</option>
                    <option value="content_type_prefs">
                      Content type ({contentType})
                    </option>
                  </select>
                  <input
                    className={styles.input}
                    aria-label="Preference key"
                    value={prefKey}
                    onChange={(e) => setPrefKey(e.target.value)}
                    placeholder="caption_position"
                  />
                  <input
                    className={styles.input}
                    aria-label="Preference value"
                    value={prefValue}
                    onChange={(e) => setPrefValue(e.target.value)}
                    placeholder="lower_third"
                  />
                  <button
                    type="submit"
                    className={styles.secondaryBtn}
                    disabled={busyAction !== null}
                  >
                    Save preference
                  </button>
                </form>

                {memory ? (
                  <pre
                    className={styles.mono}
                    style={{
                      margin: 0,
                      padding: 10,
                      borderRadius: 6,
                      background: "#12141a",
                      fontSize: 11,
                      overflowX: "auto",
                    }}
                  >
                    {JSON.stringify(
                      {
                        creator_defaults: memory.creator_defaults,
                        content_type_prefs: memory.content_type_prefs,
                      },
                      null,
                      2,
                    )}
                  </pre>
                ) : null}

                <button
                  type="button"
                  className={styles.ghostBtn}
                  onClick={() => void handleResetMemory()}
                  disabled={busyAction !== null}
                >
                  <RotateCcw size={14} aria-hidden="true" />
                  <span>Reset all memory</span>
                </button>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
