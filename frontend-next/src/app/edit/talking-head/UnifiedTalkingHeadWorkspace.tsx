"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { PreviewAudio } from "@/lib/unified-preview-audio";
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
import MetricCardPreview, { contrastRatio, isMetricCardDiagramKind } from "./MetricCards";
import MockUiPreview, { isMockUiDiagramKind } from "./MockUi";
import HookTrialsPanel from "./HookTrialsPanel";
import SpeakerOverlay from "./SpeakerOverlay";
import { resolveSpeakerLayoutState, rectToPercentStyle } from "@/lib/speaker-layouts";
import ReferenceReview from "./ReferenceReview";
import {
  createUnifiedSession,
  parsePreferenceValue,
  exportUnifiedSession,
  getCreatorMemory,
  getUnifiedEditStatus,
  getUnifiedSession,
  listUnifiedSessions,
  pollUnifiedJob,
  renderUnifiedDraft,
  renderUnifiedPickup,
  redoUnifiedSession,
  resetCreatorMemory,
  restoreUnifiedAlternateTake,
  reviseUnifiedSession,
  startUnifiedExportJob,
  startUnifiedSessionJob,
  toggleUnifiedSceneLock,
  undoUnifiedSession,
  UnifiedEditApiError,
  unifiedMediaUrl,
  updateCreatorMemory,
  uploadUnifiedMedia,
  type CreatorMemoryState,
  type UnifiedContentType,
  type UnifiedEditJob,
  type UnifiedEditStatus,
  type UnifiedDraftResult,
  type UnifiedExportResult,
  type UnifiedScene,
  type UnifiedSessionState,
  type UnifiedSessionSummary,
  type UnifiedSourceSpan,
  type UnifiedStyleInfluence,
  type UploadedMediaItem,
} from "@/lib/unified-edit-api";
import {
  speakerWindow,
  easeOutCubic,
  computeArcFlowState,
  computeComparisonState,
  computeCounterDisplay,
  kineticHeadline,
  headlineInkOffset,
  speakerShade,
  computeSceneTransitionState,
  computeStepCardsState,
  DEFAULT_UNIFIED_PALETTE,
  resolveConceptHeader,
  resolvePaletteColor,
  resolveSurfaceColors,
} from "@/lib/unified-preview-math";
import {
  buildPreviewFontStack,
  computeCaptionVerticalOffsets,
  fitTextBlock,
  getLineHeightForText,
  hasDevanagari,
  previewTextStyle,
  splitScriptRuns,
  type PreviewFontRole,
} from "@/lib/unified-typography";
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

type VideoFrameMeta = { mediaTime: number; presentedFrames: number };
type FrameCallbackVideo = HTMLVideoElement & {
  requestVideoFrameCallback?: (
    cb: (now: DOMHighResTimeStamp, metadata: VideoFrameMeta) => void,
  ) => number;
  cancelVideoFrameCallback?: (handle: number) => void;
};

function seekVideoElement(el: HTMLVideoElement | null, sec: number): void {
  if (!el) return;
  try {
    if (Math.abs(el.currentTime - sec) > 0.005) {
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

const surfaceColorsFor = resolveSurfaceColors;

// Mirror surfaces.py draw_centered_text: wrap long Latin, Hindi/Devanagari,
// and Hinglish lines cleanly on word/cluster boundaries with per-script runs,
// while keeping short single-line Latin headlines scaled and ink-centered.
const swatches = [
  ["ink", "#FAF8F3", "#141519"], ["paper", "#141519", "#FAF8F3"],
  ["cobalt", "#FFFFFF", "#2546D8"], ["lemon", "#141519", "#FFDA68"],
  ["mint", "#141519", "#9CE9CF"],
] as const;

function readable(fg: string, bg: string) {
  if (contrastRatio(fg, bg) >= 4.5) return fg;
  return contrastRatio("#000000", bg) >= 4.5 ? "#000000" : "#FFFFFF";
}

function FittedLine({
  children,
  headline,
  text,
  role = "sans",
  baseSizePx,
  maxWidthPx,
  maxLines,
  maxHeightPx,
  frameWidth = 1080,
}: {
  children: React.ReactNode;
  headline?: string;
  text?: string;
  role?: PreviewFontRole;
  baseSizePx?: number;
  maxWidthPx?: number;
  maxLines?: number;
  maxHeightPx?: number;
  frameWidth?: number;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const rawText = text ?? (typeof children === "string" ? children : undefined);
  const multiPlan = useMemo(() => {
    if (!rawText || !baseSizePx || (!hasDevanagari(rawText) && rawText.length < 22)) {
      return null;
    }
    return fitTextBlock({
      text: rawText,
      baseSize: baseSizePx,
      maxWidth: maxWidthPx ?? frameWidth * 0.78,
      role,
      maxLines,
      maxHeight: maxHeightPx,
    });
  }, [rawText, baseSizePx, maxWidthPx, frameWidth, role, maxLines, maxHeightPx]);

  useLayoutEffect(() => {
    const box = ref.current;
    const line = box?.firstElementChild;
    if (!box || !(line instanceof HTMLElement)) return;
    const fit = () => {
      const scale = Math.min(1, box.clientWidth / Math.max(1, line.offsetWidth));
      let offset = "";
      if (headline && !hasDevanagari(headline)) {
        const ctx = document.createElement("canvas").getContext("2d");
        if (ctx) {
          const style = getComputedStyle(line);
          ctx.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
          const { x, y } = headlineInkOffset(ctx.measureText(headline));
          offset = ` translate(${x}px, ${y}px)`;
        }
      }
      line.style.transform = `scale(${scale})${offset}`;
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(box);
    observer.observe(line);
    return () => observer.disconnect();
  }, [headline, multiPlan]);

  if (multiPlan && multiPlan.lines.length > 0) {
    const textStyle = previewTextStyle(multiPlan, role, frameWidth);
    return (
      <span ref={ref} className={styles.lineBox}>
        <span style={textStyle}>
          {multiPlan.lines.map((ln, lineIdx) => (
            <span key={lineIdx} style={{ display: "block" }}>
              {splitScriptRuns(ln, role).map((run, runIdx) => (
                <span
                  key={runIdx}
                  lang={run.lang}
                  style={{
                    fontFamily: buildPreviewFontStack(role, run.script),
                    fontStyle: run.fontStyle,
                  }}
                >
                  {run.text}
                </span>
              ))}
            </span>
          ))}
        </span>
      </span>
    );
  }
  return <span ref={ref} className={styles.lineBox}><span>{children}</span></span>;
}

interface UnifiedTalkingHeadWorkspaceProps {
  owner: string;
  onSwitchClassic?: () => void;
  initialStatus?: UnifiedEditStatus | null;
  initialSession?: UnifiedSessionState | null;
  initialExportResult?: UnifiedExportResult | null;
}

export default function UnifiedTalkingHeadWorkspace(props: UnifiedTalkingHeadWorkspaceProps) {
  const [project, setProject] = useState(0);
  // A new edit must discard the entire draft, including media, transcript and
  // opt-in fields. Saved preferences and sessions reload from the owner API.
  return (
    <TalkingHeadProject
      key={`${props.owner}:${project}`}
      {...props}
      initialSession={project === 0 ? props.initialSession : null}
      initialExportResult={project === 0 ? props.initialExportResult : null}
      onNewEdit={() => setProject((value) => value + 1)}
    />
  );
}

function TalkingHeadProject({
  onNewEdit,
  owner,
  onSwitchClassic,
  initialStatus = null,
  initialSession = null,
  initialExportResult = null,
}: UnifiedTalkingHeadWorkspaceProps & { onNewEdit: () => void }) {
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
  const [draftResult, setDraftResult] = useState<UnifiedDraftResult | null>(null);
  const [rightTab, setRightTab] = useState<"director" | "memory">("director");

  // Intake form state ("Just edit it" works with raw upload + ZERO manual transcript!)
  const [title, setTitle] = useState("Talking-Head Edit");
  const [prompt, setPrompt] = useState("");
  const [contentType, setContentType] =
    useState<UnifiedContentType>("educational");
  const [styleInfluence, setStyleInfluence] =
    useState<UnifiedStyleInfluence>("auto");
  const [referenceMedia, setReferenceMedia] = useState<UploadedMediaItem[]>([]);
  const [selectedReferenceId, setSelectedReferenceId] = useState<string | null>(null);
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
  const [prefKey, setPrefKey] = useState("caption_y");
  const [prefValue, setPrefValue] = useState("0.76");

  // Async flags, durable HTTP 202 job progress & messages
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [activeJob, setActiveJob] = useState<UnifiedEditJob | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);
  const activeJobStorageKey = `relativ_unified_active_job:${owner}`;

  // Continuous span-driven browser preview state
  const [currentTime, setCurrentTime] = useState(0);
  const currentTimeRef = useRef(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [originalSession, setOriginalSession] = useState<string | null>(null);
  const original = !!session && originalSession === session.session_id;
  const [isMuted, setIsMuted] = useState(false);
  const videoRefs = useRef<Record<string, HTMLVideoElement | null>>({});
  const previewAudio = useRef<PreviewAudio | null>(null);
  useEffect(() => () => {
    previewAudio.current?.dispose();
    previewAudio.current = null;
  }, [session?.session_id]);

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

  // Recover an in-flight background editing job seamlessly after a browser refresh
  useEffect(() => {
    if (typeof window === "undefined") return;
    let savedJobId = "";
    try {
      savedJobId = window.sessionStorage.getItem(activeJobStorageKey) ?? "";
    } catch {
      return;
    }
    if (!savedJobId) return;
    const ac = new AbortController();
    pollUnifiedJob<UnifiedSessionState | UnifiedExportResult>(savedJobId, {
      onProgress: (j) => {
        setBusyAction(j.kind === "export_session" ? "exporting" : "planning");
        setActiveJob(j);
      },
      signal: ac.signal,
    })
      .then((done) => {
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        setActiveJob(null);
        if (done.kind === "create_session" && done.result) {
          const created = done.result as UnifiedSessionState;
          setCurrentTime(0);
          setIsPlaying(false);
          setSession(created);
          setSelectedSceneId(created.timeline.scenes[0]?.id ?? "");
          setInfoBanner(
            `Resumed & opened preview (${created.version_id} · ${created.timeline.scenes.length} scenes).`,
          );
        } else if (done.kind === "export_session" && done.result) {
          setExportResult(done.result as UnifiedExportResult);
          setInfoBanner("Resumed completed approved export.");
        }
      })
      .catch((err) => {
        if (ac.signal.aborted) return;
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        setActiveJob(null);
        setErrorBanner(
          err instanceof Error ? err.message : "Background editing job failed.",
        );
      })
      .finally(() => {
        if (!ac.signal.aborted) setBusyAction(null);
      });
    return () => ac.abort();
  }, [activeJobStorageKey]);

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

  const activeSceneIndex: number = useMemo(() => {
    if (!scenes.length) return -1;
    const idx = scenes.findIndex(
      (sc) => currentTime >= sc.start && currentTime < sc.end,
    );
    return idx >= 0 ? idx : scenes.length - 1;
  }, [scenes, currentTime]);

  const activeScene: UnifiedScene | null =
    activeSceneIndex >= 0 ? scenes[activeSceneIndex] : null;

  const prevScene: UnifiedScene | null =
    activeSceneIndex > 0 ? scenes[activeSceneIndex - 1] : null;

  const transitionState = useMemo(
    () =>
      computeSceneTransitionState(
        currentTime,
        activeScene,
        prevScene,
        session?.timeline?.art_direction?.pacing?.transition_sec ?? 0.16,
        session?.timeline?.art_direction?.palette,
      ),
    [currentTime, activeScene, prevScene, session],
  );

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

  const activeIsSpeaker =
    activeScene?.primitive === "speaker_camera" || activeScene?.primitive === "split_overlay";
  const outgoingIsSpeaker = transitionState.showOutgoing &&
    (prevScene?.primitive === "speaker_camera" || prevScene?.primitive === "split_overlay");
  const showSpeakerVisual = activeIsSpeaker || outgoingIsSpeaker;
  const shade = speakerShade(
    (activeIsSpeaker ? activeScene : prevScene)?.params?.shade,
    session?.timeline.art_direction?.texture?.shade_strength,
  );
  const speakerScene = !activeIsSpeaker && outgoingIsSpeaker ? prevScene : activeScene;
  const speakerTime = speakerScene && speakerScene !== activeScene
    ? Math.max(speakerScene.start, speakerScene.end - 1 / (session?.timeline.fps || 30))
    : currentTime;
  const activeCamera = cameraTracks.find(
    (seg) => speakerTime >= seg.start && speakerTime < seg.end,
  );
  const speakerParams = { ...activeCamera, ...speakerScene?.params };
  const [aspects, setAspects] = useState<Record<string, number>>({});
  const frameWidth = session?.timeline.width || 1080;
  const frameHeight = session?.timeline.height || 1920;
  const visuals = session?.timeline.assets ?? {};
  const layout = session && speakerScene?.primitive === "speaker_camera" && speakerScene.params?.speaker_layout
    ? resolveSpeakerLayoutState(session.timeline, speakerScene, speakerTime, {
      sourceAspect: aspects[activeSourceId],
      assetAvailability: Object.fromEntries(Object.entries(visuals).map(([id, a]) => [id, !!a.asset_url])),
      assetAspects: Object.fromEntries(Object.entries(visuals).map(([id, a]) => [id, a.aspect ?? 16 / 9])),
      maskDescriptor: visuals[String(speakerScene.params.mask_asset_id)]?.matte ?? {valid:false},
    }) : null;
  const frame = layout?.speaker_crop ?? speakerWindow(
    aspects[activeSourceId] || frameWidth / frameHeight,
    frameWidth / frameHeight,
    speakerParams,
    speakerScene ? (speakerTime - speakerScene.start) / (speakerScene.end - speakerScene.start) : 0,
  );
  const backdrop = useRef<HTMLCanvasElement>(null);
  const showBackdrop = showSpeakerVisual && frame.height < 1;
  // Use the same decoded video for the blurred margins. Never create a second
  // media clock or a second audio stream for the background. Prefer
  // requestVideoFrameCallback when supported so margins stay frame-locked.
  useEffect(() => {
    const video = videoRefs.current[activeSourceId] as FrameCallbackVideo | null;
    const canvas = backdrop.current;
    if (!video || !canvas || !showBackdrop) return;
    const context = canvas.getContext("2d");
    const draw = () => {
      if (video.readyState >= 2) context?.drawImage(video, 0, 0, canvas.width, canvas.height);
    };
    draw();
    let vfcId: number | null = null;
    let active = true;
    const scheduleFrame = () => {
      if (!active || typeof video.requestVideoFrameCallback !== "function") return;
      vfcId = video.requestVideoFrameCallback(() => {
        draw();
        scheduleFrame();
      });
    };
    scheduleFrame();
    video.addEventListener("seeked", draw);
    video.addEventListener("loadeddata", draw);
    video.addEventListener("timeupdate", draw);
    return () => {
      active = false;
      if (vfcId !== null && typeof video.cancelVideoFrameCallback === "function") {
        video.cancelVideoFrameCallback(vfcId);
      }
      video.removeEventListener("seeked", draw);
      video.removeEventListener("loadeddata", draw);
      video.removeEventListener("timeupdate", draw);
    };
  }, [activeSourceId, showBackdrop, aspects]);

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
      activeEl?.pause();
      // Version changes can swap sources without moving the cut-time cursor.
      seekVideoElement(activeEl, mapCutTimeToSourceTime(activeSpan, currentTimeRef.current));
      return;
    }

    if (activeEl) {
      const desiredSrc = mapCutTimeToSourceTime(
        activeSpan,
        currentTimeRef.current,
      );
      seekVideoElement(activeEl, desiredSrc);
      activeEl.play().catch((error) => {
        if (error?.name === "AbortError") return;
        setIsPlaying(false);
        setErrorBanner("Could not play this recording. Check the source file and try again.");
      });
    }

    // Prefer requestVideoFrameCallback (mediaTime) when supported so captions,
    // counters, and transitions lock to the video frame's presentation timestamp;
    // keep requestAnimationFrame fallback for browsers/mocks without rVFC.
    let rafId = 0;
    let vfcId: number | null = null;
    let cancelled = false;
    let lastPerf = performance.now();

    const advanceFromSourceTime = (el: HTMLVideoElement, srcT: number): boolean => {
      if (!activeSpan) return false;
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
          return true;
        }
        el.pause();
        setIsPlaying(false);
        currentTimeRef.current = 0;
        setCurrentTime(0);
        return false;
      }
      const mappedCut =
        activeSpan.cut_start + Math.max(0, srcT - activeSpan.source_start);
      const clamped = Math.min(totalDuration, mappedCut);
      currentTimeRef.current = clamped;
      setCurrentTime(clamped);
      return true;
    };

    const frameVideo = activeEl as FrameCallbackVideo | null;
    const useRvfc =
      Boolean(frameVideo && activeSpan) &&
      typeof frameVideo?.requestVideoFrameCallback === "function";

    if (useRvfc && frameVideo?.requestVideoFrameCallback) {
      const onVideoFrame = (_now: DOMHighResTimeStamp, meta: VideoFrameMeta) => {
        if (cancelled) return;
        const el = videoRefs.current[activeSourceId] as FrameCallbackVideo | null;
        if (!el || !activeSpan) return;
        if ((!el.paused || el.ended) && !el.seeking && el.readyState >= 2) {
          const mediaT = Number.isFinite(meta?.mediaTime) ? meta.mediaTime : el.currentTime;
          if (!advanceFromSourceTime(el, mediaT)) return;
        }
        if (!cancelled && typeof el.requestVideoFrameCallback === "function") {
          vfcId = el.requestVideoFrameCallback(onVideoFrame);
        }
      };
      vfcId = frameVideo.requestVideoFrameCallback(onVideoFrame);
      return () => {
        cancelled = true;
        if (vfcId !== null && typeof frameVideo.cancelVideoFrameCallback === "function") {
          frameVideo.cancelVideoFrameCallback(vfcId);
        }
      };
    }

    const tick = (now: number) => {
      if (cancelled) return;
      const el = videoRefs.current[activeSourceId];
      if (el && (!el.paused || el.ended) && !el.seeking && el.readyState >= 2 && activeSpan) {
        if (!advanceFromSourceTime(el, el.currentTime)) return;
      } else if (!el || !activeSpan) {
        // Never advance the cut clock while a real source buffers or seeks.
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
    return () => {
      cancelled = true;
      window.cancelAnimationFrame(rafId);
    };
  }, [isPlaying, activeSourceId, activeSpan, spans, totalDuration, session]);

  function applyUpdatedSession(next: UnifiedSessionState, notice?: string) {
    if (next.session_id !== session?.session_id) setDraftResult(null);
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

  async function handleUploadRecordings(fileList: FileList, referenceOnly = false) {
    const files = Array.from(fileList);
    if (!files.length) return;
    setUploadingMedia(true);
    setErrorBanner(null);
    setInfoBanner(null);
    try {
      const added = await uploadUnifiedMedia(files);
      if (referenceOnly) {
        setReferenceMedia((prev) => [...prev, ...added]);
        return;
      }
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
      const payload = {
        title: title.trim() || "Untitled Talking-Head Edit",
        media_ids: uploadedMedia.map((m) => m.media_id),
        prompt: prompt.trim(),
        content_type: contentType,
        style_influence: styleInfluence,
        reference_id: selectedReferenceId ?? undefined,
        transcript: transcriptJson,
      };
      let created: UnifiedSessionState;
      try {
        const started = await startUnifiedSessionJob(payload);
        setActiveJob(started);
        try {
          window.sessionStorage.setItem(activeJobStorageKey, started.job_id);
        } catch {}
        const finished = await pollUnifiedJob<UnifiedSessionState>(started.job_id, {
          onProgress: (j) => setActiveJob(j),
        });
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        setActiveJob(null);
        if (!finished.result) {
          throw new Error("Editing job finished without returning a preview session.");
        }
        created = finished.result;
      } catch (jobErr) {
        setActiveJob(null);
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        if (jobErr instanceof UnifiedEditApiError && jobErr.status === 404) {
          created = await createUnifiedSession(payload);
        } else {
          throw jobErr;
        }
      }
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
      let result: UnifiedExportResult;
      try {
        const started = await startUnifiedExportJob(
          session.session_id,
          session.version_id,
          session.timeline_hash,
          true,
        );
        setActiveJob(started);
        try {
          window.sessionStorage.setItem(activeJobStorageKey, started.job_id);
        } catch {}
        const finished = await pollUnifiedJob<UnifiedExportResult>(started.job_id, {
          onProgress: (j) => setActiveJob(j),
        });
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        setActiveJob(null);
        if (!finished.result) {
          throw new Error("Export job finished without returning an export artifact.");
        }
        result = finished.result;
      } catch (jobErr) {
        setActiveJob(null);
        try {
          window.sessionStorage.removeItem(activeJobStorageKey);
        } catch {}
        if (jobErr instanceof UnifiedEditApiError && jobErr.status === 404) {
          result = await exportUnifiedSession(
            session.session_id,
            session.version_id,
            session.timeline_hash,
            true,
          );
        } else {
          throw jobErr;
        }
      }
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

  async function handleRenderDraft() {
    if (!session) return;
    setBusyAction("drafting");
    setErrorBanner(null);
    try {
      const result = await renderUnifiedDraft(session.session_id, {
        version_id: session.version_id,
        timeline_hash: session.timeline_hash,
        short_side: 480,
      });
      setDraftResult(result);
      setInfoBanner(
        `Rendered ${result.width}x${result.height} draft for ${result.version_id} (${result.strategy}).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Draft render failed.",
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handlePickupDraft() {
    if (!session || !draftResult) return;
    setBusyAction("pickup");
    setErrorBanner(null);
    try {
      const result = await renderUnifiedPickup(session.session_id, {
        mode: "draft",
        version_id: session.version_id,
        timeline_hash: session.timeline_hash,
        base_artifact_id: draftResult.draft_id,
        base_version_id: draftResult.version_id,
        base_timeline_hash: draftResult.timeline_hash,
        short_side: 480,
      });
      setDraftResult({
        ...draftResult,
        draft_id: result.artifact_id,
        download_url: result.download_url,
        version_id: result.version_id,
        timeline_hash: result.timeline_hash,
        source_map_hash: result.source_map_hash,
        strategy: result.strategy,
        fallback_reason: result.fallback_reason,
        frames_rendered: result.frames_rendered,
        frames_reused: result.frames_reused,
        dirty_scene_id: result.dirty_scene_id,
      });
      setInfoBanner(
        `Updated draft ${result.version_id} via ${result.strategy} (reused ${result.frames_reused}/${result.frames_written} frames).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Pickup draft render failed.",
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
        value: parsePreferenceValue(prefKey.trim(), prefValue),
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

  const typography = session?.timeline.art_direction?.typography;
  function fontSize(px: number, hero = true) {
    const scale = hero ? typography?.hero_scale : typography?.caption_scale;
    return `${(100 * px * (scale ?? 1)) / frameWidth}cqw`;
  }

  function renderPreviewOverlay(scene: UnifiedScene, evalTime: number = currentTime) {
    const params = scene.params ?? {};
    const palette = session?.timeline?.art_direction?.palette;
    const pal = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
    const scSurface = String(
      params.surface ?? scene.surface ?? session?.timeline.surface_default ?? "paper",
    );
    const colors = surfaceColorsFor(scSurface, palette);
    if (scene.primitive === "kinetic_typo") {
      colors.text = readable(colors.text, colors.bg);
      colors.accent = readable(resolvePaletteColor(params.kicker_color, colors.accent, pal), colors.bg);
    }
    const rel = Math.max(0, evalTime - scene.start);
    const dur = Math.max(0.1, scene.end - scene.start);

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

      const headline = kineticHeadline(rel);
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
              style={{ color: colors.accent, fontSize: fontSize(56, false),
                ...(useAnchoredLayout && {
                  top: `${100 * Number(params.kicker_y_norm ?? .325)}%`,
                  left: "9%", right: "11%", letterSpacing: "normal", textTransform: "none",
                }) }}
            >
              {useAnchoredLayout ? (
                <FittedLine
                  text={kicker}
                  role="sans"
                  baseSizePx={56 * (typography?.caption_scale ?? 1)}
                  maxWidthPx={frameWidth * 0.8}
                  maxLines={2}
                  frameWidth={frameWidth}
                >
                  {kicker}
                </FittedLine>
              ) : (
                kicker
              )}
            </span>
          ) : null}
          <div
            className={`${styles.previewOverlayKinetic} ${
              useAnchoredLayout ? styles.previewCardHeroAnchored : ""
            }`}
          >
            {lines.map((line, idx) => (
              <div key={idx} className={styles.previewHeroSerif}
                style={useAnchoredLayout ? {
                  width: "76cqw", alignSelf: "center",
                  translate: `-1cqw ${headline.offset / 10.8}cqw`,
                  fontSize: fontSize(Number(params.hero_size ?? 190)),
                } : undefined}>
                <FittedLine
                  headline={useAnchoredLayout ? line.text : undefined}
                  text={line.text}
                  role="serif_italic"
                  baseSizePx={Number(params.hero_size ?? 190) * (typography?.hero_scale ?? 1)}
                  maxWidthPx={frameWidth * 0.76}
                  maxLines={useAnchoredLayout ? 2 : 3}
                  frameWidth={frameWidth}
                ><span
                  style={{
                    color:
                      line.accent && line.stroke !== "underline"
                        ? colors.accent
                        : colors.text,
                    textDecoration:
                      line.stroke === "strike" ? "line-through" : undefined,
                    background: useAnchoredLayout
                      ? `linear-gradient(${colors.accent} 0 0) left bottom / ${headline.stroke * 100}% 1cqw no-repeat`
                      : undefined,
                    borderBottom:
                      !useAnchoredLayout && line.stroke === "underline"
                        ? `2px solid ${colors.accent}`
                        : undefined,
                    paddingBottom: line.stroke === "underline" ? (useAnchoredLayout ? "2.5cqw" : 4) : undefined,
                  }}
                >
                  {line.text}
                </span></FittedLine>
              </div>
            ))}
          </div>
        </div>
      );
    }

    if (scene.primitive === "concept_diagram") {
      const dkind = String(params.diagram_kind ?? "arc_flow");
      const { kicker, hero } = resolveConceptHeader(rel, params);
      const label = String(params.label ?? "");
      const accentColor = resolvePaletteColor(
        params.accent_color,
        colors.accent,
        pal,
      );

      if (isMetricCardDiagramKind(dkind)) {
        return <MetricCardPreview rel={rel} dur={dur} params={params} palette={pal} surface={scSurface} includeSurface />;
      }
      if (isMockUiDiagramKind(dkind)) {
        return (
          <div
            className={styles.previewCardSurface}
            style={{ background: colors.bg, color: colors.text }}
          >
            {kicker ? (
              <span
                className={`${styles.previewKicker} ${styles.conceptHeaderKicker}`}
                style={{ color: colors.text, left: "9%", right: "11%", letterSpacing: "normal", top: `${100 * Number(params.kicker_y_norm ?? .205)}%`, fontSize: fontSize(50, false) }}
              >
                <FittedLine>{kicker}</FittedLine>
              </span>
            ) : null}
            {hero ? (
              <div
                className={`${styles.previewHeroSerif} ${styles.conceptHeaderHero}`}
                style={{ color: colors.text, left: "8%", right: "10%", top: `${100 * Number(params.hero_y_norm ?? .29)}%`, fontSize: fontSize(Number(params.hero_size ?? 168)) }}
              >
                <FittedLine>{hero}</FittedLine>
              </div>
            ) : null}
            <div style={{ position: "absolute", inset: 0 }}>
              <MockUiPreview
                rel={rel}
                dur={dur}
                params={{ ...params, diagram_kind: dkind }}
                palette={pal}
                surface={scSurface}
              />
            </div>
          </div>
        );
      }

      if (dkind === "counter") {
        const counter = computeCounterDisplay(rel, dur, params);
        return (
          <div
            className={styles.previewCardSurface}
            style={{ background: colors.bg, color: colors.text }}
          >
            {kicker ? (
              <span
                className={`${styles.previewKicker} ${styles.conceptHeaderKicker}`}
                style={{ color: colors.text, fontSize: fontSize(50, false) }}
              >
                {kicker}
              </span>
            ) : null}
            {hero ? (
              <div
                className={`${styles.previewHeroSerif} ${styles.conceptHeaderHero}`}
                style={{ color: colors.text, fontSize: fontSize(Number(params.hero_size ?? 168)) }}
              >
                <FittedLine>{hero}</FittedLine>
              </div>
            ) : null}
            <div className={`${styles.conceptCenterAnchor} ${styles.counterAnchor}`}>
              <div
                className={styles.diagramValue}
                style={{ color: accentColor, fontSize: fontSize(230) }}
                data-testid="preview-counter-value"
              >
                <FittedLine>{counter.text}</FittedLine>
              </div>
              {label ? (
                <span
                  className={styles.diagramCounterLabel}
                  style={{ color: colors.text, fontSize: fontSize(54, false) }}
                >
                  {label}
                </span>
              ) : null}
            </div>
          </div>
        );
      }

      if (dkind === "step_cards") {
        const cards = computeStepCardsState(rel, dur, params).filter(
          (c) => c.visible,
        );
        return (
          <div
            className={styles.previewCardSurface}
            style={{ background: colors.bg, color: colors.text }}
          >
            {kicker ? (
              <span
                className={`${styles.previewKicker} ${styles.conceptHeaderKicker}`}
                style={{ color: colors.text, fontSize: fontSize(50, false) }}
              >
                {kicker}
              </span>
            ) : null}
            {hero ? (
              <div
                className={`${styles.previewHeroSerif} ${styles.conceptHeaderHero}`}
                style={{ color: colors.text, fontSize: fontSize(Number(params.hero_size ?? 168)) }}
              >
                {hero}
              </div>
            ) : null}
            <div className={styles.conceptCenterAnchor}>
              <div className={styles.stepCardsList} data-testid="preview-step-cards">
                {cards.map((card) => (
                  <div
                    key={card.badge}
                    className={styles.stepCardItem}
                    style={{
                      background: card.isLatest ? pal.paper : pal.dark,
                      color: card.isLatest ? pal.ink : pal.light_text,
                      border: `2px solid ${card.isLatest ? accentColor : pal.muted_text}`,
                      transform: `translateY(${card.slidePx}px)`,
                    }}
                  >
                    <span
                      className={styles.stepCardBadge}
                      style={{ background: accentColor, color: pal.ink }}
                    >
                      {card.badge}
                    </span>
                    <span className={styles.stepCardLabel}>{card.label}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        );
      }

      if (dkind === "comparison") {
        const [leftCard, rightCard] = computeComparisonState(rel, dur, params);
        const visibleCards = [leftCard, rightCard].filter((c) => c.visible);
        return (
          <div
            className={styles.previewCardSurface}
            style={{ background: colors.bg, color: colors.text }}
          >
            {kicker ? (
              <span
                className={`${styles.previewKicker} ${styles.conceptHeaderKicker}`}
                style={{ color: colors.text, fontSize: fontSize(50, false) }}
              >
                {kicker}
              </span>
            ) : null}
            {hero ? (
              <div
                className={`${styles.previewHeroSerif} ${styles.conceptHeaderHero}`}
                style={{ color: colors.text, fontSize: fontSize(Number(params.hero_size ?? 168)) }}
              >
                {hero}
              </div>
            ) : null}
            <div className={styles.conceptCenterAnchor}>
              <div className={styles.comparisonGrid} data-testid="preview-comparison">
                {visibleCards.map((card) => (
                  <div
                    key={card.side}
                    className={styles.comparisonCard}
                    style={{
                      background: card.highlight ? pal.paper : pal.primary,
                      color: card.highlight ? pal.ink : pal.light_text,
                      border: `${card.highlight ? 2 : 1.5}px solid ${card.highlight ? accentColor : "#4A556E"}`,
                      transform: `translateY(${card.slidePx}px)`,
                    }}
                  >
                    <span
                      className={styles.comparisonLabel}
                      style={{ color: card.highlight ? pal.primary : "#D5DCEB" }}
                    >
                      {card.label}
                    </span>
                    <span className={styles.comparisonTitle}>{card.title}</span>
                    {card.detail ? (
                      <span className={styles.comparisonDetail}>{card.detail}</span>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          </div>
        );
      }

      // Default: arc_flow matching `_draw_arc_flow`
      const arc = computeArcFlowState(rel, dur, params);
      return (
        <div
          className={styles.previewCardSurface}
          style={{ background: colors.bg, color: colors.text }}
        >
          {kicker ? (
            <span
              className={`${styles.previewKicker} ${styles.conceptHeaderKicker}`}
              style={{ color: colors.text, left: "9%", right: "11%", letterSpacing: "normal", top: `${100 * Number(params.kicker_y_norm ?? .205)}%`, fontSize: fontSize(50, false) }}
            >
              <FittedLine>{kicker}</FittedLine>
            </span>
          ) : null}
          {hero ? (
            <div
              className={`${styles.previewHeroSerif} ${styles.conceptHeaderHero}`}
              style={{ color: colors.text, left: "8%", right: "10%", translate: "0 -0.055em", top: `${100 * Number(params.hero_y_norm ?? .29)}%`, fontSize: fontSize(Number(params.hero_size ?? 168)) }}
            >
              <FittedLine>{hero}</FittedLine>
            </div>
          ) : null}
          <div style={{ position: "absolute", inset: 0 }}>
            <svg viewBox="0 0 1080 1920" width="100%" aria-hidden="true">
              <polyline
                points={arc.svgPath}
                fill="none"
                stroke={colors.muted}
                strokeWidth="3"
                opacity="0.45"
              />
              {arc.activePolyline ? (
                <polyline
                  points={arc.activePolyline}
                  fill="none"
                  stroke={accentColor}
                  strokeWidth="7"
                />
              ) : null}
              {arc.nodes.map((node) => (
                <g key={`${node.index}-${node.label}`}>
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r={node.reached ? 15 : 11}
                    fill={node.reached ? colors.text : colors.muted}
                    stroke={pal.ink}
                    strokeWidth="3"
                  />
                  {(() => {
                    const nodeX = Math.max(172.8, Math.min(907.2, node.x));
                    const nodePlan = fitTextBlock({
                      text: node.label,
                      baseSize: 44 * (typography?.caption_scale ?? 1),
                      maxWidth: 1080 * 0.28,
                      maxHeight: 130,
                      maxLines: 2,
                      role: "sans",
                    });
                    const step = nodePlan.fontSize * nodePlan.lineHeight;
                    const startY = node.y - 84 - ((nodePlan.lines.length - 1) * step) / 2;
                    return (
                      <text
                        x={nodeX}
                        y={startY}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fontFamily={buildPreviewFontStack("sans", nodePlan.scriptProfile)}
                        fontSize={nodePlan.fontSize}
                        fontWeight="700"
                        fill={node.reached ? colors.text : colors.muted}
                      >
                        {nodePlan.lines.map((ln, idx) => (
                          <tspan key={idx} x={nodeX} y={startY + idx * step}>
                            {ln}
                          </tspan>
                        ))}
                      </text>
                    );
                  })()}
                </g>
              ))}
              <circle
                cx={arc.cursorX}
                cy={arc.cursorY}
                r={22}
                fill={accentColor}
                stroke={pal.ink}
                strokeWidth="4"
              />
            </svg>
          </div>
        </div>
      );
    }

    if (scene.primitive === "split_overlay") {
      const cardKicker = String(
        params.kicker ?? params.card_title ?? params.label ?? "Highlight",
      );
      const cardHero = String(
        params.hero ?? params.card_metric ?? params.end_value ?? "",
      );
      return (
        <div
          className={styles.splitCardOverSpeaker}
          style={{
            background: colors.bg,
            borderColor: colors.accent,
            color: colors.text,
          }}
        >
          <span className={styles.splitCardTitle} style={{ color: colors.accent }}>
            {cardKicker}
          </span>
          {cardHero ? (
            <span className={styles.splitCardMetric} style={{ color: colors.text }}>
              {cardHero}
            </span>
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
    const captionOpacity = activeIsSpeaker
      ? transitionState.kind === "crossfade" && !outgoingIsSpeaker
        ? transitionState.incomingOpacity
        : 1
      : transitionState.kind === "crossfade" && outgoingIsSpeaker
        ? 1 - transitionState.incomingOpacity
        : 0;
    if (captionOpacity <= 0.001) return null;
    if (layout?.hide_captions || speakerScene?.params?.hide_captions) return null;
    const captionBeat = captions.findLast(
      (c) => speakerTime >= c.start && speakerTime < c.end,
    );
    const lead = captionBeat?.lead?.trim() ?? "";
    const hero = captionBeat?.hero?.trim() ?? "";
    const fallbackText =
      !lead && !hero && activeIsSpeaker ? activeScene.caption_text?.trim() ?? "" : "";
    if (!lead && !hero && !fallbackText) return null;

    const pair = swatches.find(([key]) => key === speakerScene?.params?.caption_swatch);
    const band = pair ? { color: pair[1], background: pair[2], textShadow: "none",
      boxShadow: `0 0 0 .9cqw ${pair[2]}, 1.1cqw 0 0 .9cqw ${pair[2]}, -1.1cqw 0 0 .9cqw ${pair[2]}` } : {};
    const anchor = Number(layout?.caption_y_norm ?? speakerParams.caption_y ?? 0.695);
    const entry = captionBeat ? easeOutCubic((speakerTime - captionBeat.start) * 6.5) : 1;
    const top = anchor + (24 * (1 - entry)) / frameHeight;
    const capScale = typography?.caption_scale ?? 1;
    const heroScale = typography?.hero_scale ?? 1;
    const capMaxWidth = frameWidth * 0.72;
    const leadPlan = lead
      ? fitTextBlock({
          text: lead,
          baseSize: 56 * capScale,
          maxWidth: capMaxWidth,
          role: "sans",
          maxLines: 2,
        })
      : null;
    const heroPlan = hero
      ? fitTextBlock({
          text: hero,
          baseSize: (captionBeat?.hero_size ?? 108) * heroScale,
          maxWidth: capMaxWidth,
          role: "serif_italic",
          maxLines: 2,
        })
      : null;
    const offsets = computeCaptionVerticalOffsets({
      anchorY: anchor * frameHeight,
      captionScale: capScale,
      leadHeightPx: leadPlan?.totalHeight ?? 0,
      heroHeightPx: heroPlan?.totalHeight ?? 0,
      leadLines: leadPlan?.lines.length ?? 0,
      heroLines: heroPlan?.lines.length ?? 0,
      hasDevanagariScript: hasDevanagari(lead) || hasDevanagari(hero),
    });
    const leadOffsetCqw = `${(100 * (offsets.leadY - anchor * frameHeight)) / frameWidth}cqw`;
    return (
      <div
        className={styles.previewEditorialCaption}
        style={{ top: `${top * 100}%`, opacity: captionOpacity }}
        data-testid="active-caption"
      >
        {lead ? <span className={styles.previewCaptionLead} style={{
          ...band,
          fontSize: fontSize(56, false),
          lineHeight: getLineHeightForText(lead, "sans"),
          top: hero ? leadOffsetCqw : 0,
        }}><FittedLine text={lead} role="sans" baseSizePx={56 * capScale} maxWidthPx={capMaxWidth} maxLines={2} frameWidth={frameWidth}>{lead}</FittedLine></span> : null}
        {hero ? <span className={styles.previewCaptionHero} style={{
          ...band,
          fontSize: fontSize(captionBeat?.hero_size ?? 108),
          lineHeight: getLineHeightForText(hero, "serif_italic"),
          fontStyle: hasDevanagari(hero) ? "normal" : "italic",
        }}><FittedLine text={hero} role="serif_italic" baseSizePx={(captionBeat?.hero_size ?? 108) * heroScale} maxWidthPx={capMaxWidth} maxLines={2} frameWidth={frameWidth}>{hero}</FittedLine></span> : null}
        {fallbackText ? (
          <span className={styles.previewCaptionLead} style={{ lineHeight: getLineHeightForText(fallbackText, "sans") }}>{fallbackText}</span>
        ) : null}
      </div>
    );
  }

  function renderTransitionDipOverlay() {
    if (!transitionState.dipColor || transitionState.dipOpacity <= 0.001) {
      return null;
    }
    return (
      <div
        className={styles.previewTransitionWash}
        data-testid="preview-dip-wash"
        style={{
          background: transitionState.dipColor,
          opacity: transitionState.dipOpacity,
        }}
      />
    );
  }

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
                session.semantic_vision.available && !session.semantic_vision.partial
                  ? styles.statusPillOk
                  : styles.statusPillWarn
              }
              data-testid="vlm-status-pill"
            >
              {session.semantic_vision.available
                ? `VLM · ${session.semantic_vision.status}${session.semantic_vision.partial ? " · partial analysis" : ""}`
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
                disabled={busyAction !== null}
                onClick={onNewEdit}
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

          {activeJob && activeJob.stages?.length ? (
            <div className={styles.bannerInfo} role="status" data-testid="job-progress-checklist">
              <Sparkles size={16} aria-hidden="true" />
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <strong>
                  {activeJob.kind === "export_session"
                    ? "Exporting approved video"
                    : "Preparing talking-head edit"}{" "}
                  ({activeJob.progress_pct}%)
                </strong>
                {activeJob.stages.map((st) => (
                  <span key={st.key} className={styles.hint}>
                    {st.status === "done"
                      ? "✓"
                      : st.status === "active"
                        ? "●"
                        : st.status === "failed"
                          ? "✕"
                          : "○"}{" "}
                    {st.label}
                  </span>
                ))}
              </div>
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
                  <label className={styles.label} htmlFor="th-reference-files">
                    Optional reference pair · excluded from the edit
                  </label>
                  <input
                    id="th-reference-files" type="file" accept="video/*" multiple
                    disabled={busyAction !== null || uploadingMedia}
                    onChange={(event) => {
                      if (event.target.files) void handleUploadRecordings(event.target.files, true);
                      event.target.value = "";
                    }}
                  />
                </div>

                <ReferenceReview
                  uploadedMedia={referenceMedia}
                  contentType={contentType}
                  selectedReferenceId={selectedReferenceId}
                  onSelectReference={(id) => setSelectedReferenceId(id)}
                  disabled={busyAction !== null || uploadingMedia}
                />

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

            {activeJob && activeJob.stages?.length ? (
            <div className={styles.bannerInfo} role="status" data-testid="job-progress-checklist">
              <Sparkles size={16} aria-hidden="true" />
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <strong>
                  {activeJob.kind === "export_session"
                    ? "Exporting approved video"
                    : "Preparing talking-head edit"}{" "}
                  ({activeJob.progress_pct}%)
                </strong>
                {activeJob.stages.map((st) => (
                  <span key={st.key} className={styles.hint}>
                    {st.status === "done"
                      ? "✓"
                      : st.status === "active"
                        ? "●"
                        : st.status === "failed"
                          ? "✕"
                          : "○"}{" "}
                    {st.label}
                  </span>
                ))}
              </div>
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
              data-view={original ? "original" : "edit"}
              data-active-scene={activeScene?.id ?? ""}
              data-active-primitive={activeScene?.primitive ?? ""}
              data-active-source-id={activeSourceId}
              data-active-span-id={activeSpan?.span_id ?? ""}
              data-source-time={activeSourceTime.toFixed(3)}
              data-cut-time={currentTime.toFixed(3)}
              data-audio-continuous={mediaEntries.length > 0 ? "true" : "false"}
              data-transition-kind={transitionState.kind}
              data-transition-incoming-opacity={transitionState.incomingOpacity.toFixed(3)}
              data-transition-dip-opacity={transitionState.dipOpacity.toFixed(3)}
            >
              {!original && activeScene ? (
                <span className={styles.sceneCornerBadge}>
                  {session.locked_scene_ids.includes(activeScene.id) ? (
                    <Lock size={11} aria-hidden="true" />
                  ) : null}
                  <span>{activeScene.id}</span>
                </span>
              ) : null}

              {/* ALWAYS keep per-source <video> elements mounted so narration audio
                  NEVER drops out during kinetic_typo / concept_diagram / B-roll cards! */}
              {!original && layout && <SpeakerOverlay state={layout} timeline={session.timeline} />}
              {!original && !layout && showBackdrop ? (
                <canvas ref={backdrop} width={120} height={Math.max(1, Math.round(120 / (aspects[activeSourceId] || 1)))}
                  className={styles.previewBackdrop} aria-hidden="true"
                  style={{ transform: frame.flip ? "scaleX(-1)" : undefined }} />
              ) : null}
              {mediaEntries.map(({ sourceId, url }) => {
                const isActiveTake = sourceId === activeSourceId;
                const hideVisual = !isActiveTake || (!original && !showSpeakerVisual);
                return (
                  <div
                    key={`${session?.session_id}:${sourceId}`}
                    className={styles.videoCrop}
                    style={{
                      top: original ? 0 : `${frame.top * 100}%`,
                      height: original ? "100%" : `${frame.height * 100}%`,
                      opacity: hideVisual || (!original && layout && !layout.speaker_rect) ? 0 : 1,
                      ...(!original && layout?.speaker_rect ? {
                        ...rectToPercentStyle(layout.speaker_rect),
                        top: `${100*(layout.speaker_rect.y_norm+frame.top*layout.speaker_rect.h_norm)}%`,
                        height: `${100*layout.speaker_rect.h_norm*frame.height}%`,
                        ...(layout.render_mode === "presenter_inset" && !hideVisual ? {
                          opacity: layout.entry_opacity,
                          translate: `0 ${layout.entry_slide_px*100/frameWidth}cqw`,
                        } : {}),
                      } : {}),
                    }}
                  >
                    <video
                      ref={(el) => { videoRefs.current[sourceId] = el; }}
                      src={url}
                      preload="auto"
                      playsInline
                      muted={!isActiveTake || isMuted}
                      data-source-id={sourceId}
                      onLoadedMetadata={({ currentTarget: video }) => {
                        if (video.videoHeight) {
                          const aspect = video.videoWidth / video.videoHeight;
                          setAspects((prev) => ({ ...prev, [sourceId]: aspect }));
                        }
                        if (isActiveTake) seekVideoElement(video, activeSourceTime);
                      }}
                      className={styles.previewVideo}
                      style={original ? {
                        inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#141519",
                      } : {
                        width: `${100 / frame.w}%`, height: `${100 / frame.h}%`,
                        left: `${-100 * frame.x / frame.w}%`, top: `${-100 * frame.y / frame.h}%`,
                        transform: frame.flip ? "scaleX(-1)" : undefined,
                      }}
                    />
                  </div>
                );
              })}

              {!original && <>
              {!mediaEntries.length && showSpeakerVisual ? (
                <div className={styles.previewFallbackStage}>
                  <strong>Speaker frame</strong>
                  <span className={styles.hint}>
                    {humanizePrimitive(activeScene?.primitive ?? "")}
                  </span>
                </div>
              ) : null}

              {showSpeakerVisual && !layout ? (
                <div className={styles.previewSpeakerScrim} aria-hidden="true"
                  style={{ background: shade === "none" ? "transparent" : session.timeline.art_direction?.palette.dark ?? DEFAULT_UNIFIED_PALETTE.dark, maskImage: shade }} />
              ) : null}
              {transitionState.showOutgoing && prevScene ? (
                <div
                  className={styles.previewTransitionLayer}
                  style={{
                    zIndex: 3,
                    opacity:
                      transitionState.kind === "crossfade" &&
                      activeIsSpeaker &&
                      !outgoingIsSpeaker
                        ? 1 - transitionState.incomingOpacity
                        : 1,
                  }}
                  data-testid="preview-outgoing-layer"
                >
                  {renderPreviewOverlay(
                    prevScene,
                    Math.max(prevScene.start, prevScene.end - 1 / 30),
                  )}
                </div>
              ) : null}
              {activeScene && transitionState.incomingOpacity > 0.001 ? (
                <div
                  className={styles.previewTransitionLayer}
                  style={{
                    zIndex: 4,
                    opacity: transitionState.incomingOpacity,
                  }}
                  data-testid="preview-incoming-layer"
                >
                  {renderPreviewOverlay(activeScene, currentTime)}
                </div>
              ) : null}
              {renderEditorialCaption()}
              {renderTransitionDipOverlay()}
              </>}
            </div>

            <div className={styles.transportBar}>
              <div className={styles.transportRow}>
                <div className={styles.topLeft}>
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => {
                      if (!isPlaying) {
                        const ids = new Set(spans.map(span => span.source_id));
                        const videos = Array.from(ids, id => videoRefs.current[id])
                          .filter((v): v is HTMLVideoElement => !!v);
                        previewAudio.current ??= new PreviewAudio();
                        previewAudio.current.play(videos);
                      }
                      setIsPlaying((p) => !p);
                    }}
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
                  {mediaEntries.length > 0 && (
                    <button type="button" className={styles.ghostBtn}
                      aria-pressed={original} aria-label="Show original footage"
                      title="Compare the same moment before cropping and graphics"
                      onClick={() => setOriginalSession(original ? null : session.session_id)}>
                      {original ? "Show edit" : "Original"}
                    </button>
                  )}
                </div>
                <span className={styles.mono} data-testid="playhead-readout">
                  {formatTime(currentTime)} / {formatTime(totalDuration)}
                </span>
              </div>

              <input
                type="range"
                min={0}
                max={Math.max(0.1, totalDuration)}
                step={0.01}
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
                    {selectedScene.primitive === "speaker_camera" && (
                      <div className={styles.transportRow} role="group" aria-label="Caption colors">
                        {swatches.map(([key, color, background]) => (
                          <button type="button" key={key} className={styles.secondaryBtn}
                            aria-label={`Caption colors: ${key}`}
                            aria-pressed={selectedScene.params?.caption_swatch === key}
                            style={{ color, background, textTransform: "capitalize" }}
                            disabled={selectedSceneLocked || busyAction !== null}
                            onClick={() => void handleQuickScenePatch(
                              { caption_swatch: selectedScene.params?.caption_swatch === key ? "" : key },
                              "Change caption colors")}>{key}</button>
                        ))}
                      </div>
                    )}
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

                  <div className={styles.transportRow}>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      disabled={busyAction !== null}
                      onClick={() => void handleRenderDraft()}
                    >
                      <span>Render 480p draft</span>
                    </button>
                    {draftResult && draftResult.version_id !== session.version_id ? (
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        disabled={busyAction !== null}
                        onClick={() => void handlePickupDraft()}
                      >
                        <span>Update draft (reuse segments)</span>
                      </button>
                    ) : null}
                    {draftResult ? (
                      <a
                        href={unifiedMediaUrl(draftResult.download_url) ?? "#"}
                        download={`${draftResult.draft_id}.mp4`}
                        className={styles.secondaryBtn}
                      >
                        <Download size={14} aria-hidden="true" />
                        <span>
                          Draft {draftResult.version_id} ({draftResult.width}x
                          {draftResult.height})
                        </span>
                      </a>
                    ) : null}
                  </div>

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

                {session.approved_version_id === session.version_id && mediaEntries.length > 1 && (
                  <HookTrialsPanel
                    key={session.session_id + session.timeline_hash}
                    sessionId={session.session_id}
                    versionId={session.version_id}
                    timelineHash={session.timeline_hash}
                    approvedVersionId={session.approved_version_id}
                    disabled={busyAction !== null}
                  />
                )}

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
                    placeholder="caption_y"
                  />
                  <input
                    className={styles.input}
                    aria-label="Preference value"
                    value={prefValue}
                    onChange={(e) => setPrefValue(e.target.value)}
                    placeholder="0.76"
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
