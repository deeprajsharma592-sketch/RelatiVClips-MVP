"use client";

/**
 * /dashboard — RelatiV Creative Studio Master Dashboard
 * Design standard: Film-Editing Bay / Nocturnal Creative Studio
 * (#0E0F12 canvas, #15171C deck, #1D2028 console, #F2EFE9 ink, #4D74FF cobalt).
 */

import React, { Suspense, useState, useEffect, useRef, Component, type ErrorInfo, type ReactNode } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import {
  Download,
  CheckCircle2,
  AlertCircle,
  Video,
  Play,
  Share2,
  Crown,
  Palette,
  RefreshCw,
  Calendar,
  Pencil,
  ArrowLeft,
  EllipsisVertical,
  X,
} from "lucide-react";
import StudioSidebar, { StudioTab } from "@/components/dashboard/StudioSidebar";
import DashboardLoading from "@/components/dashboard/DashboardLoading";
import StudioHeader from "@/components/dashboard/StudioHeader";
import StudioHero, { type StudioHeroHandle } from "@/components/dashboard/StudioHero";
import UpgradeModal from "@/components/dashboard/UpgradeModal";
import EditModeModal from "@/components/dashboard/EditModeModal";
import ClipInspectorModal from "@/components/ClipInspectorModal";
import VideoProcessingView from "@/components/VideoProcessingView";
import ClipPlaceholder from "@/components/ClipPlaceholder";
import AnalyseView from "@/components/dashboard/AnalyseView";
import SocialAccountsView from "@/components/dashboard/SocialAccountsView";
import ProjectsView from "@/components/dashboard/ProjectsView";
import AssetLibrary from "@/components/dashboard/AssetLibrary";
import { createCalendarCache } from "@/lib/calendarCache";
import CalendarView from "@/components/dashboard/CalendarView";
import ClipThumbnail from "@/components/dashboard/ClipThumbnail";
import AuthExportModal from "@/components/AuthExportModal";
import { useAuth } from "@/lib/AuthContext";
import { getPolarCheckoutUrl } from "@/lib/polar";
import { authPageHref } from "@/lib/auth-destination";
import { apiPath } from "@/lib/apiBase";
import { HOME_DURATION, latestHomeBatch, restoreHomeBatch, type HomeBatch } from "@/lib/homeClips";
import { parseClipRatio } from "@/lib/clipSize";
import {
  cancelGenerationTask,
  checkProcessingStatus,
  fetchCredits,
  getActiveProcessingTasks,
  submitYouTubeUrl,
  updateActiveTaskOptions,
  type UpdateActiveTaskOptionsPayload,
} from "@/lib/api";
import { isPageHidden, onPageResume } from "@/lib/pollLifecycle";
import {
  JOB_RECONNECTING_STEP,
  classifyJobStatusFailure,
  elapsedSecondsFromStatus,
  freshJobView,
  isActiveJobLimitError,
  isCheckingJob,
  isSettledCancelError,
  progressFromStatus,
  reopenedJobView,
  releaseInflight,
  resumedJobView,
  shareInflight,
  type JobPhase,
} from "@/lib/jobRestore";
import { cleanClipTitle, clipPostCopy } from "@/lib/clipPostCopy";
import { getDirectMediaUrl } from "@/lib/directMedia";
import { createJobDeadline, estimateInitialGenerationSeconds } from "@/lib/timeEstimate";
import {
  getStoredProjects,
  groupFolders,
  saveProject,
  createNewProject,
  createPendingProject,
  setActiveVaultOwner,
  updateProjectStatus,
  updateProjectTaskId,
  updateProjectSource,
  deleteProject,
  clearAllStoredProjects,
  formatProjectTitle,
  resolveYouTubeVideoTitles,
  syncVaultProjects,
  getClipCloudUrl,
  getClipCloudThumbnailUrl,
  type StoredProject,
} from "@/lib/projectStorage";
import VaultSourceLink from "@/components/dashboard/VaultSourceLink";
import { clipSourceLinks } from "@/lib/vaultSource";
import { extractYouTubeVideoId, getYouTubeThumbnail } from "@/lib/youtube";
import { activeJobStorageKey } from "@/lib/accountStorage";
import type { Clip, ProcessInitResponse } from "@/types";
import styles from "./dashboard.module.css";

const SAMPLE_VIDEOS = [
  { label: "Podcast", url: "https://youtu.be/NQ6gWHMvna8" },
  { label: "Gaming", url: "https://youtu.be/AhP7zqoNbe8" },
];

function DashboardContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, refresh: refreshUser } = useAuth();
  const [mounted, setMounted] = useState(false);
  const heroRef = useRef<StudioHeroHandle>(null);
  const appliedDraftUrlRef = useRef<string | null>(null);

  const taskIdParam = searchParams.get("taskId");
  const urlParam = searchParams.get("url");
  const draftUrlParam = searchParams.get("draftUrl");
  const captionStyleParam = searchParams.get("captionStyle");
  const tailBufferParam = searchParams.get("tailBuffer");
  const thumbnailOutroParam = searchParams.get("thumbnailOutro");
  const clipCountParam = searchParams.get("clipCount");
  const copyrightCheck = searchParams.get("copyrightCheck") === "1";
  const assetParam = searchParams.get("assets");
  const folderTaskId = searchParams.get("folder") || undefined;
  const percent = searchParams.get("rangeUnit") === "percent";
  const startParam = searchParams.get("startSec");
  const endParam = searchParams.get("endSec");
  const selectionKey = JSON.stringify([folderTaskId, startParam, endParam, percent, assetParam, ...(copyrightCheck ? ["copyright"] : [])]);
  const aspectRatio = parseClipRatio(searchParams.get("aspectRatio"));
  const enableEditingParam = searchParams.get("enableEditing");
  const paymentSucceeded = searchParams.get("payment") === "success";
  const tabParam = searchParams.get("tab") as StudioTab | "edit-studio" | null;

  useEffect(() => {
    if (!mounted || !draftUrlParam || appliedDraftUrlRef.current === draftUrlParam) return;
    appliedDraftUrlRef.current = draftUrlParam;
    heroRef.current?.fillSample(draftUrlParam, true);
  }, [mounted, draftUrlParam]);

  const [calendar] = useState(createCalendarCache);
  useEffect(() => { calendar.preload(); }, [calendar]);

  // Active Navigation Tab
  const [activeTab, setActiveTab] = useState<StudioTab>(
    tabParam === "edit-studio" ? "projects" : tabParam && ["home", "projects", "brand-kit", "assets", "calendar", "analyse", "socials"].includes(tabParam)
      ? tabParam
      : "home"
  );

  // Modals
  const [isUpgradeModalOpen, setIsUpgradeModalOpen] = useState(false);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [pendingDownloadClip] = useState<Clip | null>(null);
  const [inspectedClip, setInspectedClip] = useState<{ clip: Clip; index: number } | null>(null);
  const [publishSelectProjectId, setPublishSelectProjectId] = useState<string | null>(null);
  const [publishSelectedClipId, setPublishSelectedClipId] = useState<string>("");
  const [schedulingClip, setSchedulingClip] = useState<{
    id: string;
    title: string;
    videoUrl: string;
    description?: string;
    hashtags?: string;
    thumb: string;
    compose?: boolean;
  } | null>(null);

  // "Clip is taken" → fly the thumbnail toward the calendar, then open the
  // calendar in placement mode where any date + time can be picked.
  const startScheduling = (clip: Clip, compose = false) => {
    const id = clip.clip_id || `${clip.task_id || "clip"}`;
    const card = document.querySelector(`[data-clip-card="${CSS.escape(id)}"]`);
    const rect = card?.getBoundingClientRect();
    const thumb =
      clip.thumbnail_url || (clip.clip_id ? apiPath(`/thumbnail/${clip.clip_id}`) : "");
    if (rect && !compose && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const img = document.createElement("img");
      img.src = thumb;
      img.alt = "";
      img.style.cssText = `position:fixed;z-index:60;left:${rect.x}px;top:${rect.y}px;width:${rect.width}px;height:${rect.height}px;object-fit:cover;border-radius:14px;pointer-events:none;box-shadow:0 18px 50px rgba(20,21,25,0.35);`;
      document.body.appendChild(img);
      const tx = window.innerWidth * 0.68 - rect.x;
      const ty = 120 - rect.y;
      const anim = img.animate(
        [
          { transform: "translate(0,0) scale(1)", opacity: 1 },
          {
            transform: `translate(${tx}px, ${ty}px) scale(${120 / Math.max(1, rect.width)})`,
            opacity: 0.92,
          },
        ],
        { duration: 520, easing: "cubic-bezier(0.32,0.72,0,1)", fill: "forwards" },
      );
      anim.onfinish = () => img.remove();
    }
    setSchedulingClip({
      compose,
      ...clipPostCopy(clip),
      id,
      title: cleanClipTitle(clip),
      videoUrl: getClipCloudUrl(clip) || clip.download_url || "",
      thumb,
    });
    setActiveTab("calendar");
  };

  // Projects State
  const [projects, setProjects] = useState<StoredProject[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [vaultProjectId, setVaultProjectId] = useState<string | null>(null);

  // Active generation state (triggered by genuine URL or file intake)
  const [isGenerating, setIsGenerating] = useState(false);
  const [generationProgress, setGenerationProgress] = useState(15);
  const [currentStepName, setCurrentStepName] = useState<string>("Analyzing video stream...");
  const [elapsedSec, setElapsedSec] = useState(0);
  const owner = user?.id;
  const homeKey = owner ? `relativ:home-batch:${owner}` : null;
  const activeJobKey = activeJobStorageKey(owner);
  const [homeBatch, setHomeBatch] = useState<HomeBatch | null>(null);
  const [showSamples, setShowSamples] = useState(false);
  const clearHome = React.useCallback(() => {
    setHomeBatch(null);
    setShowSamples(false);
    if (!homeKey) return;
    try { localStorage.setItem(homeKey, "null"); } catch { /* Storage unavailable */ }
  }, [homeKey]);

  useEffect(() => {
    if (!homeBatch) return;
    const timer = window.setTimeout(() => setHomeBatch(null), Math.max(0, homeBatch.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [homeBatch]);

  const [jobNotice, setJobNotice] = useState<string | null>(null);
  const [isCancelling, setIsCancelling] = useState(false);
  // A task ID in the URL only claims a job until the API confirms it, so the
  // active job starts empty. Polling sets it once a real status arrives.
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [jobPhase, setJobPhase] = useState<JobPhase>("idle");
  // The URL decides whether a job link is actually on screen; a finished job
  // clears its params, so the phase falls back to idle without another render.
  const activeJobPhase: JobPhase = taskIdParam || urlParam ? jobPhase : "idle";
  // Tasks this page already polls. Its own taskId rewrite must not rewind them.
  const trackedTaskIdsRef = useRef(new Set<string>());
  const pendingSubmitsRef = useRef(new Map<string, Promise<ProcessInitResponse>>());
  const [generationSummary, setGenerationSummary] = useState<string | null>(null);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [generationTotal, setGenerationTotal] = useState<number | null>(null);
  const [processingThumbnailUrl, setProcessingThumbnailUrl] = useState<string | null>(null);
  const [estimatedTotalSec, setEstimatedTotalSec] = useState<number | null>(null);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-shot mount detection for SSR safety
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!paymentSucceeded) return;
    let cancelled = false;
    let timer: number | undefined;
    let attempts = 0;
    const refreshAfterCheckout = async () => {
      if (cancelled) return;
      await refreshUser(true);
      attempts += 1;
      // Polar delivers the webhook asynchronously. Keep checking for 30s so
      // the credits appear without asking the user to reload the dashboard.
      if (!cancelled && attempts < 10) {
        timer = window.setTimeout(refreshAfterCheckout, 3000);
      }
    };
    void refreshAfterCheckout();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [paymentSucceeded, refreshUser]);

  // Keep only a user-scoped clip ID across provider redirects.
  const draftKey = owner ? `relativ:publish-clip:${owner}` : null;
  const returningFromConnect = Boolean(owner && searchParams.get("connected"));
  useEffect(() => {
    // The entry gate unmounts this tree when the session ends, so there is no
    // stale vault state to reset here — only the vault's owner to clear.
    if (!owner) {
      setActiveVaultOwner(null);
      return;
    }
    setActiveVaultOwner(owner);
    let active = true;
    const stored = getStoredProjects(owner);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reading the vault out of localStorage is an external-system sync
    setProjects(stored);
    const restore = () => {
      let raw = null;
      if (homeKey) {
        try { raw = localStorage.getItem(homeKey); } catch { /* Storage unavailable */ }
      }
      setHomeBatch(restoreHomeBatch(raw, stored, Date.now()));
      setShowSamples(raw === null);
    };
    restore();
    const onStorage = (event: StorageEvent) => {
      if (homeKey && event.key === homeKey) {
        setProjects(getStoredProjects(owner));
        restore();
      }
    };
    window.addEventListener("storage", onStorage);
    void syncVaultProjects(owner).then(async (synced) => {
      if (!active) return;
      setProjects(synced);
      const id = returningFromConnect && draftKey && sessionStorage.getItem(draftKey);
      const clip = id && synced.flatMap(project => project.clips || []).find(item => item.clip_id === id);
      if (id && clip && draftKey) {
        sessionStorage.removeItem(draftKey);
        setSchedulingClip({
          ...clipPostCopy(clip),
          id, compose: true, title: cleanClipTitle(clip),
          videoUrl: getClipCloudUrl(clip) || "", thumb: clip.thumbnail_url || "",
        });
        setActiveTab("calendar");
      }
      const updated = await resolveYouTubeVideoTitles(owner);
      if (active && updated) setProjects(getStoredProjects(owner));
    });
    return () => {
      active = false;
      window.removeEventListener("storage", onStorage);
      // A response that lands after sign-out must not merge into any vault.
      setActiveVaultOwner(null);
    };
  }, [owner, draftKey, returningFromConnect, homeKey]);

  const refreshProjects = () => setProjects(getStoredProjects(owner));

  // Re-attach to any active backend job when returning to Home without a URL/taskId.
  useEffect(() => {
    if (activeTab !== "home" || isGenerating || taskIdParam || urlParam) return;
    let cancelled = false;
    void (async () => {
      const live = await getActiveProcessingTasks();
      if (cancelled) return;
      if (live.active && live.tasks.length > 0) {
        router.replace(`/dashboard?taskId=${encodeURIComponent(live.tasks[0].task_id)}`);
        return;
      }
      try {
        if (activeJobKey) window.localStorage.removeItem(activeJobKey);
      } catch {}
    })();
    return () => {
      cancelled = true;
    };
  }, [activeTab, activeJobKey, isGenerating, taskIdParam, urlParam, router]);

  // Handle incoming taskId or url from VideoIntake redirect
  useEffect(() => {
    if (!taskIdParam && !urlParam) {
      return;
    }

    let restoredTaskId = taskIdParam || undefined;
    let savedJob: { selectionKey?: string; taskId?: string; url?: string | null; aspectRatio?: string; sourceThumbnailUrl?: string | null; clipCount?: number; savedAt?: number } | null = null;
    try {
      savedJob = activeJobKey ? JSON.parse(window.localStorage.getItem(activeJobKey) || "null") : null;
    } catch {
      savedJob = null;
    }
    const parsedClipCount = clipCountParam
      ? Math.min(4, Math.max(1, Math.trunc(Number(clipCountParam)) || 2))
      : undefined;
    const savedFresh = Boolean(savedJob?.savedAt && Date.now() - savedJob.savedAt < 24 * 60 * 60 * 1000);
    if (!restoredTaskId && urlParam) {
      if (savedFresh && savedJob?.taskId && savedJob.url === urlParam && savedJob.aspectRatio === aspectRatio && savedJob.selectionKey === selectionKey && (savedJob.clipCount ?? 2) === (parsedClipCount ?? 2)) {
        restoredTaskId = savedJob.taskId;
      }
    }

    const existing = getStoredProjects(owner).find((project) => restoredTaskId && project.taskId === restoredTaskId);
    if (existing && existing.status === "ready" && existing.clips.length > 0) {
      // The job already finished, so the link has nothing left to restore: drop
      // its saved intake and go home, where the vault rebuilds from storage.
      try {
        if (activeJobKey && savedJob?.taskId === restoredTaskId) {
          window.localStorage.removeItem(activeJobKey);
        }
      } catch {}
      // eslint-disable-next-line react-hooks/set-state-in-effect -- a finished job's URL is the source of truth, so restoring it is an external-system sync
      setIsGenerating(false);
      router.replace("/dashboard");
      return;
    }

    clearHome();
    setActiveTab("home");
    const initialYtId = extractYouTubeVideoId(urlParam) ??
      (savedFresh && restoredTaskId && savedJob?.taskId === restoredTaskId
        ? extractYouTubeVideoId(savedJob.url) : null);
    const sourceName = urlParam
      ? (initialYtId ? `Youtube Video : "${initialYtId}"` : "Youtube Video")
      : "Uploaded Video";
    const initialThumb =
      getYouTubeThumbnail(urlParam) ||
      existing?.sourceThumbnailUrl ||
      (savedFresh && (!restoredTaskId || savedJob?.taskId === restoredTaskId)
        ? savedJob?.sourceThumbnailUrl || getYouTubeThumbnail(savedJob?.url)
        : null) ||
      null;
    const requestedCountForEstimate = parsedClipCount ??
      (savedFresh && restoredTaskId && savedJob?.taskId === restoredTaskId ? savedJob.clipCount : undefined) ?? 2;
    const enableEditingFlag = enableEditingParam === "0" || enableEditingParam === "false" ? false : true;
    const selectedSeconds = !percent && startParam !== null && endParam !== null
      ? Number(endParam) - Number(startParam) : 0;
    const initialEstimate = estimateInitialGenerationSeconds(requestedCountForEstimate, enableEditingFlag, selectedSeconds);

    // A freshly submitted job is ours the moment we submit it. A reopened
    // `?taskId=` link is only a claim until `/status` answers for this account,
    // so its project stays in memory and is only saved once the API confirms
    // the job — a 404/401 must not leave a ghost card in the Clip Vault.
    const newProj: StoredProject = existing ?? (restoredTaskId
      ? {
          ...createPendingProject(sourceName, restoredTaskId, folderTaskId),
          sourceThumbnailUrl: initialThumb ?? undefined,
          sourceVideoId: initialYtId ?? undefined,
        }
      : createNewProject(sourceName, restoredTaskId, folderTaskId, owner));
    let projectPersisted = Boolean(existing);
    const persistProject = (title?: string | null, thumbnail?: string | null) => {
      if (projectPersisted) return;
      projectPersisted = true;
      saveProject(
        {
          ...newProj,
          title: title?.trim() || newProj.title,
          sourceThumbnailUrl: thumbnail || newProj.sourceThumbnailUrl,
        },
        owner,
      );
      setProjects(getStoredProjects(owner));
    };
    if ((initialThumb && !existing?.sourceThumbnailUrl) || (initialYtId && !existing?.sourceVideoId)) {
      updateProjectSource(newProj.id, existing?.title || sourceName, initialThumb, initialYtId, owner);
    }
    if (initialThumb) setProcessingThumbnailUrl(initialThumb);
    if (initialYtId && (!existing || existing.title.includes(initialYtId))) {
      fetch(`https://noembed.com/embed?url=https://www.youtube.com/watch?v=${initialYtId}`)
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (data?.title) {
            updateProjectSource(newProj.id, `Youtube Video : "${data.title.trim()}"`, initialThumb, initialYtId, owner);
            setProjects(getStoredProjects(owner));
          }
        })
        .catch(() => {});
    }
    setProjects(getStoredProjects(owner));
    setActiveProjectId(newProj.id);
    setGenerationSummary(null);
    setGenerationError(null);
    // A reopened link is unverified: no progress, elapsed time, ETA or cancel
    // target until the API answers. A fresh submit owns its clock from zero,
    // and a task this page already polls keeps the numbers on screen.
    const trackedTask = restoredTaskId ? trackedTaskIdsRef.current.has(restoredTaskId) : false;
    const startView = restoredTaskId
      ? (trackedTask ? resumedJobView() : reopenedJobView())
      : freshJobView(initialEstimate);
    setJobPhase(startView.phase);
    setIsGenerating(startView.isGenerating);
    if (startView.stepName) setCurrentStepName(startView.stepName);
    if (startView.resetNumbers) {
      setGenerationProgress(startView.progress ?? 0);
      setElapsedSec(startView.elapsedSeconds ?? 0);
      setEstimatedTotalSec(startView.estimatedTotalSeconds);
    }
    if (startView.phase === "checking") {
      setGenerationTotal(null);
    } else if (startView.resetNumbers) {
      setGenerationTotal(requestedCountForEstimate);
    }

    let isMounted = true;
    let stopActivePolling: (() => void) | null = null;
    // Never drop clips the server already delivered for this project.
    const storedClipsOf = (projectId: string) =>
      getStoredProjects(owner).find((project) => project.id === projectId)?.clips ?? [];

    const startPolling = (tid: string) => {
      stopActivePolling?.();
      trackedTaskIdsRef.current.add(tid);
      setActiveTaskId(tid);
      updateProjectTaskId(newProj.id, tid, owner);
      const persistedThumb =
        getYouTubeThumbnail(urlParam) ||
        existing?.sourceThumbnailUrl ||
        (savedFresh && savedJob?.taskId === tid ? savedJob?.sourceThumbnailUrl || getYouTubeThumbnail(savedJob?.url) : null) ||
        null;
      try {
        if (activeJobKey) {
          window.localStorage.setItem(
            activeJobKey,
            JSON.stringify({
              taskId: tid,
              url: urlParam || (savedFresh && savedJob?.taskId === tid ? savedJob?.url || null : null),
              aspectRatio: urlParam ? aspectRatio : savedJob?.aspectRatio,
              selectionKey: urlParam ? selectionKey : savedJob?.selectionKey,
              sourceThumbnailUrl: persistedThumb,
              clipCount: requestedCountForEstimate,
              savedAt: Date.now(),
            })
          );
        }
      } catch {
        // Query-string taskId remains sufficient when storage is unavailable.
      }
      if (taskIdParam !== tid) {
        router.replace(`/dashboard?taskId=${encodeURIComponent(tid)}`);
      }
      const deadlineFor = createJobDeadline();
      const pollMs = 2500;
      let pollTimer: number | null = null;
      let polling = false;
      let stopped = false;
      // A reopened link shows a reconnect state until this flips on real data.
      let confirmed = false;
      let missingChecks = 0;
      let knownProgress = restoredTaskId ? 0 : 20;
      const clearPollTimer = () => {
        if (pollTimer !== null) {
          window.clearTimeout(pollTimer);
          pollTimer = null;
        }
      };
      const stopPolling = () => {
        stopped = true;
        clearPollTimer();
      };
      const schedulePoll = () => {
        if (!isMounted || stopped || isPageHidden()) return;
        clearPollTimer();
        pollTimer = window.setTimeout(() => void pollOnce(), pollMs);
      };
      const pollOnce = async () => {
        if (!isMounted || stopped || polling) return;
        clearPollTimer();
        if (isPageHidden()) return;
        polling = true;
        try {
          const status = await checkProcessingStatus(tid);
          if (!isMounted || stopped) return;
          // The first real answer decides what this link actually is.
          if (!confirmed) {
            confirmed = true;
            // The API just confirmed the job belongs to this account, so a
            // reopened link's project may finally be written to storage with
            // the source details the status call reported.
            persistProject(status.source_name, status.source_thumbnail_url);
            setJobPhase("live");
            setIsGenerating(true);
          }
          // The worker settles reservations before publishing a terminal status.
          if (status.status === "failed" || status.status === "complete") {
            void fetchCredits().catch(() => {
              // A balance refresh failure must not hide the generation result.
            });
          }
          updateProjectSource(newProj.id, status.source_name, status.source_thumbnail_url, undefined, owner);
          if (status.source_thumbnail_url) {
            setProcessingThumbnailUrl(status.source_thumbnail_url);
            try {
              if (activeJobKey) {
                const rawSaved = JSON.parse(window.localStorage.getItem(activeJobKey) || "null");
                if (rawSaved && rawSaved.taskId === tid && !rawSaved.sourceThumbnailUrl) {
                  window.localStorage.setItem(
                    activeJobKey,
                    JSON.stringify({ ...rawSaved, sourceThumbnailUrl: status.source_thumbnail_url })
                  );
                }
              }
            } catch {}
          }
          const requestedTotal = status.clips_requested ?? status.clips_total;
          if (typeof requestedTotal === "number") setGenerationTotal(requestedTotal);
          // Elapsed time is the server's, so a reload mid-job resumes the real
          // clock instead of restarting at zero.
          const serverElapsed = elapsedSecondsFromStatus(status, Date.now());
          if (serverElapsed != null) setElapsedSec(serverElapsed);
          const deadline = deadlineFor(status);
          if (deadline != null) setEstimatedTotalSec(deadline);

          if (status.status === "complete" && status.clips && status.clips.length > 0) {
            stopPolling();
            trackedTaskIdsRef.current.delete(tid);
            setIsGenerating(false);
            setGenerationError(null);
            setGenerationSummary(status.honest_message || `${(status.clips ?? []).length} of ${status.clips_requested ?? requestedCountForEstimate} requested clips ready`);
            setGenerationProgress(100);
            updateProjectStatus(newProj.id, "ready", status.clips ?? [], 100, owner);
            const batch = { taskId: tid, expiresAt: Date.now() + HOME_DURATION };
            setHomeBatch(batch);
            if (homeKey) {
              try { localStorage.setItem(homeKey, JSON.stringify(batch)); } catch { /* In-memory selection still works. */ }
            }
            setProjects(getStoredProjects(owner));
            if (activeJobKey) {
              try { window.localStorage.removeItem(activeJobKey); } catch {}
            }
            window.setTimeout(() => {
              void syncVaultProjects(owner).then((synced) => setProjects(synced));
            }, 3000);
            router.replace("/dashboard");
          } else if (status.status === "cancelled") {
            stopPolling();
            trackedTaskIdsRef.current.delete(tid);
            setIsGenerating(false);
            setActiveTaskId(null);
            setGenerationError(null);
            setJobNotice(status.error || "Generation cancelled.");
            if (status.clips && status.clips.length > 0) {
              updateProjectStatus(newProj.id, "ready", status.clips, 100, owner);
            } else {
              deleteProject(newProj.id, owner);
            }
            setProjects(getStoredProjects(owner));
            if (activeJobKey) {
              try { window.localStorage.removeItem(activeJobKey); } catch {}
            }
            void fetchCredits().catch(() => {});
            void refreshUser(true);
            router.replace("/dashboard");
          } else if (status.status === "failed" || status.status === "complete") {
            stopPolling();
            trackedTaskIdsRef.current.delete(tid);
            setIsGenerating(false);
            setGenerationError(status.error || (status.status === "complete"
              ? "No clips were produced. Please retry or try a different video."
              : "Generation could not be completed."));
            // Keep any clip that was already delivered for this project.
            const kept = storedClipsOf(newProj.id);
            updateProjectStatus(newProj.id, "failed", kept, kept.length > 0 ? 100 : 0, owner);
            setProjects(getStoredProjects(owner));
            if (activeJobKey) {
              try { window.localStorage.removeItem(activeJobKey); } catch {}
            }
            router.replace("/dashboard");
          } else {
            const serverProgress = progressFromStatus(status);
            if (serverProgress != null) knownProgress = Math.min(95, serverProgress);
            setGenerationProgress(knownProgress);
            if (status.clips?.length) {
              updateProjectStatus(newProj.id, "processing", status.clips, knownProgress, owner);
              setProjects(getStoredProjects(owner));
            }
            setGenerationSummary(`${status.clips_ready ?? status.clips?.length ?? 0} of ${status.clips_requested ?? status.clips_total ?? requestedCountForEstimate} requested clips ready`);
            if (status.step_name || status.current_step) {
              setCurrentStepName(status.step_name || status.current_step || JOB_RECONNECTING_STEP);
            }
          }
        } catch (err) {
          if (!isMounted) return;
          let outcome = classifyJobStatusFailure(err);
          if (outcome.kind === "missing" && !restoredTaskId && missingChecks < 4) {
            // A job submitted seconds ago can be briefly invisible while its
            // row lands. Reconnect a few times before saying it is gone.
            missingChecks += 1;
            outcome = { kind: "retry", message: null };
          }
          if (outcome.kind === "retry") {
            setCurrentStepName(`${JOB_RECONNECTING_STEP} Processing may still be running.`);
          } else if (outcome.kind === "missing" || outcome.kind === "unauthorized") {
            // The API cannot see this job for this account. Say so plainly and
            // leave the vault untouched instead of faking a failure or a job.
            stopPolling();
            trackedTaskIdsRef.current.delete(tid);
            setIsGenerating(false);
            setJobPhase("missing");
            setActiveTaskId(null);
            if (restoredTaskId) {
              setGenerationError(null);
              setJobNotice(outcome.message);
            } else {
              setGenerationError(err instanceof Error ? err.message : outcome.message);
            }
            if (outcome.kind === "missing") {
              // The job is really gone: settle the local project but keep any
              // clip the server already delivered for it.
              const kept = storedClipsOf(newProj.id);
              // A reopened link may belong to another sign-in, so a 404 for this
              // account proves nothing about the job: keep its saved project
              // untouched (never rewrite a running job as "failed") and keep the
              // ?taskId= notice on screen so re-signing in can restore it.
              const unverifiedReopen = Boolean(restoredTaskId) && kept.length === 0;
              if (!unverifiedReopen) {
                if (kept.length > 0) {
                  updateProjectStatus(newProj.id, "ready", kept, 100, owner);
                } else {
                  updateProjectStatus(newProj.id, "failed", [], 0, owner);
                }
                setProjects(getStoredProjects(owner));
                if (activeJobKey) {
                  try { window.localStorage.removeItem(activeJobKey); } catch {}
                }
                void fetchCredits().catch(() => {});
                router.replace("/dashboard");
              }
            }
            // A session that simply cannot see the job keeps its saved link and
            // project, so re-signing in can restore the real state.
          } else {
            stopPolling();
            trackedTaskIdsRef.current.delete(tid);
            setIsGenerating(false);
            setJobPhase("idle");
            setGenerationError(outcome.message || "Could not retrieve job status. Please try again.");
            const kept = storedClipsOf(newProj.id);
            if (confirmed || !restoredTaskId || kept.length > 0) {
              updateProjectStatus(newProj.id, "failed", kept, kept.length > 0 ? 100 : 0, owner);
              setProjects(getStoredProjects(owner));
            }
          }
        } finally {
          polling = false;
          if (isMounted && !stopped) schedulePoll();
        }
      };
      const unsubscribeResume = onPageResume(() => {
        if (!isMounted || stopped || polling) return;
        clearPollTimer();
        void pollOnce();
      });
      stopActivePolling = () => {
        unsubscribeResume();
        stopPolling();
      };
      void pollOnce();
    };

    if (restoredTaskId) {
      startPolling(restoredTaskId);
    } else if (urlParam) {
      let captionStyle: Record<string, unknown> | undefined;
      try { captionStyle = captionStyleParam ? JSON.parse(captionStyleParam) : undefined; } catch { captionStyle = undefined; }
      // One submit per intake, even if this effect re-runs before it settles.
      const submitKey = [
        owner ?? "anon",
        urlParam,
        selectionKey,
        parsedClipCount ?? "",
        aspectRatio,
        captionStyleParam ?? "",
      ].join("|");
      let pendingSubmit: Promise<ProcessInitResponse> | null = null;
      void (async () => {
        try {
          // On page reload with ?url=..., check if this job is already running
          // on the backend instead of submitting a duplicate job that hits the
          // plan's active-task concurrency limit.
          const live = await getActiveProcessingTasks();
          if (!isMounted) return;
          const sameSource = live.tasks.find((task) => task.source_name === urlParam);
          if (sameSource) {
            startPolling(sameSource.task_id);
            return;
          }
          if (live.active && live.tasks.length > 0 && !aspectRatio && !parsedClipCount && !copyrightCheck) {
            startPolling(live.tasks[0].task_id);
            return;
          }
          const enableEditing = enableEditingParam === "0" || enableEditingParam === "false" ? false : true;
          pendingSubmit = shareInflight(pendingSubmitsRef.current, submitKey, () =>
            submitYouTubeUrl(urlParam, {
              clipCount: parsedClipCount,
              copyrightCheck,
              aspectRatio,
              folderTaskId,
              assetIds: assetParam?.split(","),
              sourceRange: startParam !== null && endParam !== null
                ? { start: Number(startParam), end: Number(endParam), percent } : undefined,
              captionStyle,
              tailBufferSeconds: tailBufferParam === "0" ? 0 : 5,
              thumbnailOutroSeconds: thumbnailOutroParam === "0" ? 0 : 4,
              enableEditing,
              niche: searchParams.get("niche") || undefined,
              enableMotionGraphics: searchParams.get("motion") !== "0",
              enableAutoSfx: searchParams.get("sfx") !== "0",
            })
          );
          const init = await pendingSubmit;
          if (!isMounted) return;
          if (init.taskId) {
            startPolling(init.taskId);
          } else {
            setTimeout(() => {
              if (!isMounted) return;
              setIsGenerating(false);
              setGenerationError("Backend did not return a task ID. Check backend logs.");
              updateProjectStatus(newProj.id, "failed", storedClipsOf(newProj.id), 0, owner);
              setProjects(getStoredProjects(owner));
            }, 1000);
          }
        } catch (err: unknown) {
          if (!isMounted) return;
          const msg = err instanceof Error ? err.message : "Service offline";
          // The plan already has a job running: reattach to it instead of
          // asking the user to wait or retrying the submit.
          if (isActiveJobLimitError(err)) {
            const live = await getActiveProcessingTasks();
            if (!isMounted) return;
            const match = live.tasks.find((task) => task.source_name === urlParam) ?? live.tasks[0];
            if (match) {
              startPolling(match.task_id);
              return;
            }
          }
          setIsGenerating(false);
          setGenerationError(msg);
          updateProjectStatus(newProj.id, "failed", storedClipsOf(newProj.id), 0, owner);
          setProjects(getStoredProjects(owner));
        } finally {
          if (pendingSubmit) releaseInflight(pendingSubmitsRef.current, submitKey, pendingSubmit);
        }
      })();
    }

    return () => {
      isMounted = false;
      stopActivePolling?.();
    };
  }, [owner, homeKey, activeJobKey, clearHome, router, tabParam, taskIdParam, urlParam, captionStyleParam, tailBufferParam, thumbnailOutroParam, clipCountParam, copyrightCheck, enableEditingParam, aspectRatio, folderTaskId, startParam, endParam, percent, assetParam, selectionKey]);

  // Elapsed timer only — progress and the ETA come from the backend so the UI
  // never races ahead of the real pipeline. It runs only for a confirmed job,
  // and the value is seeded from the server clock when a link is reopened.
  useEffect(() => {
    if (!isGenerating || isCheckingJob(activeJobPhase)) return;
    const interval = setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [isGenerating, activeJobPhase]);

  // Active genuine project
  const activeProject = projects.find((p) => p.id === activeProjectId) || null;

  const sourceLinks = React.useMemo(() => clipSourceLinks(projects), [projects]);
  const folders = React.useMemo(() => groupFolders(projects), [projects]);
  const vaultProject = folders.find((project) => project.id === vaultProjectId);

  const homeProject = isGenerating
    ? (activeProject?.clips.length ? activeProject : null)
    : taskIdParam || urlParam ? null : latestHomeBatch(projects, homeBatch);

  // Real download handler
  const handleRequestDownload = (clip: Clip) => {
    executeDownload(clip);
  };

  const executeDownload = async (clip: Clip) => {
    const clipId = clip.clip_id;
    if (!clipId) return;
    let downloadHref: string;
    try {
      // Always ask for a download ticket. A plain public media URL has no
      // Content-Disposition, so cross-origin browsers open it in a new tab
      // instead of saving it.
      downloadHref = await Promise.race([
        getDirectMediaUrl(clipId, true),
        new Promise<string>((_, reject) =>
          window.setTimeout(() => reject(new Error("Ticket timeout")), 15000)
        ),
      ]);
    } catch {
      // Same-origin proxy download always sets attachment disposition.
      downloadHref = apiPath(`/download/${encodeURIComponent(clipId)}?download=1`);
    }
    const a = document.createElement("a");
    a.href = downloadHref;
    a.download = `${clip.clip_id || "relativ_clip"}.mp4`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const renderProjectClips = (project: StoredProject, showEditAction = false, totalClips?: number | null) => {
    const firstPublishable = project.clips?.find(clip => clip.clip_id);
    const readyCount = project.clips?.length || 0;
    const totalCount = Math.max(readyCount, totalClips || 0);
    const placeholderCount = Math.max(0, totalCount - readyCount);
    return (
    <div className="space-y-4 pt-2">
      <div className="flex flex-col justify-between gap-3 border-b border-[#F2EFE9]/[0.08] pb-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-base font-semibold text-[#F2EFE9] sm:text-lg">
            {project.title && project.title !== "My Clips Project"
              ? formatProjectTitle(project.title)
              : "Give me highlight compilations of all the exciting moments in this video"}{" "}
            <span className="font-normal tabular-nums text-[#F2EFE9]/55">({readyCount}{totalCount > readyCount ? ` / ${totalCount}` : ""})</span>
          </h2>
          <span suppressHydrationWarning className="mt-0.5 block text-xs text-[#F2EFE9]/55">
            Generated {project.createdAt ? new Date(project.createdAt).toLocaleDateString() : "Today"} · 1080×1920 Vertical HD
          </span>
        </div>

        <div className="flex items-center gap-2.5">
          {publishSelectProjectId === project.id ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setPublishSelectProjectId(null);
                  setPublishSelectedClipId("");
                }}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#F2EFE9]/[0.12] bg-[#15171C] px-3 py-1.5 text-xs font-medium text-[#F2EFE9]/72 transition hover:border-[#F2EFE9]/[0.2] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <X className="h-3.5 w-3.5" />
                <span>Cancel</span>
              </button>
              <button
                type="button"
                disabled={!publishSelectedClipId}
                onClick={() => {
                  const chosen = (project.clips || []).find((c) => c.clip_id === publishSelectedClipId);
                  if (!chosen) return;
                  setPublishSelectProjectId(null);
                  setPublishSelectedClipId("");
                  startScheduling(chosen, true);
                }}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#4D74FF] px-3.5 py-1.5 text-xs font-semibold text-[#F2EFE9] shadow-[0_4px_14px_rgba(77,116,255,0.28)] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-45"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>Select</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={!firstPublishable}
              onClick={() => {
                if (!firstPublishable) return;
                setPublishSelectProjectId(project.id);
                setPublishSelectedClipId("");
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#F2EFE9]/[0.12] bg-[#15171C] px-3 py-1.5 text-xs font-medium text-[#F2EFE9] shadow-[0_1px_2px_rgba(0,0,0,0.28)] transition hover:border-[#4D74FF]/55 hover:bg-[#4D74FF]/[0.14] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Share2 className="h-3.5 w-3.5" />
              <span>Publish to Socials</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              if (project.clips?.[0]) handleRequestDownload(project.clips[0]);
            }}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#4D74FF] px-4 py-1.5 text-xs font-semibold text-[#F2EFE9] shadow-[0_4px_14px_rgba(77,116,255,0.25)] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Download All</span>
          </button>
        </div>
      </div>

      {publishSelectProjectId === project.id && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-[#4D74FF]/30 bg-[#4D74FF]/[0.12] px-3.5 py-2 text-xs text-[#C8D7FF]">
          <span className="font-medium">
            {publishSelectedClipId
              ? "1 clip selected — click Select to set title, description & publish."
              : "Tap a clip from this folder to choose which video to upload."}
          </span>
        </div>
      )}

      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,132px),176px))] justify-start gap-x-3 gap-y-4 py-2 sm:gap-x-4">
        {(project.clips || []).map((clip, index) => {
          const inSelectionMode = publishSelectProjectId === project.id;
          const isPicked = inSelectionMode && Boolean(clip.clip_id) && publishSelectedClipId === clip.clip_id;
          return (
            <ClipCard
              key={clip.clip_id || index}
              clip={clip}
              sourceHref={sourceLinks.get(clip.clip_id)}
              index={index}
              selectionMode={inSelectionMode}
              isSelected={isPicked}
              onSelect={() => {
                if (inSelectionMode) {
                  if (!clip.clip_id) return;
                  setPublishSelectedClipId((prev) => (prev === clip.clip_id ? "" : clip.clip_id));
                } else {
                  setInspectedClip({ clip, index });
                }
              }}
              onRequestDownload={() => handleRequestDownload(clip)}
              onSchedule={() => startScheduling(clip)}
              onEdit={showEditAction ? () => router.push(`/editor/${encodeURIComponent(clip.clip_id)}`) : undefined}
            />
          );
        })}
        {Array.from({ length: placeholderCount }).map((_, offset) => (
          <ClipPlaceholder
            key={`placeholder-${readyCount + offset}`}
            index={readyCount + offset}
            total={totalCount}
          />
        ))}
      </div>
    </div>
    );
  };

  const resolvedActiveTaskId = activeTaskId || taskIdParam || activeProject?.taskId || null;
  const canEditActiveJob = Boolean(isGenerating && resolvedActiveTaskId);
  const activeJobUrl =
    urlParam ||
    (activeProject?.sourceVideoId ? `https://www.youtube.com/watch?v=${activeProject.sourceVideoId}` : null);

  const handleCancelJob = async (taskId: string, projectId?: string | null) => {
    if (!taskId || isCancelling) return;
    setIsCancelling(true);
    setGenerationError(null);
    try {
      const receipt = await cancelGenerationTask(taskId);
      setIsGenerating(false);
      setActiveTaskId(null);
      setJobNotice(receipt.message);
      if (activeJobKey) {
        try { window.localStorage.removeItem(activeJobKey); } catch {}
      }
      if (receipt.clips_kept > 0) {
        void syncVaultProjects(owner).then(setProjects);
      } else {
        const targetId = projectId || projects.find((p) => p.taskId === taskId)?.id;
        if (targetId) deleteProject(targetId, owner);
        setProjects(getStoredProjects(owner));
      }
      void fetchCredits().catch(() => {});
      void refreshUser(true);
      router.replace("/dashboard");
    } catch (err) {
      if (isSettledCancelError(err)) {
        // The job finished before the cancel landed. Refresh the vault instead
        // of reporting a cancel failure for work that already completed.
        setIsGenerating(false);
        setActiveTaskId(null);
        setJobNotice("This job already finished. Your clips are in the Clip Vault.");
        if (activeJobKey) {
          try { window.localStorage.removeItem(activeJobKey); } catch {}
        }
        void syncVaultProjects(owner).then(setProjects);
        void fetchCredits().catch(() => {});
        void refreshUser(true);
        router.replace("/dashboard");
        return;
      }
      setGenerationError(err instanceof Error ? err.message : "Could not cancel generation.");
    } finally {
      setIsCancelling(false);
    }
  };

  const handleUpdateActiveConfig = async (taskId: string, patch: UpdateActiveTaskOptionsPayload) => {
    const res = await updateActiveTaskOptions(taskId, patch);
    if (!res.applied_to_current_job) throw new Error(res.message);
    if ("folder_task_id" in patch) {
      const project = getStoredProjects(owner).find(p => p.taskId === taskId);
      if (project) {
        saveProject({ ...project, folderTaskId: patch.folder_task_id ?? undefined }, owner);
        setProjects(getStoredProjects(owner));
      }
    }
    setJobNotice(res.message);
  };

  if (!mounted) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0E0F12] font-sans text-[#F2EFE9]">
        <DashboardLoading />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen font-sans text-[#F2EFE9] selection:bg-[#4D74FF] selection:text-[#F2EFE9]">
      {/* ── Studio Sidebar (Dark creative console rail) ── */}
      <StudioSidebar
        activeTab={activeTab}
        onSelectTab={(t) => setActiveTab(t)}
        onOpenEdit={() => setIsEditModalOpen(true)}
      />

      {/* ── Main Studio Stage ── */}
      <div className="flex min-w-0 flex-1 flex-col overflow-y-auto">
        {/* Top Header & Upgrade Banner */}
        <StudioHeader
          onOpenUpgrade={() => setIsUpgradeModalOpen(true)}
          onOpenEdit={() => setIsEditModalOpen(true)}
        />

        {/* Content Pane */}
        <main className="mx-auto w-full min-w-0 max-w-[1480px] flex-1 space-y-8 p-5 pb-24 sm:p-8 sm:pb-24 lg:pb-10 xl:px-12 xl:py-10">
          {paymentSucceeded && (
            <div role="status" className="mx-auto flex max-w-5xl items-center gap-3 rounded-xl border border-emerald-400/25 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-400" />
              <div><span className="font-semibold text-emerald-100">Checkout complete.</span> Your balance updates once RelatiV receives the payment confirmation.</div>
            </div>
          )}
          {jobNotice && (
            <div role="status" className="mx-auto flex max-w-[1120px] items-center justify-between gap-3 rounded-xl border border-[#4D74FF]/30 bg-[#4D74FF]/[0.12] px-4 py-3 text-xs font-medium text-[#F2EFE9]">
              <span>{jobNotice}</span>
              <button
                type="button"
                onClick={() => setJobNotice(null)}
                className="shrink-0 cursor-pointer rounded-md px-2 py-1 text-xs font-semibold text-[#9DB6FF] transition hover:bg-[#F2EFE9]/[0.08] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                Dismiss
              </button>
            </div>
          )}
          {/* TAB 1: HOME STUDIO — stay mounted so URL input, preview checks, and uploads survive tab switches */}
          <div
            hidden={activeTab !== "home"}
            className={activeTab === "home" ? "mx-auto max-w-[1120px] space-y-6 sm:space-y-7" : "hidden"}
          >
              <h1 className={`${styles.headline} text-balance text-center text-[clamp(1.8rem,3vw,2.5rem)] font-semibold leading-tight tracking-[-0.045em] text-[#F2EFE9]`}>Make a clip from any long video.</h1>
              {/* Studio Central Hero Intake Station */}
              <StudioHero
                ref={heroRef}
                onSourceSelected={() => {
                  setGenerationError(null);
                  setJobNotice(null);
                  clearHome();
                }}
                isGenerating={isGenerating}
                canEditActiveJob={canEditActiveJob}
                activeJobUrl={activeJobUrl}
                activeTaskId={resolvedActiveTaskId}
                onUpdateActiveConfig={handleUpdateActiveConfig}
                onStartProcess={(tid) => {
                  router.push(`/dashboard?taskId=${tid}`);
                }}
                onSubmitUrl={(u, config) => {
                  const styleQuery = config.captionStyle ? `&captionStyle=${encodeURIComponent(JSON.stringify(config.captionStyle))}` : "";
                  const finishQuery = `&aspectRatio=${encodeURIComponent(config.aspectRatio)}&tailBuffer=${config.includeNaturalTail ? 5 : 0}&thumbnailOutro=${config.includeThumbnailOutro ? 4 : 0}&clipCount=${config.clipCount}${config.copyrightCheck ? "&copyrightCheck=1" : ""}&enableEditing=${config.enableEditing ? 1 : 0}&niche=${encodeURIComponent(config.template)}&motion=${config.enableMotionGraphics ? 1 : 0}&sfx=${config.enableAutoSfx ? 1 : 0}`;
                  setGenerationTotal(config.clipCount);
                  const range = config.sourceRange;
                  const rangeQuery = range ? `&startSec=${range.start}&endSec=${range.end}${range.percent ? "&rangeUnit=percent" : ""}` : "";
                  const folderQuery = config.folderTaskId ? `&folder=${encodeURIComponent(config.folderTaskId)}` : "";
                  const assetsQuery = config.assetIds?.length ? `&assets=${config.assetIds.join(",")}` : "";
                  router.push(`/dashboard?url=${encodeURIComponent(u)}${styleQuery}${finishQuery}${rangeQuery}${folderQuery}${assetsQuery}`);
                }}
                onOpenUpgrade={() => setIsUpgradeModalOpen(true)}
                onOpenEdit={() => setIsEditModalOpen(true)}
              />

              {/* ── Reopened job: neutral until the API confirms it owns the link ── */}
              {isCheckingJob(activeJobPhase) && !isGenerating && (
                <div
                  role="status"
                  aria-live="polite"
                  className="flex items-center gap-3 rounded-xl border border-[#4D74FF]/30 bg-[#15171C] px-4 py-3 text-sm text-[#F2EFE9]/72 shadow-[0_12px_32px_rgba(0,0,0,0.4)]"
                >
                  <RefreshCw className="h-4 w-4 shrink-0 text-[#4D74FF] motion-safe:animate-spin" aria-hidden="true" />
                  <span>Checking your job… Your clips stay saved while we reconnect.</span>
                </div>
              )}

              {/* ── ACTIVE GENERATION / WAITING STATE (Only when actively processing and project is not ready) ── */}
              {isGenerating && (!activeProject || (activeProject.status !== "ready" && (activeProject.clips?.length || 0) === 0)) && (
                <div className="rounded-2xl border border-[#F2EFE9]/[0.09] bg-[#15171C] p-4 shadow-[0_20px_50px_rgba(0,0,0,0.48)] sm:p-6">
                  <VideoProcessingView
                    thumbnailUrl={
                      processingThumbnailUrl ||
                      getYouTubeThumbnail(urlParam) ||
                      activeProject?.sourceThumbnailUrl ||
                      getClipCloudThumbnailUrl(activeProject?.clips?.[0]) ||
                      activeProject?.clips?.[0]?.thumbnail_url ||
                      null
                    }
                    progress={generationProgress}
                    estimatedRemainingSeconds={estimatedTotalSec == null ? null : Math.max(0, estimatedTotalSec - elapsedSec)}
                    estimatedTotalSeconds={estimatedTotalSec}
                    elapsedSeconds={elapsedSec}
                    clipsRequested={generationTotal ?? (clipCountParam ? Number(clipCountParam) || 2 : null)}
                    clipsReady={activeProject?.clips?.length ?? 0}
                    stepName={currentStepName}
                    onCancel={
                      resolvedActiveTaskId
                        ? () => void handleCancelJob(resolvedActiveTaskId, activeProject?.id)
                        : undefined
                    }
                    isCancelling={isCancelling}
                    canEditSettings={canEditActiveJob}
                    onEditSettings={() => heroRef.current?.openConfig()}
                  />
                </div>
              )}

              {/* ── Processing projects synced from Clip Vault when not actively polling on Home ── */}
              {!isGenerating && !isCheckingJob(activeJobPhase) && projects.some((p) => p.status === "processing") && (
                <div className="space-y-2.5">
                  {projects.filter((p) => p.status === "processing").map((proj) => (
                    <div
                      key={proj.id}
                      className="flex items-center justify-between gap-4 rounded-xl border border-[#E8A849]/30 bg-[#15171C] px-4 py-3 shadow-[0_12px_32px_rgba(0,0,0,0.4)]"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        {proj.sourceThumbnailUrl ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={proj.sourceThumbnailUrl}
                            alt=""
                            className="h-12 w-20 shrink-0 rounded-lg bg-[#1D2028] object-cover"
                          />
                        ) : (
                          <span className="grid h-12 w-20 shrink-0 place-items-center rounded-lg bg-[#1D2028] text-[#4D74FF]">
                            <Video className="h-5 w-5" />
                          </span>
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E8A849]/25 bg-[#E8A849]/[0.14] px-2 py-0.5 text-[11px] font-semibold text-[#E8A849]">
                              <span className="h-1.5 w-1.5 rounded-full bg-[#E8A849] motion-safe:animate-pulse" />
                              Processing
                            </span>
                            {typeof proj.progress === "number" && proj.progress > 0 && (
                              <span className="text-xs font-medium tabular-nums text-[#F2EFE9]/62">
                                {Math.min(99, Math.round(proj.progress))}%
                              </span>
                            )}
                          </div>
                          <p className="mt-1 truncate text-sm font-semibold text-[#F2EFE9]">
                            {formatProjectTitle(proj.title)}
                          </p>
                        </div>
                      </div>
                      {proj.taskId && (
                        <div className="flex shrink-0 items-center gap-2">
                          <button
                            type="button"
                            disabled={isCancelling}
                            onClick={() => void handleCancelJob(proj.taskId!, proj.id)}
                            className="cursor-pointer rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs font-semibold text-rose-300 transition hover:bg-rose-500/20 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-400 disabled:opacity-50"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => router.replace(`/dashboard?taskId=${encodeURIComponent(proj.taskId!)}`)}
                            className="cursor-pointer rounded-lg bg-[#4D74FF] px-3.5 py-2 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                          >
                            View progress
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* ── Error Banner ── */}
              {generationError && !isGenerating && (
                <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs font-medium text-rose-200">
                  <div className="flex items-center gap-2">
                    <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
                    <span>{generationError}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setGenerationError(null)}
                    className="cursor-pointer text-xs font-semibold text-rose-300 underline hover:text-rose-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-400"
                  >
                    Dismiss
                  </button>
                </div>
              )}

              {generationSummary && homeProject && homeProject === activeProject && <p role="status" className="text-sm text-[#F2EFE9]/68">{generationSummary}</p>}
              {homeProject && renderProjectClips(homeProject, false, isGenerating && homeProject === activeProject ? generationTotal : null)}

              {/* ── Empty Vault ── */}
              {showSamples && !isGenerating && !isCheckingJob(activeJobPhase) && !homeProject && (
                <section className={`${styles.homeCard} flex flex-col items-center px-4 py-7 text-center sm:py-9`}>
                  <div aria-hidden="true" className="relative mb-4 aspect-[9/16] w-[54px] overflow-hidden rounded-2xl border border-[#F2EFE9]/12 bg-linear-to-b from-[#2B46A4] via-[#172145] to-[#0E0F12] shadow-[0_12px_28px_rgba(0,0,0,0.45)]">
                    <svg viewBox="0 0 54 96" className="absolute inset-0 size-full">
                      <circle cx="37" cy="25" r="9" fill="#E8A849" fillOpacity="0.88" />
                      <path d="M0 49 15 29 35 49 46 38 54 43V96H0Z" fill="#1D2B5E" />
                      <path d="M0 52 21 62 54 43V96H0Z" fill="#111526" />
                      <path d="M7 88H47" stroke="#F2EFE9" strokeOpacity=".28" strokeWidth="2" />
                      <path d="M7 88H25" stroke="#4D74FF" strokeWidth="2" />
                    </svg>
                    <div className="relative mx-auto mt-8 grid size-6 place-items-center rounded-full bg-[#F2EFE9] text-[#0E0F12]">
                      <Play size={12} className="ml-0.5 fill-current" />
                    </div>
                    <span className="relative mt-2 block text-[7px] font-extrabold tracking-tight text-[#F2EFE9]">THE <span className="text-[#E8A849]">MOMENT</span></span>
                  </div>
                  <h2 className="text-base font-semibold tracking-tight text-[#F2EFE9] sm:text-lg">Your clips will show up here</h2>
                  <p className="mt-1 text-sm leading-5 text-[#F2EFE9]/62">Paste a video link or upload footage to create your first set of clips.</p>
                  <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-xs font-medium text-[#F2EFE9]/62">
                    <span>Try a sample:</span>
                    {SAMPLE_VIDEOS.map(({ label, url }) => (
                      <button key={label} type="button" className={styles.chip} aria-label={`Try a sample: ${label}`} onClick={() => heroRef.current?.fillSample(url)}>
                        {label}
                      </button>
                    ))}
                  </div>
                </section>
              )}
          </div>

          {activeTab === "projects" && (
            vaultProject ? (
              <section className="space-y-5">
                <button
                  type="button"
                  onClick={() => setVaultProjectId(null)}
                  className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-[#F2EFE9]/[0.12] bg-[#15171C] px-2.5 py-1.5 text-xs font-medium text-[#F2EFE9]/72 shadow-[0_1px_2px_rgba(0,0,0,0.28)] transition hover:border-[#F2EFE9]/[0.2] hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  <ArrowLeft size={14} aria-hidden="true" />
                  Back to Clip Vault
                </button>
                {vaultProject.clips?.length ? renderProjectClips(vaultProject, true) : (
                  <div className="rounded-xl border border-[#F2EFE9]/[0.09] bg-[#15171C] px-5 py-8">
                    <h2 className="text-lg font-medium text-[#F2EFE9]">{vaultProject.title}</h2>
                    <p className="mt-2 text-sm text-[#F2EFE9]/62">
                      {vaultProject.status === "processing" ? "This project is still generating clips." : "There are no clips in this folder yet."}
                    </p>
                  </div>
                )}
              </section>
            ) : <>
              <ProjectsView
                ownerId={owner}
                projects={folders}
                sourceLinks={sourceLinks}
                onSelectProject={(projectId) => {
                  const chosen = folders.find((p) => p.id === projectId);
                  if (chosen && chosen.status === "processing" && chosen.taskId && (chosen.clips?.length || 0) === 0) {
                    heroRef.current?.closeConfig();
                    setActiveTab("home");
                    router.replace(`/dashboard?taskId=${encodeURIComponent(chosen.taskId)}`);
                    return;
                  }
                  setVaultProjectId(projectId);
                }}
                onRefresh={refreshProjects}
                onNewClip={() => {
                  setActiveTab("home");
                }}
              />
            </>
          )}

          {/* TAB 3: ANALYSE */}
          {activeTab === "analyse" && (
            <AnalyseView cache={calendar} onConnectAccount={() => setActiveTab("socials")} />
          )}

          {/* TAB 4: SOCIAL ACCOUNTS & CROSS-PLATFORM PUBLISHER */}
          {activeTab === "socials" && (
            <SocialAccountsView cache={calendar} onOpenCalendar={() => setActiveTab("calendar")} />
          )}

          {/* TAB 5: BRAND KIT (PRO GATED) */}
          {activeTab === "brand-kit" && (
            <div className="space-y-4 rounded-xl border border-[#F2EFE9]/[0.09] bg-[#15171C] p-10 text-center shadow-[0_16px_42px_rgba(0,0,0,0.4)]">
              <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg border border-[#F2EFE9]/[0.1] bg-[#1D2028] text-[#F2EFE9]/72">
                <Palette className="h-5 w-5" />
              </div>
              <div className="mx-auto max-w-sm space-y-1.5">
                <span className="inline-flex rounded-full border border-[#4D74FF]/30 bg-[#4D74FF]/[0.14] px-2.5 py-0.5 text-[11px] font-semibold text-[#9DB6FF]">
                  Pro Feature
                </span>
                <h2 className="text-base font-bold text-[#F2EFE9]">Brand Kits & Custom Watermarks</h2>
                <p className="text-xs text-[#F2EFE9]/62">
                  Set custom brand fonts, logo stamps, and remove default watermark exports across all generated clips.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsUpgradeModalOpen(true)}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#4D74FF] px-4 py-2 text-xs font-semibold text-[#F2EFE9] shadow-[0_4px_14px_rgba(77,116,255,0.28)] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <Crown className="h-3.5 w-3.5" />
                <span>See Pro Studio pricing</span>
              </button>
            </div>
          )}

          {/* TAB 6: ASSET LIBRARY */}
          {activeTab === "assets" && user && <AssetLibrary key={user.id} owner={user.id} />}

          {/* TAB 7: CALENDAR */}
          {activeTab === "calendar" && (
            <CalendarView
              cache={calendar}
              onOpenSocials={(clip) => {
                if (clip) {
                  setSchedulingClip({ ...clip, thumb: clip.thumb || "", compose: true });
                  if (draftKey) sessionStorage.setItem(draftKey, clip.id);
                } else if (draftKey) {
                  sessionStorage.removeItem(draftKey);
                }
                setActiveTab("socials");
              }}
              pendingClip={schedulingClip}
              onPlacementDone={() => { setSchedulingClip(null); if (draftKey) sessionStorage.removeItem(draftKey); }}
              onClipCopyUpdated={(clipId, copy) => {
                setProjects((prev) => {
                  const next = prev.map((proj) => {
                    if (!(proj.clips || []).some((c) => c.clip_id === clipId)) return proj;
                    const updated = {
                      ...proj,
                      clips: proj.clips.map((c) =>
                        c.clip_id === clipId
                          ? {
                              ...c,
                              description: copy.description || c.description,
                              hashtags: copy.hashtags || c.hashtags,
                              ...(copy.viral_title && (!c.viral_title || c.viral_title.length === 40) ? { viral_title: copy.viral_title } : {}),
                            }
                          : c
                      ),
                    };
                    saveProject(updated, owner);
                    return updated;
                  });
                  return next;
                });
              }}
              availableClips={projects.flatMap((p) =>
                (p.clips || []).filter(c => c.clip_id).map((c, idx) => ({
                  ...clipPostCopy(c),
                  id: c.clip_id!,
                  title: cleanClipTitle(c, idx),
                  videoUrl: getClipCloudUrl(c) || c.download_url || "",
                  thumb: c.thumbnail_url || (c.clip_id ? apiPath(`/thumbnail/${c.clip_id}`) : ""),
                  createdAt: p.createdAt,
                  copyrightCheck: c.copyright_check ?? null,
                }))
              )}
            />
          )}
        </main>
      </div>

      {/* ── MODALS ── */}
      <EditModeModal
        isOpen={isEditModalOpen}
        onClose={() => setIsEditModalOpen(false)}
      />

      <UpgradeModal
        isOpen={isUpgradeModalOpen}
        onClose={() => setIsUpgradeModalOpen(false)}
        onSelectPlan={(planKey) => {
          if (!user) {
            router.push(`/signup?plan=${encodeURIComponent(planKey)}&next=/dashboard`);
            return;
          }
          const checkoutUrl = getPolarCheckoutUrl(planKey, user);
          window.location.href = checkoutUrl;
        }}
      />

      <AuthExportModal
        isOpen={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        clipTitle={pendingDownloadClip?.viral_title}
      />

      {/* ── OpusClip Master Clip Inspector & YouTube Shorts Scheduler ── */}
      <ClipInspectorModal
        clip={inspectedClip?.clip || null}
        index={inspectedClip?.index || 0}
        isOpen={!!inspectedClip}
        onClose={() => setInspectedClip(null)}
        onClaimSaved={() => { void syncVaultProjects(owner).then(setProjects); }}
        onRequestDownload={(c) => handleRequestDownload(c)}
        onOpenEditor={(c) => router.push(`/editor/${encodeURIComponent(c.clip_id)}`)}
      />
    </div>
  );
}

/**
 * 9:16 Vertical Clip Card (OpusClip exact match: clean poster, neon score, schedule & download icons)
 */
function ClipCard({
  clip,
  sourceHref,
  index,
  onSelect,
  onRequestDownload,
  onSchedule,
  onEdit,
  selectionMode = false,
  isSelected = false,
}: {
  clip: Clip;
  sourceHref?: string;
  index: number;
  onSelect: () => void;
  onRequestDownload: () => void;
  onSchedule: () => void;
  onEdit?: () => void;
  selectionMode?: boolean;
  isSelected?: boolean;
}) {
  // `score` is a legacy clip field that older vault rows still carry.
  const legacyScore = (clip as Clip & { score?: unknown }).score;
  const score =
    typeof clip.hook_score === "number" && clip.hook_score > 0
      ? clip.hook_score
      : typeof clip.story_score === "number" && clip.story_score > 0
      ? clip.story_score
      : typeof legacyScore === "number" && legacyScore > 0
      ? legacyScore
      : null;
  const durationSec = clip.duration_s || 0;
  const mins = Math.floor(durationSec / 60);
  const secs = Math.floor(durationSec % 60).toString().padStart(2, "0");

  const title = cleanClipTitle(clip, index);
  const actions: Array<{
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    run: () => void;
  }> = [
    ...(clip.clip_id ? [{ label: "Schedule clip", icon: Calendar, run: onSchedule }] : []),
    { label: "Download clip", icon: Download, run: onRequestDownload },
    ...(onEdit ? [{ label: "Edit clip", icon: Pencil, run: onEdit }] : []),
  ];

  return (
    <article
      data-clip-card={clip.clip_id || `clip-${index}`}
      className={`relative min-w-0 rounded-2xl border p-2 transition-colors sm:p-3 has-[details[open]]:z-40 ${
        isSelected
          ? "border-[#4D74FF] bg-[#4D74FF]/[0.12]"
          : "border-transparent hover:border-[#F2EFE9]/[0.1] hover:bg-[#15171C]/90 focus-within:border-[#F2EFE9]/[0.1] focus-within:bg-[#15171C]/90"
      }`}
    >
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selectionMode ? isSelected : undefined}
        aria-label={selectionMode ? `${isSelected ? "Deselect" : "Select"} ${title}` : `Preview ${title}`}
        className={`group relative block aspect-[2/3] w-full cursor-pointer overflow-hidden rounded-xl bg-[#1D2028] text-[#F2EFE9]/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
          isSelected ? "ring-2 ring-[#4D74FF] ring-offset-2 ring-offset-[#0E0F12]" : ""
        }`}
      >
        <div className="absolute inset-0 flex items-center justify-center">
          <Video className="h-8 w-8" aria-hidden="true" />
        </div>
        <ClipThumbnail
          clip={clip}
          alt=""
          className="relative h-full w-full object-cover transition-transform duration-300 motion-safe:group-hover:scale-[1.03]"
        />
        {selectionMode ? (
          <span
            aria-hidden="true"
            className={`absolute top-2.5 right-2.5 grid h-6 w-6 place-items-center rounded-full border-2 text-xs font-bold shadow-sm transition ${
              isSelected
                ? "border-[#4D74FF] bg-[#4D74FF] text-[#F2EFE9]"
                : "border-[#F2EFE9]/75 bg-black/50 text-transparent"
            }`}
          >
            ✓
          </span>
        ) : (
          <span className="absolute inset-0 grid place-items-center bg-black/30 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden="true">
            <span className="grid h-11 w-11 place-items-center rounded-full bg-[#F2EFE9] text-[#0E0F12] shadow-lg">
              <Play className="ml-0.5 h-4 w-4 fill-current" />
            </span>
          </span>
        )}
        <span className="absolute right-2 bottom-2 rounded border border-[#F2EFE9]/10 bg-[#0E0F12]/85 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[#F2EFE9]">
          {durationSec > 0 ? `${mins}:${secs}` : "—"}
        </span>
      </button>

      <div className="mt-2 flex items-start justify-between gap-1">
        <h3 className="min-w-0 text-sm font-semibold leading-snug text-[#F2EFE9] sm:text-base" title={title}>
          <span className="line-clamp-2">{title}</span>
        </h3>
        <details
          className="relative shrink-0 open:z-40"
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape" && event.currentTarget.open) {
              event.stopPropagation();
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary")?.focus();
            }
          }}
        >
          <summary
            aria-label={`Actions for ${title}`}
            className="grid h-8 w-8 cursor-pointer list-none place-items-center rounded-lg text-[#F2EFE9]/55 transition-colors hover:bg-[#F2EFE9]/[0.08] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] [&::-webkit-details-marker]:hidden"
          >
            <EllipsisVertical className="h-5 w-5" aria-hidden="true" />
          </summary>
          <div className="absolute top-full right-0 z-40 mt-1 w-44 max-w-[calc(100vw-2rem)] rounded-xl border border-[#F2EFE9]/[0.12] bg-[#1D2028] p-1 shadow-[0_18px_48px_rgba(0,0,0,0.58)]">
            {actions.map(({ label, icon: Icon, run }) => (
              <button
                key={label}
                type="button"
                onClick={(event) => {
                  const menu = event.currentTarget.closest("details");
                  if (menu) {
                    menu.open = false;
                    menu.querySelector("summary")?.focus();
                  }
                  run();
                }}
                className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[#F2EFE9]/82 transition-colors hover:bg-[#F2EFE9]/[0.07] hover:text-[#F2EFE9] focus-visible:bg-[#F2EFE9]/[0.07] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
              </button>
            ))}
          </div>
        </details>
      </div>
      <div className="mt-1 text-xs font-medium text-[#F2EFE9]/58">Clip score <span className="font-semibold tabular-nums text-[#7A9BFF]">{score ?? "—"}</span></div>
      <VaultSourceLink href={sourceHref} elevated={false} />
      {clip.copyright_check && (
        <button type="button" onClick={onSelect}
          className={`mt-1 cursor-pointer text-left text-xs font-semibold underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${clip.copyright_check.hold || clip.copyright_check.reported ? "text-[#E8A849]" : "text-[#7A9BFF]"}`}>
          {clip.copyright_check.reported ? "Copyright claim reported" : clip.copyright_check.hold ? "Review rights · Auto-upload held" : "Copyright check · Lower risk"}
        </button>
      )}
    </article>
  );
}

class DashboardErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; error: Error | null }
> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.warn("Studio caught error:", error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen flex-col items-center justify-center bg-[#0E0F12] p-6 text-center font-sans text-[#F2EFE9]">
          <div className="max-w-md space-y-4 rounded-2xl border border-[#F2EFE9]/[0.1] bg-[#15171C] p-8 shadow-[0_20px_54px_rgba(0,0,0,0.55)]">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-[#E8A849]/30 bg-[#1D2028] text-[#E8A849]">
              <AlertCircle className="h-6 w-6" />
            </div>
            <h1 className="text-lg font-bold text-[#F2EFE9]">Studio Session Recovered</h1>
            <p className="text-xs leading-relaxed text-[#F2EFE9]/62">
              A temporary browser state occurred. Click below to refresh your workspace.
            </p>
            <div className="flex flex-col gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  this.setState({ hasError: false, error: null });
                  window.location.reload();
                }}
                className="w-full cursor-pointer rounded-lg bg-[#4D74FF] px-4 py-2.5 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                Reload Studio
              </button>
              <button
                type="button"
                onClick={() => {
                  clearAllStoredProjects();
                  this.setState({ hasError: false, error: null });
                  window.location.href = "/dashboard";
                }}
                className="w-full cursor-pointer rounded-lg border border-[#F2EFE9]/[0.12] bg-[#1D2028] px-4 py-2 text-xs font-medium text-[#F2EFE9]/72 transition hover:border-[#F2EFE9]/[0.2] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                Reset Studio Cache
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function DashboardEntry() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    if (loading || user) return;
    const query = searchParams.toString();
    const next = query ? `/dashboard?${query}` : "/dashboard";
    router.replace(`${authPageHref("/login", next)}&auth_error=session`);
  }, [loading, user, router, searchParams]);

  return user ? <DashboardContent key={user.id} /> : <DashboardLoading />;
}

export default function DashboardPage() {
  return (
    <DashboardErrorBoundary>
      <Suspense fallback={<DashboardLoading />}>
        <DashboardEntry />
      </Suspense>
    </DashboardErrorBoundary>
  );
}
