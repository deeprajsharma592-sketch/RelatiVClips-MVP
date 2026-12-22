"use client";

/**
 * /process — Handles URL submission from anywhere on the site.
 *
 * NEW 2026-06-16: Rich, on-brand process visualization.
 *   - 6-step horizontal pipeline with per-stage animations
 *   - Live activity feed (scrolling list of recent events)
 *   - Real-time cost counter + cache hit badge
 *   - Per-stage timing breakdown (so users see "Step 4 took 12s")
 *   - Result page with video preview, download, share, cost stats
 *
 * This is the "real workspace" page — the landing page just hands
 * off here once a user pastes a URL.
 */

import { Suspense, useState, useEffect, useCallback, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  Loader2,
  AlertCircle,
  ArrowRight,
  Video,
  Download,
  Clock,
  Zap,
  Coins,
  Copy,
  CheckCircle2,
  Calendar,
  Play,
  Sparkles,
} from "lucide-react";
import Header from "@/components/Header";
import ClipInspectorModal from "@/components/ClipInspectorModal";
import CopyFormatModal from "@/components/CopyFormatModal";
import { getDirectMediaUrl, useDirectMediaUrl } from "@/lib/directMedia";
import { getStoredProjects, saveProject } from "@/lib/projectStorage";
import VideoProcessingView from "@/components/VideoProcessingView";
import ClipPlaceholder from "@/components/ClipPlaceholder";
import { StageAnimation } from "@/components/StageAnimation";
import { ActivityFeed, type FeedEvent } from "@/components/ActivityFeed";
import VideoIntake from "@/components/VideoIntake";
import { useAuth } from "@/lib/AuthContext";
import { signInWithGoogle } from "@/lib/auth";
import { createJobDeadline, estimateInitialGenerationSeconds, jobStartMillis } from "@/lib/timeEstimate";
import { submitYouTubeUrl, checkProcessingStatus } from "@/lib/api";
import {
  JOB_RECONNECTING_STEP,
  UNAUTHORIZED_JOB_MESSAGE,
  classifyJobStatusFailure,
  elapsedSecondsFromStatus,
  freshJobView,
  isCheckingJob,
  progressFromStatus,
  reopenedJobView,
  resumedJobView,
  type JobPhase,
  type JobStartView,
} from "@/lib/jobRestore";
import { isPageHidden, waitForNextPoll } from "@/lib/pollLifecycle";
import type { ProcessState, Clip, PipelineStep, StatusResponse } from "@/types";

const POLL_INTERVAL_MS = 2000;

/**
 * Where a polled job came from:
 *   reopened — a `?taskId=` link (a reload, a vault link): nothing is known yet.
 *   fresh    — a job this page just submitted: it owns its clock from zero.
 *   resumed  — a task this page already polls (the intake effect re-ran).
 */
type JobOrigin = "reopened" | "fresh" | "resumed";

/**
 * The API could not find this job for the signed-in account: 404 on
 * `/status/<id>` (or a 401/403 session answer). Say which account is signed in
 * and stop — never dress it up as an expiry or a failed render.
 */
function jobUnavailableNotice(email?: string | null): string {
  const account = email?.trim();
  return account
    ? `This job isn’t available in the account you’re signed in with (${account}). Sign in with the account that started it, then reopen this link.`
    : "This job isn’t available in the account you’re signed in with. Sign in with the account that started it, then reopen this link.";
}

// Mirrors backend PIPELINE_STEPS so the UI shows the same step names the
// orchestrator reports. step_number is 1-indexed. The `vibe` field
// drives per-stage animations in StageAnimation.tsx.
const STEPS: PipelineStep[] = [
  { number: 1, label: "Fetching source",       sub: "YouTube · captions · audio",  icon: "📥", vibe: "fetch" },
  { number: 2, label: "Analyzing",             sub: "librosa · energy peaks",      icon: "🎵", vibe: "audio" },
  { number: 3, label: "Transcribing",          sub: "Captions · Whisper fallback", icon: "💬", vibe: "transcribe" },
  { number: 4, label: "Selecting clips",       sub: "RelatiV AI · hook scoring",       icon: "🧠", vibe: "llm" },
  { number: 5, label: "Detecting faces",       sub: "Center-crop · OpenCV",        icon: "👤", vibe: "face" },
  { number: 6, label: "Rendering",             sub: "FFmpeg · 9:16 export",        icon: "🎬", vibe: "render" },
];

function formatTime(secs: number): string {
  if (secs <= 0) return "0s";
  if (secs < 60) return `${Math.round(secs)}s`;
  const m = Math.floor(secs / 60);
  const s = Math.round(secs % 60);
  return `${m}m ${s}s`;
}

export default function ProcessPage() {
  return (
    <Suspense fallback={<ProcessFallback />}>
      <ProcessInner />
    </Suspense>
  );
}

function ProcessFallback() {
  return (
    <>
      <Header />
      <main className="relative min-h-[calc(100vh-68px)] flex items-center justify-center">
        <Loader2
          className="h-6 w-6 animate-spin"
          style={{ color: "var(--color-text-muted)" }}
        />
      </main>
    </>
  );
}

function getYouTubeThumbnail(url: string): string | null {
  if (!url) return null;
  const match = url.match(/(?:youtu\.be\/|youtube\.com\/(?:embed\/|v\/|watch\?v=|watch\?.+&v=))([\w-]{11})/);
  return match ? `https://img.youtube.com/vi/${match[1]}/maxresdefault.jpg` : null;
}

function ProcessInner() {
  const router = useRouter();
  const params = useSearchParams();
  const { user } = useAuth();

  const initialUrl = params.get("url") || "";
  const initialTaskId = params.get("taskId") || params.get("task_id") || "";
  const [thumbnailUrl, setThumbnailUrl] = useState<string | null>(() => getYouTubeThumbnail(initialUrl));
  const [estimatedTotalSec, setEstimatedTotalSec] = useState<number | null>(null);

  const [state, setState] = useState<ProcessState>(initialUrl || initialTaskId ? "processing" : "idle");
  const [clips, setClips] = useState<Clip[]>([]);
  // Total clips this batch will produce (from the backend's progressive status),
  // so the UI can say "2 of 3 ready" while the rest still render.
  const [completionMessage, setCompletionMessage] = useState<string | null>(null);
  const [clipsTotal, setClipsTotal] = useState<number | null>(null);
  const [inspectedClip, setInspectedClip] = useState<{ clip: Clip; index: number } | null>(null);
  const [copyFormatClip, setCopyFormatClip] = useState<Clip | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Backend-driven progress fields (replaces the old 1.4s rotation timer)
  const [progress, setProgress] = useState(0);
  const [stepNumber, setStepNumber] = useState(0);
  const [currentStepMsg, setCurrentStepMsg] = useState("Starting…");
  const [elapsedSec, setElapsedSec] = useState(0);
  // Rich status fields
  const [costUsd, setCostUsd] = useState<number | null>(null);
  const [costPerClip, setCostPerClip] = useState<number | null>(null);
  const [llmProvider, setLlmProvider] = useState<string | null>(null);
  const [cacheHit, setCacheHit] = useState(false);
  const [cacheSavings, setCacheSavings] = useState<number | null>(null);
  const [cacheAgeH, setCacheAgeH] = useState<number | null>(null);
  const [stepTimes, setStepTimes] = useState<StatusResponse["step_times"]>([]);
  // Activity feed: keyed by event id, rendered in arrival order
  const [feed, setFeed] = useState<FeedEvent[]>([]);
  const lastStepMsgRef = useRef<string | null>(null);
  const eventCounterRef = useRef(0);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(initialTaskId || null);
  // checking: a linked job the API has not confirmed yet. Only a confirmed job
  // may publish progress, an elapsed time, an ETA or clips.
  const [jobPhase, setJobPhase] = useState<JobPhase>(initialTaskId ? "checking" : "idle");
  const startedAtRef = useRef<number>(0);
  const pollingGeneration = useRef(0);
  const pollAbortRef = useRef<AbortController | null>(null);
  const trackedTaskIdsRef = useRef<Set<string>>(new Set());
  // The outage copy names the signed-in account without re-creating the poller.
  const userEmailRef = useRef<string | null>(user?.email ?? null);
  useEffect(() => {
    userEmailRef.current = user?.email ?? null;
  }, [user?.email]);
  useEffect(() => () => {
    pollingGeneration.current++;
    pollAbortRef.current?.abort();
  }, []);

  const pushEvent = useCallback((msg: string, step?: number, kind: FeedEvent["kind"] = "sub") => {
    if (msg === lastStepMsgRef.current) return; // dedupe rapid dupes
    lastStepMsgRef.current = msg;
    const id = ++eventCounterRef.current;
    setFeed((prev) => [...prev, { id, ts: performance.now(), message: msg, step, kind }]);
  }, []);

  const startPollingTask = useCallback(
    async (taskId: string, origin: JobOrigin = "fresh") => {
      const generation = ++pollingGeneration.current;
      pollAbortRef.current?.abort();
      const abort = new AbortController();
      pollAbortRef.current = abort;
      trackedTaskIdsRef.current.add(taskId);

      const rawCount = Number(params.get("clipCount"));
      const requestedCount = rawCount >= 1 && rawCount <= 4 ? rawCount : 2;
      // A reopened link is only a claim until the API answers, so it starts with
      // no progress, clock or ETA. A job submitted here owns its clock from 0.
      const startView: JobStartView =
        origin === "reopened"
          ? reopenedJobView()
          : origin === "resumed"
          ? resumedJobView()
          : freshJobView(estimateInitialGenerationSeconds(requestedCount));

      setError(null);
      setState("processing");
      setJobPhase(startView.phase);
      setClips([]);
      if (origin !== "resumed") setClipsTotal(origin === "fresh" ? requestedCount : null);
      setCompletionMessage(null);
      setStepNumber(0);
      setCurrentStepMsg(startView.stepName ?? "Starting…");
      setCostUsd(null);
      setCacheHit(false);
      setCacheSavings(null);
      setCacheAgeH(null);
      setStepTimes([]);
      setFeed([]);
      lastStepMsgRef.current = null;
      eventCounterRef.current = 0;
      if (startView.resetNumbers) {
        setProgress(startView.progress ?? 0);
        setElapsedSec(startView.elapsedSeconds ?? 0);
        setEstimatedTotalSec(startView.estimatedTotalSeconds);
        startedAtRef.current =
          startView.elapsedSeconds == null ? 0 : Date.now() - startView.elapsedSeconds * 1000;
      }
      setActiveTaskId(taskId);
      if (new URLSearchParams(window.location.search).get("taskId") !== taskId) {
        window.history.replaceState(null, "", `/process?${new URLSearchParams({ taskId })}`);
      }
      pushEvent(
        origin === "reopened"
          ? `Reopening task ${taskId.slice(0, 8)}…`
          : `Connected to pipeline · task ${taskId.slice(0, 8)}`,
        undefined,
        "info",
      );

      const deadlineFor = createJobDeadline();
      let confirmed = origin !== "reopened";
      let firstPoll = true;
      let missingChecks = 0;

      try {
        while (generation === pollingGeneration.current) {
          if (!firstPoll) {
            await waitForNextPoll(POLL_INTERVAL_MS, abort.signal);
            if (generation !== pollingGeneration.current) return;
            if (isPageHidden()) continue;
          }
          firstPoll = false;
          let status: StatusResponse;
          try {
            status = await checkProcessingStatus(taskId);
          } catch (err) {
            if (generation !== pollingGeneration.current) return;
            const outcome = classifyJobStatusFailure(err);
            if (outcome.kind === "retry") {
              setCurrentStepMsg(`${JOB_RECONNECTING_STEP} Processing may still be running.`);
              continue;
            }
            if (outcome.kind === "missing" && origin !== "reopened" && missingChecks < 4) {
              // A job submitted seconds ago can be briefly invisible while its
              // row lands. Reconnect a few times before calling it gone.
              missingChecks += 1;
              setCurrentStepMsg(`${JOB_RECONNECTING_STEP} Processing may still be running.`);
              continue;
            }
            // 404 / 401 / 403 is the API's ownership answer for this account.
            // Stop honestly: name the signed-in account instead of blaming an
            // expiry or inventing a failed render.
            const notice =
              outcome.kind === "missing"
                ? jobUnavailableNotice(userEmailRef.current)
                : outcome.message ?? UNAUTHORIZED_JOB_MESSAGE;
            setJobPhase("missing");
            setState("error");
            setError(notice);
            setActiveTaskId(null);
            pushEvent(notice, undefined, "error");
            return;
          }
          if (generation !== pollingGeneration.current) return;

          if (!confirmed) {
            // The first real answer decides what this link actually is.
            confirmed = true;
            setJobPhase("live");
          }

          // Every number below comes from the server: no invented percentages.
          const serverProgress = progressFromStatus(status);
          if (serverProgress != null) setProgress((prev) => Math.max(prev, serverProgress));
          const serverElapsed = elapsedSecondsFromStatus(status, Date.now());
          if (serverElapsed != null) {
            startedAtRef.current = jobStartMillis(Date.now(), serverElapsed);
            setElapsedSec(serverElapsed);
          }
          if (typeof status.step_number === "number" && status.step_number > 0) {
            const newStep = status.step_number;
            setStepNumber((prev) => {
              if (newStep > prev) pushEvent(`Entered stage ${newStep}: ${STEPS[newStep - 1]?.label ?? ""}`, newStep, "step");
              return Math.max(prev, newStep);
            });
          }
          if (status.current_step) {
            setCurrentStepMsg(status.current_step);
            pushEvent(status.current_step, status.step_number ?? undefined, "sub");
          }
          if (typeof status.llm_cost_usd === "number" && status.llm_cost_usd > 0) {
            setCostUsd(status.llm_cost_usd);
          }
          if (typeof status.cost_per_clip_usd === "number") {
            setCostPerClip(status.cost_per_clip_usd);
          }
          if (status.llm_provider) setLlmProvider(status.llm_provider);
          if (status.cache_hit) {
            setCacheHit(true);
            if (typeof status.cache_savings_usd === "number") setCacheSavings(status.cache_savings_usd);
            if (typeof status.cache_age_hours === "number") setCacheAgeH(status.cache_age_hours);
          }
          if (status.step_times) setStepTimes(status.step_times);

          // Progressive delivery: show each clip the moment the backend has it.
          // The batch keeps rendering in parallel; merging is keyed by clip_id
          // so a repeated status poll can never duplicate a card.
          if (status.source_thumbnail_url) setThumbnailUrl(status.source_thumbnail_url);
          const deadline = deadlineFor(status);
          if (deadline != null) setEstimatedTotalSec(deadline);
          if (typeof status.clips_total === "number") setClipsTotal(status.clips_total);
          if (typeof status.clips_requested === "number") setClipsTotal(status.clips_requested);
          if (status.clips?.length) {
            const incoming = status.clips;
            setClips((prev) => {
              const seen = new Set(prev.map((c) => c.clip_id || c.file_path));
              const fresh = incoming.filter((c) => !seen.has(c.clip_id || c.file_path));
              return fresh.length ? [...prev, ...fresh] : prev;
            });
            const ready = status.clips_ready ?? incoming.length;
            if (status.status !== "complete") {
              pushEvent(
                `Clip ${ready}${status.clips_total ? ` of ${status.clips_total}` : ""} ready — preview available`,
                status.step_number ?? undefined,
                "step"
              );
            }
          }

          if (status.status === "complete") {
            if (!status.clips?.length) {
              const message = "No clips were produced. Please retry or try a different video.";
              setError(message);
              setState("error");
              pushEvent(message, undefined, "error");
              return;
            }
            setProgress(100);
            setStepNumber(STEPS.length);
            setClips(status.clips ?? []);
            setClipsTotal(status.clips_requested ?? status.clips_total ?? (status.clips ?? []).length);
            setCompletionMessage(status.honest_message ?? null);
            setState("completed");
            pushEvent(`Done · ${(status.clips ?? []).length} clips ready`, undefined, "step");
            return;
          }
          if (status.status === "failed") {
            setError(status.error || "Processing failed. Try a different video.");
            setState("error");
            pushEvent(status.error || "Processing failed", undefined, "error");
            return;
          }
        }
      } catch (err) {
        if (generation !== pollingGeneration.current) return;
        setError(err instanceof Error ? err.message : "An unexpected error occurred");
        setState("error");
        pushEvent(err instanceof Error ? err.message : "Unexpected error", undefined, "error");
      }
    },
    [params, pushEvent]
  );

  const startProcessing = useCallback(
    async (targetUrl: string) => {
      try {
        pushEvent("Submitting URL to pipeline…", undefined, "info");
        const rawCount = Number(params.get("clipCount"));
        const clipCount = rawCount >= 1 && rawCount <= 4 ? rawCount : undefined;
        const init = await submitYouTubeUrl(targetUrl, clipCount ? { clipCount } : undefined);
        if (!init.taskId) throw new Error("The processing service did not return a clip job.");
        // This page submitted the job, so its clock genuinely starts at zero.
        await startPollingTask(init.taskId, "fresh");
      } catch (err) {
        setError(err instanceof Error ? err.message : "An unexpected error occurred");
        setState("error");
        pushEvent(err instanceof Error ? err.message : "Unexpected error", undefined, "error");
      }
    },
    [pushEvent, startPollingTask, params]
  );

  const initialized = useRef(false);

  // Defer starting the job until the page has mounted.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (initialized.current) return;
      initialized.current = true;
      if (initialTaskId) {
        // A link this page already polls keeps its numbers; anything else is an
        // unverified claim until the API confirms it.
        void startPollingTask(
          initialTaskId,
          trackedTaskIdsRef.current.has(initialTaskId) ? "resumed" : "reopened",
        );
      } else if (initialUrl) void startProcessing(initialUrl);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [initialTaskId, initialUrl, startPollingTask, startProcessing]);

  // Elapsed timer (independent of progress — always ticks)
  useEffect(() => {
    if (state !== "processing") return;
    const t = setInterval(() => {
      if (startedAtRef.current > 0) {
        setElapsedSec(Math.floor((Date.now() - startedAtRef.current) / 1000));
      }
    }, 500);
    return () => clearInterval(t);
  }, [state]);

  // While the batch is running, show one card per requested clip: finished
  // clips are playable immediately and the rest render as skeletons.
  const placeholderCount =
    state === "processing"
      ? Math.max(0, (clipsTotal ?? clips.length) - clips.length)
      : 0;
  const displayClipCount = clips.length + placeholderCount;

  return (
    <>
      <Header />

      <main className="relative min-h-[calc(100vh-68px)] pt-32 pb-24">
        <div className="relative max-w-5xl mx-auto px-6">
          {/* Hero header */}
          <div className="text-center mb-12">
            <div className="flex items-center justify-center gap-3 mb-5">
              <span
                className="text-[11px] font-mono"
                style={{ color: "var(--color-text-muted)" }}
              >
                01
              </span>
              <span
                className="h-px w-12"
                style={{ background: "var(--color-border-strong)" }}
              />
              <span
                className="text-[11px] font-mono uppercase tracking-wider"
                style={{ color: "var(--color-text-muted)" }}
              >
                Workspace
              </span>
            </div>
            <h1
              className="font-display font-semibold max-w-3xl mx-auto"
              style={{
                fontSize: "clamp(2.25rem, 5vw, 3.5rem)",
                lineHeight: 1.05,
                letterSpacing: "-0.04em",
                color: "var(--color-text-primary)",
              }}
            >
              {state === "completed" ? (
                <>
                  <span
                    className="font-fraunces-italic"
                    style={{ color: "var(--color-accent)", fontWeight: 400 }}
                  >
                    {clips.length}{clipsTotal && clipsTotal > clips.length ? ` of ${clipsTotal} requested` : ""} clips
                  </span>{" "}
                  ready{completionMessage && <span className="block text-base mt-3">{completionMessage}</span>}
                </>
              ) : state === "processing" && clips.length > 0 ? (
                <>
                  <span
                    className="font-fraunces-italic"
                    style={{ color: "var(--color-accent)", fontWeight: 400 }}
                  >
                    {clips.length}
                    {clipsTotal && clipsTotal > clips.length ? ` of ${clipsTotal}` : ""} clip
                    {clips.length === 1 ? "" : "s"}
                  </span>{" "}
                  {clipsTotal && clipsTotal > clips.length
                    ? "ready — the rest are still rendering"
                    : "ready"}
                </>
              ) : state === "error" && jobPhase === "missing" ? (
                <>
                  This job is{" "}
                  <span
                    className="font-fraunces-italic"
                    style={{ color: "var(--color-accent)", fontWeight: 400 }}
                  >
                    not in this account
                  </span>
                </>
              ) : state === "error" ? (
                <>
                  <span style={{ color: "var(--color-accent)" }}>Hmm,</span>{" "}
                  something broke
                </>
              ) : state === "processing" ? (
                <>
                  The engine is{" "}
                  <span
                    className="font-fraunces-italic"
                    style={{ color: "var(--color-accent)", fontWeight: 400 }}
                  >
                    working
                  </span>
                </>
              ) : (
                <>
                  Paste a URL.{" "}
                  <span
                    className="font-fraunces-italic"
                    style={{ color: "var(--color-accent)", fontWeight: 400 }}
                  >
                    Get ten clips.
                  </span>
                </>
              )}
            </h1>
          </div>

          {state === "error" && error && (
            <p role="alert" className="mb-5 flex items-center justify-center gap-2 text-sm text-rose-600 dark:text-rose-300">
              <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
              {error}
            </p>
          )}

          {/* Input (visible in idle/error states) */}
          {(state === "idle" || state === "error") && (
            <div className="mb-10">
              <VideoIntake
                onStartProcess={(tId) => {
                  // The intake submitted this job, so it owns its clock from zero.
                  startPollingTask(tId, "fresh");
                }}
              />
            </div>
          )}

          {/* A reopened job is a claim, not a status: stay neutral until the
              first real answer, then let the panel show server numbers. */}
          {state === "processing" && isCheckingJob(jobPhase) && (
            <div
              role="status"
              aria-live="polite"
              className="mx-auto mb-3 flex max-w-2xl items-center justify-center gap-3 rounded-xl border border-[#2546D8]/20 bg-white px-4 py-3 text-sm text-[#4B5260] shadow-[0_6px_20px_rgba(20,21,25,0.05)]"
            >
              <Loader2 className="size-4 shrink-0 animate-spin text-[#2546D8]" aria-hidden="true" />
              <span>Checking your job… Your clips stay saved while we reconnect.</span>
            </div>
          )}

          {/* Processing dashboard — Zero clutter text, Thinking AI Blob on left, Green-filling thumbnail on right */}
          <AnimatePresence>
            {state === "processing" && !isCheckingJob(jobPhase) && (
              <motion.div
                key="processing"
                initial={{ opacity: 0, scale: 0.98 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.98 }}
                transition={{ duration: 0.3 }}
                className="w-full flex items-center justify-center py-4"
              >
                <VideoProcessingView
                  thumbnailUrl={thumbnailUrl}
                  progress={progress}
                  estimatedRemainingSeconds={estimatedTotalSec == null ? null : Math.max(0, estimatedTotalSec - elapsedSec)}
                  estimatedTotalSeconds={estimatedTotalSec}
                  elapsedSeconds={elapsedSec}
                  clipsRequested={clipsTotal}
                  clipsReady={clips.length}
                  stepName={currentStepMsg}
                />
              </motion.div>
            )}
          </AnimatePresence>

          {/* Results — also shown during processing as each clip finishes */}
          <AnimatePresence>
            {(state === "completed" || (state === "processing" && clips.length > 0)) &&
              clips.length > 0 && (
              <motion.div
                key="completed"
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                className="max-w-5xl mx-auto"
              >
                {state === "processing" && (
                  <div className="mb-6 flex items-center justify-center gap-2 text-[13px] font-mono"
                       style={{ color: "var(--color-text-muted)" }}>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Rendering {clipsTotal && clipsTotal > clips.length
                      ? `${clipsTotal - clips.length} more clip${clipsTotal - clips.length === 1 ? "" : "s"}`
                      : "the remaining clips"} — finished clips are already playable below
                  </div>
                )}
                {/* Summary stats */}
                <div className="flex items-center justify-center gap-6 mb-8 text-[12px] font-mono flex-wrap">
                  {cacheHit && (
                    <span
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full"
                      style={{
                        background: "rgba(16, 185, 129, 0.12)",
                        color: "#047857",
                      }}
                    >
                      <Zap className="h-3.5 w-3.5" />
                      Cache hit · saved ${(cacheSavings ?? 0).toFixed(4)} · {(cacheAgeH ?? 0).toFixed(1)}h old
                    </span>
                  )}
                  {costUsd !== null && (costUsd as number) > 0 && (
                    <span
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full"
                      style={{
                        background: "rgba(245, 158, 11, 0.12)",
                        color: "#B45309",
                      }}
                    >
                      <Coins className="h-3.5 w-3.5" />
                      ${(costUsd as number).toFixed(4)} total · ${(costPerClip ?? 0).toFixed(4)}/clip
                    </span>
                  )}
                  <span
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full"
                    style={{
                      background: "var(--color-surface-2)",
                      color: "var(--color-text-muted)",
                    }}
                  >
                    <Clock className="h-3.5 w-3.5" />
                    {formatTime(elapsedSec)}
                  </span>
                </div>

                <div className="w-full px-2 sm:px-6 md:px-8 py-2 flex justify-center">
                  <div
                    className={`grid gap-6 sm:gap-7 transition-all duration-300 w-full ${
                      displayClipCount === 1
                        ? "max-w-sm"
                        : displayClipCount === 2
                        ? "grid-cols-1 sm:grid-cols-2 max-w-2xl"
                        : displayClipCount === 3
                        ? "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 max-w-4xl"
                        : displayClipCount === 4
                        ? "grid-cols-2 sm:grid-cols-2 md:grid-cols-4 max-w-5xl"
                        : "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-4 xl:grid-cols-5 max-w-7xl"
                    }`}
                  >
                    {clips.map((clip, i) => (
                      <div key={clip.clip_id || i} className="w-full max-w-[320px] mx-auto">
                        <ClipCard
                          clip={clip}
                          index={i}
                          taskId={activeTaskId}
                          onSelect={() => setInspectedClip({ clip, index: i })}
                          onCopyFormat={() => setCopyFormatClip(clip)}
                        />
                      </div>
                    ))}
                    {Array.from({ length: placeholderCount }).map((_, offset) => (
                      <ClipPlaceholder
                        key={`placeholder-${clips.length + offset}`}
                        index={clips.length + offset}
                        total={Math.max(clipsTotal ?? displayClipCount, displayClipCount)}
                        variant="process"
                      />
                    ))}
                  </div>
                </div>
                <div className="mt-8 text-center">
                  <button
                    onClick={() => {
                      window.history.replaceState(null, "", "/process");
                      pollingGeneration.current++;
                      pollAbortRef.current?.abort();
                      setState("idle");
                      setJobPhase("idle");
                      setClips([]);
                      setClipsTotal(null);
                      setCompletionMessage(null);
                      setProgress(0);
                      setElapsedSec(0);
                      setEstimatedTotalSec(null);
                      setError(null);
                      startedAtRef.current = 0;
                    }}
                    className="inline-flex items-center gap-2 rounded-full px-6 py-2.5 text-[13px] font-semibold transition-all"
                    style={{
                      background: "var(--glass-light-strong)",
                      border: "1px solid var(--color-border)",
                      color: "var(--color-text-primary)",
                    }}
                  >
                    Process another video
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </main>

      <ClipInspectorModal
        clip={inspectedClip?.clip || null}
        index={inspectedClip?.index || 0}
        isOpen={!!inspectedClip}
        onClose={() => setInspectedClip(null)}
        onRequestDownload={(c) => {
          const clipId = c.clip_id || c.download_url?.split(/[/\\]/).pop();
          if (!clipId) return;
          void getDirectMediaUrl(clipId, true)
            .then((url) => { window.location.assign(url); })
            .catch(() => {
              // Fallback to the proxied path so the download never dead-ends.
              window.location.assign(`/api/proxy/download/${encodeURIComponent(clipId)}?download=1`);
            });
        }}
      />

      <CopyFormatModal
        isOpen={!!copyFormatClip}
        onClose={() => setCopyFormatClip(null)}
        clip={copyFormatClip}
        runId={copyFormatClip?.task_id || activeTaskId || copyFormatClip?.clip_id}
        onOpenStudio={(targetClip) => {
          const existing = getStoredProjects(user?.id).some((project) =>
            (project.clips || []).some((item) => item.clip_id === targetClip.clip_id),
          );
          if (!existing) {
            const now = Date.now();
            saveProject({
              id: `proj-${activeTaskId || targetClip.clip_id}`,
              title: targetClip.viral_title || "Processed Clips",
              createdAt: now,
              expiresAt: now + 7 * 24 * 60 * 60 * 1000,
              status: "ready",
              progress: 100,
              taskId: activeTaskId || targetClip.task_id,
              clips: clips.length > 0 ? clips : [targetClip],
            }, user?.id);
          }
          router.push(`/editor/${encodeURIComponent(targetClip.clip_id)}`);
        }}
      />

    </>
  );
}

/**
 * ClipCard — Vertical 9:16 Short-Form Clip Preview with Viral Score & 1-Click Export
 */
function ClipCard({
  clip,
  index,
  taskId,
  onSelect,
  onCopyFormat,
}: {
  clip: Clip;
  index: number;
  taskId: string | null;
  onSelect?: () => void;
  onCopyFormat?: () => void;
}) {
  const { user, loading } = useAuth();
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const [copied, setCopied] = useState(false);
  const [videoError, setVideoError] = useState(false);
  const clipId = clip.clip_id ||
    clip.download_url?.split(/[/\\]/).pop() ||
    clip.file_path?.split(/[/\\]/).pop()?.replace(/\.mp4$/i, "");
  // Direct-from-origin streaming keeps MP4 bytes off the Vercel edge proxy.
  const directUrl = useDirectMediaUrl(clipId);
  const proxiedUrl = clipId ? `/api/proxy/download/${encodeURIComponent(clipId)}` : null;
  const videoUrl = directUrl ?? proxiedUrl;
  const posterUrl = clipId ? `/api/proxy/thumbnail/${encodeURIComponent(clipId)}` : null;

  useEffect(() => {
    if (window.location.hash === `#clip-${index + 1}`) {
      document.getElementById(`clip-${index + 1}`)?.scrollIntoView({ block: "center" });
    }
  }, [index]);

  const handleDownload = async () => {
    if (!clipId || !taskId || signingIn) return;
    setDownloadError(null);
    if (!user) {
      setSigningIn(true);
      try {
        await signInWithGoogle(`/process?${new URLSearchParams({ taskId })}#clip-${index + 1}`);
      } catch (cause) {
        setDownloadError(cause instanceof Error ? cause.message : "Could not start Google sign-in.");
        setSigningIn(false);
      }
      return;
    }
    try {
      // Signed ticket → the MP4 downloads straight from the backend server.
      const direct = await getDirectMediaUrl(clipId, true);
      window.location.assign(direct);
    } catch (cause) {
      setDownloadError(cause instanceof Error ? cause.message : "Could not start the download.");
    }
  };

  const handleCopyCaption = useCallback(() => {
    const text = `${clip.viral_title || ""}\n\n${clip.caption || ""}\n\n${clip.hashtags || ""}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }, [clip]);

  const hookScore = Math.round(
    typeof clip.story_score === "number"
      ? clip.story_score
      : typeof clip.hook_score === "number"
      ? clip.hook_score > 1
        ? clip.hook_score
        : clip.hook_score * 100
      : 92 - index * 3
  );

  return (
    <motion.div
      id={`clip-${index + 1}`}
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.08 }}
      className="rounded-3xl overflow-hidden group flex flex-col transition-all duration-300 hover:shadow-2xl"
      style={{
        background: "var(--glass-light-strong)",
        backdropFilter: "blur(24px) saturate(180%)",
        WebkitBackdropFilter: "blur(24px) saturate(180%)",
        border: "1px solid var(--color-border)",
        boxShadow: "0 10px 30px rgba(0, 0, 0, 0.06), inset 0 1px 0 rgba(255, 255, 255, 0.6)",
      }}
    >
      {/* 9:16 Vertical Video Frame */}
      <div className="relative aspect-[9/16] w-full bg-slate-950 flex items-center justify-center overflow-hidden">
        {videoUrl && !videoError ? (
          <video
            src={videoUrl}
            poster={posterUrl || undefined}
            className="w-full h-full object-cover"
            controls
            controlsList="nodownload"
            preload="metadata"
            playsInline
            onError={() => setVideoError(true)}
          />
        ) : (
          <div className="flex flex-col items-center gap-2 p-6 text-center text-slate-400">
            <Video className="h-10 w-10 text-slate-500 animate-pulse" />
            <span className="text-xs font-mono">9:16 Video Ready</span>
            <span className="text-[10px] text-slate-500">Tap download below to save MP4</span>
          </div>
        )}

        {/* Viral Hook Badge Overlay */}
        <div className="absolute top-3 left-3 z-10 pointer-events-none">
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-mono font-bold bg-amber-400/90 text-slate-950 shadow-md backdrop-blur-md">
            ⚡ {hookScore}/100 Hook
          </span>
        </div>

        {/* Duration Badge */}
        <div className="absolute bottom-3 right-3 z-10 pointer-events-none">
          <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono bg-black/60 text-white backdrop-blur-sm">
            {clip.duration_s ? `${clip.duration_s.toFixed(0)}s` : "9:16"}
          </span>
        </div>
      </div>

      {/* Card Content & Export Controls */}
      <div className="p-5 flex-1 flex flex-col justify-between space-y-3">
        <div>
          <div className="flex items-center justify-between gap-2 mb-1">
            <h3 className="text-sm font-bold text-slate-900 dark:text-white line-clamp-1">
              {clip.viral_title || `Viral Clip ${index + 1}`}
            </h3>
            <span className="text-[10px] font-mono text-emerald-600 dark:text-emerald-400 font-semibold uppercase tracking-wider shrink-0">
              HD 1080p
            </span>
          </div>

          <p className="text-xs text-slate-600 dark:text-slate-400 line-clamp-2 leading-relaxed">
            {clip.caption || "(No caption generated)"}
          </p>

          {clip.hashtags && (
            <p className="mt-1.5 text-[11px] font-mono text-blue-600 dark:text-blue-400 line-clamp-1 opacity-80">
              {clip.hashtags}
            </p>
          )}
        </div>

        {downloadError && <p role="alert" className="text-xs text-rose-500">{downloadError}</p>}

        {/* Export & Schedule Buttons */}
        <div className="pt-2 flex flex-wrap items-center gap-2">
          {onSelect && (
            <button
              onClick={onSelect}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl py-2.5 px-3 text-xs font-semibold text-emerald-800 bg-emerald-600/10 hover:bg-emerald-600/20 border border-emerald-700/25 transition-all cursor-pointer"
              title="Inspect & Schedule to YouTube Shorts"
            >
              <Calendar className="h-3.5 w-3.5" />
              <span>Schedule</span>
            </button>
          )}

          <button
            onClick={handleDownload}
            disabled={loading || signingIn || !videoUrl}
            className="min-w-[130px] flex-1 inline-flex items-center justify-center gap-2 rounded-xl py-2.5 px-4 text-xs font-semibold text-white bg-gradient-to-r from-blue-600 to-cyan-600 hover:opacity-95 shadow-md shadow-blue-500/20 active:scale-[0.98] transition-all"
          >
            <Download className="h-3.5 w-3.5" />
            <span>{signingIn ? "Opening Google…" : user ? "Download MP4" : "Sign in with Google to download"}</span>
          </button>

          <button
            onClick={handleCopyCaption}
            disabled={!user}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl py-2.5 px-3 text-xs font-medium text-slate-700 dark:text-slate-200 bg-slate-100 dark:bg-white/10 hover:bg-slate-200 dark:hover:bg-white/15 border border-slate-200/80 dark:border-white/10 transition-all"
            title="Copy viral title, caption and hashtags"
          >
            {copied ? (
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
            ) : (
              <Copy className="h-3.5 w-3.5" />
            )}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>

          {onCopyFormat && (
            <button
              type="button"
              onClick={onCopyFormat}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl py-2 px-3 text-xs font-semibold text-amber-900 bg-amber-500/12 hover:bg-amber-500/20 border border-amber-600/25 transition-all cursor-pointer"
              title="Next step: Copy video format from a reference clip"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Copy format</span>
              <span className="rounded bg-amber-600/15 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-amber-900">
                Next step
              </span>
            </button>
          )}
        </div>
      </div>
    </motion.div>
  );
}
