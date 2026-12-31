"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import { uploadVideoFile } from "@/lib/api";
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
  type CreatorMemoryState,
  type UnifiedContentType,
  type UnifiedEditStatus,
  type UnifiedExportResult,
  type UnifiedScene,
  type UnifiedSessionState,
  type UnifiedSessionSummary,
  type UnifiedStyleInfluence,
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
    case "concept_diagram":
      return "Metric card";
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

function surfaceClass(surface?: string): string {
  if (surface === "paper") return styles.surfacePaper;
  if (surface === "cobalt") return styles.surfaceCobalt;
  return styles.surfaceDark;
}

function captionPositionClass(pos?: unknown): string {
  if (pos === "top") return styles.captionTop;
  if (pos === "lower_third") return styles.captionLowerThird;
  return styles.captionBottom;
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

  // Intake form state ("Just edit it" works with empty direction!)
  const [title, setTitle] = useState("Talking-Head Edit");
  const [prompt, setPrompt] = useState("");
  const [contentType, setContentType] =
    useState<UnifiedContentType>("educational");
  const [styleInfluence, setStyleInfluence] =
    useState<UnifiedStyleInfluence>("auto");
  const [referenceNotes, setReferenceNotes] = useState("");
  const [transcriptText, setTranscriptText] = useState("");
  const [transcriptJson, setTranscriptJson] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [showOptions, setShowOptions] = useState(false);

  // Uploaded source media (local preview blob + server owned path)
  const [localVideoUrl, setLocalVideoUrl] = useState<string | null>(null);
  const [uploadedFileName, setUploadedFileName] = useState<string>("");
  const [uploadedSourcePath, setUploadedSourcePath] = useState<string | null>(
    null,
  );
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);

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

  // Interactive browser preview playback state
  const [currentTime, setCurrentTime] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);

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

  useEffect(() => {
    return () => {
      if (localVideoUrl?.startsWith("blob:")) {
        URL.revokeObjectURL(localVideoUrl);
      }
    };
  }, [localVideoUrl]);

  const scenes = useMemo(
    () => session?.timeline?.scenes ?? [],
    [session],
  );

  const totalDuration = useMemo(() => {
    if (!session) return 0;
    if (session.timeline.duration > 0) return session.timeline.duration;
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

  const previewVideoSrc = useMemo(() => {
    if (localVideoUrl) return localVideoUrl;
    return unifiedMediaUrl(session?.source_url);
  }, [localVideoUrl, session?.source_url]);

  // Keep local browser preview playhead advancing smoothly (even without video audio)
  useEffect(() => {
    if (!isPlaying || !totalDuration) return;
    let frameId = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dt = (now - lastTs) / 1000;
      lastTs = now;
      setCurrentTime((prev) => {
        const next = prev + dt;
        if (next >= totalDuration) {
          setIsPlaying(false);
          return 0;
        }
        return next;
      });
      frameId = window.requestAnimationFrame(tick);
    };
    frameId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frameId);
  }, [isPlaying, totalDuration]);

  // Synchronize HTML5 <video> element playhead when available
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;
    if (Math.abs(vid.currentTime - currentTime) > 0.25) {
      try {
        vid.currentTime = currentTime;
      } catch {
        // ignore seek before metadata load
      }
    }
    if (isPlaying && vid.paused) {
      vid.play().catch(() => {});
    } else if (!isPlaying && !vid.paused) {
      vid.pause();
    }
  }, [isPlaying, currentTime, previewVideoSrc]);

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
    if (notice) setInfoBanner(notice);
    setErrorBanner(null);
  }

  async function handleVideoUpload(file: File) {
    setErrorBanner(null);
    setInfoBanner(null);
    const blob = URL.createObjectURL(file);
    setLocalVideoUrl((prev) => {
      if (prev?.startsWith("blob:")) URL.revokeObjectURL(prev);
      return blob;
    });
    setUploadedFileName(file.name);
    if (!title || title === "Talking-Head Edit") {
      setTitle(file.name.replace(/\.[^.]+$/, ""));
    }
    setUploadProgress(5);
    try {
      const res = await uploadVideoFile(file, (pct) => setUploadProgress(pct));
      setUploadedSourcePath(res.filePath);
      setUploadProgress(100);
      setInfoBanner(`Uploaded ${file.name} for preview and export.`);
    } catch (err) {
      setUploadProgress(null);
      setErrorBanner(
        err instanceof Error ? err.message : "Could not upload video file.",
      );
    }
  }

  async function handleTranscriptJsonFile(file: File) {
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      setTranscriptJson(parsed);
      if (typeof parsed.text === "string" && parsed.text.trim()) {
        setTranscriptText(parsed.text);
      }
      setInfoBanner(`Loaded cached transcript from ${file.name}.`);
      setErrorBanner(null);
    } catch {
      setErrorBanner("Transcript file must be valid JSON.");
    }
  }

  async function handleStartEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!transcriptJson && !transcriptText.trim()) {
      setErrorBanner(
        "Paste your spoken transcript or attach a cached transcript JSON to plan the edit.",
      );
      return;
    }

    setBusyAction("planning");
    setErrorBanner(null);
    setInfoBanner(null);
    try {
      const created = await createUnifiedSession({
        title: title.trim() || "Untitled Talking-Head Edit",
        source_path: uploadedSourcePath,
        prompt: prompt.trim(),
        content_type: contentType,
        style_influence: styleInfluence,
        reference_notes: referenceNotes.trim(),
        transcript: transcriptJson,
        transcript_text: transcriptJson ? null : transcriptText.trim(),
      });
      setCurrentTime(0);
      setIsPlaying(false);
      applyUpdatedSession(
        created,
        `Browser preview ready (${created.version_id}). No full video export has run yet.`,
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
          ? `Locked ${sceneId}. Revisions will preserve it.`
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
    sourceStart: number,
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
      applyUpdatedSession(
        updated,
        `Restored alternate take ${sourceId} (${updated.version_id}).`,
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
          ? `Exported ${result.exported_version_id} with verified preview-to-export parity.`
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
    if (scene.primitive === "kinetic_typo") {
      const rawLines = Array.isArray(params.lines) ? params.lines : [];
      const lines = rawLines.length
        ? rawLines.map((item) =>
            typeof item === "string"
              ? { text: item, accent: false }
              : {
                  text: String((item as Record<string, unknown>).text ?? ""),
                  accent: Boolean(
                    (item as Record<string, unknown>).accent ||
                      (item as Record<string, unknown>).underline,
                  ),
                },
          )
        : [{ text: scene.caption_text || "Headline beat", accent: true }];
      return (
        <div className={styles.previewOverlayKinetic}>
          {lines.map((line, idx) => (
            <div key={idx} className={styles.kineticLine}>
              <span className={line.accent ? styles.kineticAccent : undefined}>
                {line.text}
              </span>
            </div>
          ))}
        </div>
      );
    }

    if (scene.primitive === "concept_diagram") {
      const label = String(params.label ?? params.title ?? "Metric");
      const val = String(params.end_value ?? params.value ?? "0");
      const unit = String(params.unit ?? "");
      const sublabel = String(params.sublabel ?? "");
      return (
        <div className={styles.previewOverlayDiagram}>
          <span className={styles.diagramLabel}>{label}</span>
          <span className={styles.diagramValue}>
            {val}
            {unit ? ` ${unit}` : ""}
          </span>
          {sublabel ? <span className={styles.hint}>{sublabel}</span> : null}
        </div>
      );
    }

    if (scene.primitive === "split_overlay") {
      const cardTitle = String(
        params.card_title ?? params.label ?? "Highlight",
      );
      const cardMetric = String(
        params.card_metric ??
          params.end_value ??
          params.card_body ??
          "",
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
      scene.primitive === "full_bleed_broll" ||
      scene.primitive === "cutout_hero"
    ) {
      const heroLabel = String(
        params.hero ?? params.visual_prompt ?? humanizePrimitive(scene.primitive),
      );
      return (
        <div className={styles.previewOverlayDiagram}>
          <span className={styles.diagramLabel}>
            {humanizePrimitive(scene.primitive)}
          </span>
          <span>{heroLabel}</span>
        </div>
      );
    }

    return null;
  }

  function renderCaption(scene: UnifiedScene) {
    const words = scene.caption_words ?? [];
    const text = scene.caption_text?.trim() ?? "";
    if (!words.length && !text) return null;
    const posClass = captionPositionClass(scene.params?.caption_y);
    return (
      <div className={`${styles.previewCaption} ${posClass}`}>
        {words.length > 0
          ? words.map((w, idx) => {
              const active = currentTime >= w.start && currentTime <= w.end;
              return (
                <span
                  key={`${w.word}-${idx}`}
                  className={active ? styles.captionWordActive : undefined}
                >
                  {w.word}
                  {idx < words.length - 1 ? " " : ""}
                </span>
              );
            })
          : text}
      </div>
    );
  }

  const showVideoUnderlay =
    activeScene?.primitive === "speaker_camera" ||
    activeScene?.primitive === "split_overlay";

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
              Attach your recording and transcript, leave the direction blank to
              let the director make the first cut, preview every change
              instantly in your browser, and export only when you approve.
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
                  {uploadedFileName || "Upload talking-head recording (MP4 / MOV)"}
                </span>
                <span className={styles.hint}>
                  {uploadProgress !== null
                    ? uploadProgress >= 100
                      ? "Uploaded and ready for preview & final export"
                      : `Uploading… ${uploadProgress}%`
                    : "Stays isolated to your account for browser preview and explicit export."}
                </span>
              </div>
              <label className={styles.secondaryBtn}>
                <Upload size={14} aria-hidden="true" />
                <span>Choose video</span>
                <input
                  type="file"
                  accept="video/mp4,video/quicktime,video/webm"
                  className={styles.fileInputHidden}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void handleVideoUpload(file);
                  }}
                />
              </label>
            </div>

            <div className={styles.field}>
              <div className={styles.transportRow}>
                <label className={styles.label} htmlFor="th-transcript">
                  Transcript
                </label>
                <label className={styles.ghostBtn}>
                  <span>Load cached transcript JSON</span>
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
              <textarea
                id="th-transcript"
                className={styles.textarea}
                rows={4}
                value={transcriptText}
                onChange={(e) => {
                  setTranscriptText(e.target.value);
                  setTranscriptJson(null);
                }}
                placeholder="Paste spoken lines or load a cached Whisper transcript JSON…"
              />
            </div>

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
                    ? "Hide content & reference options"
                    : "Content type, style influence & reference"}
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
              </>
            ) : null}

            <div className={styles.formActions}>
              <span className={styles.hint}>
                Generates a live browser preview timeline first — zero full MP4
                render until you click Export.
              </span>
              <button
                type="submit"
                className={styles.primaryBtn}
                disabled={busyAction !== null}
              >
                <Sparkles size={15} aria-hidden="true" />
                <span>
                  {busyAction === "planning"
                    ? "Planning cut…"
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
          {/* Left rail: story summary, sequential scenes with lock toggles, alternate takes */}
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
                        setCurrentTime(scene.start + 0.01);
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
                        {scene.caption_text || scene.id}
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
              <div className={styles.panelBox}>
                <h3 className={styles.sectionHeading}>Alternate takes</h3>
                {session.alternate_takes.map((take, idx) => (
                  <div key={take.take_id ?? idx} className={styles.transportRow}>
                    <span className={styles.hint}>
                      {take.text || take.source_id || `Take ${idx + 1}`}
                    </span>
                    <button
                      type="button"
                      className={styles.ghostBtn}
                      onClick={() =>
                        void handleRestoreTake(
                          take.span_id || "span_1",
                          take.source_id || `alt_${idx + 1}`,
                          take.source_start ?? 0,
                          take.source_end,
                        )
                      }
                      disabled={busyAction !== null}
                    >
                      Restore
                    </button>
                  </div>
                ))}
              </div>
            ) : null}
          </aside>

          {/* Center stage: live 9:16 browser preview */}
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
              className={`${styles.previewFrame} ${surfaceClass(
                activeScene?.surface ?? session.timeline.surface_default,
              )}`}
              data-testid="live-preview-stage"
              data-active-scene={activeScene?.id ?? ""}
              data-active-primitive={activeScene?.primitive ?? ""}
            >
              {activeScene ? (
                <span className={styles.sceneCornerBadge}>
                  {session.locked_scene_ids.includes(activeScene.id) ? (
                    <Lock size={11} aria-hidden="true" />
                  ) : null}
                  <span>{activeScene.id}</span>
                </span>
              ) : null}

              {showVideoUnderlay ? (
                previewVideoSrc ? (
                  <video
                    ref={videoRef}
                    src={previewVideoSrc}
                    playsInline
                    muted={!isPlaying}
                    className={`${styles.previewVideo} ${
                      activeScene?.params?.fit_mode === "contain"
                        ? styles.previewVideoContain
                        : ""
                    } ${
                      activeScene?.params?.flip_x
                        ? styles.previewVideoFlipped
                        : ""
                    }`}
                  />
                ) : (
                  <div className={styles.previewFallbackStage}>
                    <strong>Speaker frame</strong>
                    <span className={styles.hint}>
                      {humanizePrimitive(activeScene?.primitive ?? "")}
                    </span>
                  </div>
                )
              ) : null}

              {activeScene ? renderPreviewOverlay(activeScene) : null}
              {activeScene ? renderCaption(activeScene) : null}
            </div>

            <div className={styles.transportBar}>
              <div className={styles.transportRow}>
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
                <span className={styles.mono}>
                  {formatTime(currentTime)} / {formatTime(totalDuration)}
                </span>
              </div>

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
                        setCurrentTime(sc.start + 0.01);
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

          {/* Right rail: localized conversational revision, memory, explicit export & parity */}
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
                Director & Export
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
                        : "Ask for a targeted change (e.g. 'switch this beat to dark kinetic type' or 'move captions lower')…"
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
                            { caption_y: "lower_third" },
                            "Move caption to lower third",
                          )
                        }
                      >
                        Lower-third caption
                      </button>
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        disabled={selectedSceneLocked || busyAction !== null}
                        onClick={() =>
                          void handleQuickScenePatch(
                            { caption_y: "bottom" },
                            "Move caption to bottom",
                          )
                        }
                      >
                        Bottom caption
                      </button>
                    </div>
                  </div>
                ) : null}

                {/* Explicit Export & Preview/Export Parity Panel */}
                <div className={styles.panelBox} data-testid="export-panel">
                  <div className={styles.transportRow}>
                    <h3 className={styles.sectionHeading}>
                      Approved export & QA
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
                        : `${session.qa_report.error_count} QA issue(s)`}
                    </span>
                  </div>
                  <span className={`${styles.hint} ${styles.mono}`}>
                    Target: {session.version_id} ·{" "}
                    {session.timeline_hash.slice(0, 12)}
                  </span>

                  {exportResult ? (
                    <>
                      <ul
                        className={styles.parityList}
                        data-testid="parity-check-list"
                      >
                        <li className={styles.parityRow}>
                          <span>Preview / export parity</span>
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
                          <span>Approved version & hash</span>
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
                      Revisions stay in instant browser preview. Click Export
                      approved video above when this cut is ready to render.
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
