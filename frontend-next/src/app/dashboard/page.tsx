"use client";

/**
 * /dashboard — RelatiV Creative Studio Master Dashboard
 * Design standard: warm light studio surface (cream base, white cards, cobalt accent),
 * crisp edges (rounded-lg / rounded-xl), zero cheesy grids, zero double navbar.
 */

import React, { Suspense, useState, useEffect, useRef, Component, type ErrorInfo, type ReactNode } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  Download,
  Copy,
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
import YouTubePublishDialog from "@/components/dashboard/YouTubePublishDialog";
import {
  armStudioUpload,
  finishStudioUpload,
  type StudioYouTubeUploadCandidate,
} from "@/lib/studioAutoUpload";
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
} from "@/lib/api";
import { canRetryTaskStatus } from "@/lib/task-status";
import { cleanClipTitle, clipPostCopy } from "@/lib/clipPostCopy";
import { getDirectMediaUrl } from "@/lib/directMedia";
import { estimateInitialGenerationSeconds } from "@/lib/timeEstimate";
import {
  getStoredProjects,
  groupFolders,
  saveProject,
  createNewProject,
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
import type { Clip } from "@/types";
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
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [pendingDownloadClip, setPendingDownloadClip] = useState<Clip | null>(null);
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
  const [uploadNotice, setUploadNotice] = useState("");
  const [pendingYouTubeConfirms, setPendingYouTubeConfirms] = useState<StudioYouTubeUploadCandidate[]>([]);
  const [isCancelling, setIsCancelling] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(taskIdParam || null);
  const [generationSummary, setGenerationSummary] = useState<string | null>(null);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [generationTotal, setGenerationTotal] = useState<number | null>(null);
  const [processingThumbnailUrl, setProcessingThumbnailUrl] = useState<string | null>(null);
  const [estimatedRemainingSec, setEstimatedRemainingSec] = useState<number | null>(null);
  const [estimatedTotalSec, setEstimatedTotalSec] = useState<number | null>(null);

  useEffect(() => {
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
    if (!owner) {
      setProjects([]);
      setHomeBatch(null);
      setShowSamples(false);
      return;
    }
    let active = true;
    const stored = getStoredProjects(owner);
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
      setActiveProjectId(existing.id);
      try {
        if (activeJobKey && savedJob?.taskId === restoredTaskId) {
          window.localStorage.removeItem(activeJobKey);
        }
      } catch {}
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

    const newProj = existing || createNewProject(sourceName, restoredTaskId, folderTaskId, owner);
    if ((initialThumb && !existing?.sourceThumbnailUrl) || (initialYtId && !existing?.sourceVideoId)) {
      updateProjectSource(newProj.id, existing?.title || sourceName, initialThumb, initialYtId, owner);
    }
    if (initialThumb) setProcessingThumbnailUrl(initialThumb);
    setGenerationTotal(requestedCountForEstimate);
    setEstimatedTotalSec(initialEstimate);
    setEstimatedRemainingSec(initialEstimate);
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
    setIsGenerating(true);
    setElapsedSec(0);
    setGenerationProgress(20);

    let isMounted = true;
    let pollInterval: NodeJS.Timeout | null = null;

    const startPolling = (tid: string) => {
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
      let polling = false;
      const pollOnce = async () => {
        if (!isMounted || polling) return;
        polling = true;
        try {
          const status = await checkProcessingStatus(tid);
          if (!isMounted) return;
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
          if (typeof status.time_elapsed_seconds === "number" && status.time_elapsed_seconds >= 0) {
            setElapsedSec(status.time_elapsed_seconds);
          }
          if (typeof status.time_estimate_seconds === "number" && status.time_estimate_seconds > 0) {
            setEstimatedRemainingSec(status.time_estimate_seconds);
          }
          if (typeof status.time_estimate_total_seconds === "number" && status.time_estimate_total_seconds > 0) {
            setEstimatedTotalSec(status.time_estimate_total_seconds);
          }

          if (status.status === "complete" && status.clips && status.clips.length > 0) {
            if (pollInterval) clearInterval(pollInterval);
            setIsGenerating(false);
            setGenerationError(null);
            setGenerationSummary(status.honest_message || `${(status.clips ?? []).length} of ${status.clips_requested ?? requestedCountForEstimate} requested clips ready`);
            setGenerationProgress(100);
            if (owner) {
              void finishStudioUpload(
                owner,
                tid,
                status.clips.map((c) => c.clip_id || ""),
                setUploadNotice,
                (items) => setPendingYouTubeConfirms((prev) => [...prev, ...items]),
              );
            }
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
            if (pollInterval) clearInterval(pollInterval);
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
            if (pollInterval) clearInterval(pollInterval);
            setIsGenerating(false);
            setGenerationError(status.error || (status.status === "complete"
              ? "No clips were produced. Please retry or try a different video."
              : "Generation could not be completed."));
            updateProjectStatus(newProj.id, "failed", [], 0, owner);
            setProjects(getStoredProjects(owner));
            if (activeJobKey) {
              try { window.localStorage.removeItem(activeJobKey); } catch {}
            }
            router.replace("/dashboard");
          } else {
            const raw =
              typeof status.progress === "number"
                ? status.progress > 1
                  ? status.progress
                  : status.progress * 100
                : 25;
            const progress = Math.min(95, Math.max(15, raw));
            setGenerationProgress(progress);
            if (status.clips?.length) {
              updateProjectStatus(newProj.id, "processing", status.clips, progress, owner);
              setProjects(getStoredProjects(owner));
            }
            setGenerationSummary(`${status.clips_ready ?? status.clips?.length ?? 0} of ${status.clips_requested ?? status.clips_total ?? requestedCountForEstimate} requested clips ready`);
            if (status.step_name || status.current_step) {
              setCurrentStepName(status.step_name || status.current_step || "Analyzing video stream...");
            }
          }
        } catch (err) {
          if (!isMounted) return;
          if (canRetryTaskStatus(err)) {
            setCurrentStepName("Reconnecting to your job… Processing may still be running.");
          } else {
            if (pollInterval) clearInterval(pollInterval);
            setIsGenerating(false);
            setGenerationError(
              err instanceof Error ? err.message : "Could not retrieve job status. Please try again."
            );
            updateProjectStatus(newProj.id, "failed", [], 0, owner);
            setProjects(getStoredProjects(owner));
          }
        } finally {
          polling = false;
        }
      };
      void pollOnce();
      pollInterval = setInterval(() => void pollOnce(), 2500);
    };

    if (restoredTaskId) {
      startPolling(restoredTaskId);
    } else if (urlParam) {
      let captionStyle: Record<string, unknown> | undefined;
      try { captionStyle = captionStyleParam ? JSON.parse(captionStyleParam) : undefined; } catch { captionStyle = undefined; }
      void (async () => {
        try {
          // On page reload with ?url=..., check if this job is already running
          // on the backend instead of submitting a duplicate job that hits the
          // plan's active-task concurrency limit.
          const live = await getActiveProcessingTasks();
          if (!isMounted) return;
          if (live.active && live.tasks.length > 0 && !aspectRatio && !parsedClipCount && !copyrightCheck) {
            startPolling(live.tasks[0].task_id);
            return;
          }
          const enableEditing = enableEditingParam === "0" || enableEditingParam === "false" ? false : true;
          const init = await submitYouTubeUrl(urlParam, {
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
          });
          if (!isMounted) return;
          if (init.taskId) {
            if (owner) armStudioUpload(owner, init.taskId, copyrightCheck);
            startPolling(init.taskId);
          } else {
            setTimeout(() => {
              if (!isMounted) return;
              setIsGenerating(false);
              setGenerationError("Backend did not return a task ID. Check backend logs.");
              updateProjectStatus(newProj.id, "failed", [], 0, owner);
              setProjects(getStoredProjects(owner));
            }, 1000);
          }
        } catch (err: unknown) {
          if (!isMounted) return;
          const msg = err instanceof Error ? err.message : "Service offline";
          if (!aspectRatio && !parsedClipCount && !copyrightCheck && msg.toLowerCase().includes("active processing task")) {
            const live = await getActiveProcessingTasks();
            if (!isMounted) return;
            if (live.active && live.tasks.length > 0) {
              startPolling(live.tasks[0].task_id);
              return;
            }
          }
          setIsGenerating(false);
          setGenerationError(msg);
          updateProjectStatus(newProj.id, "failed", [], 0, owner);
          setProjects(getStoredProjects(owner));
        }
      })();
    }

    return () => {
      isMounted = false;
      if (pollInterval) clearInterval(pollInterval);
    };
  }, [owner, homeKey, activeJobKey, clearHome, router, tabParam, taskIdParam, urlParam, captionStyleParam, tailBufferParam, thumbnailOutroParam, clipCountParam, copyrightCheck, enableEditingParam, aspectRatio, folderTaskId, startParam, endParam, percent, assetParam, selectionKey]);

  // Elapsed timer only — progress and the ETA come from the
  // backend so the UI never races ahead of the real pipeline.
  useEffect(() => {
    if (!isGenerating) return;
    const interval = setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [isGenerating]);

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
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#141519]/10 pb-4">
        <div>
          <h2 className="text-base sm:text-lg font-semibold text-[#141519]">
            {project.title && project.title !== "My Clips Project"
              ? formatProjectTitle(project.title)
              : "Give me highlight compilations of all the exciting moments in this video"}{" "}
            <span className="text-[#666E7D] font-normal">({readyCount}{totalCount > readyCount ? ` / ${totalCount}` : ""})</span>
          </h2>
          <span suppressHydrationWarning className="text-xs text-[#666E7D] mt-0.5 block">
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
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[#141519]/12 bg-white text-[#4B5260] hover:text-[#141519] transition cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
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
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-[#2546D8] text-white shadow-[0_1px_2px_rgba(37,70,216,0.25)] transition hover:bg-[#1E3BB8] disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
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
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[#141519]/12 bg-white text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] transition hover:border-[#2546D8]/40 hover:bg-[#F5F7FF] cursor-pointer"
            >
              <Share2 className="w-3.5 h-3.5" />
              <span>Publish to Socials</span>
            </button>
          )}

          <button
            onClick={() => {
              if (project.clips?.[0]) handleRequestDownload(project.clips[0]);
            }}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] transition cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download All</span>
          </button>
        </div>
      </div>

      {publishSelectProjectId === project.id && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-[#2546D8]/25 bg-[#EEF1FD] px-3.5 py-2 text-xs text-[#2546D8]">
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
  const canEditActiveJob = Boolean(
    isGenerating &&
      resolvedActiveTaskId &&
      (activeProject?.clips?.length ?? 0) === 0 &&
      generationProgress < 70,
  );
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
      setGenerationError(err instanceof Error ? err.message : "Could not cancel generation.");
    } finally {
      setIsCancelling(false);
    }
  };

  const handleUpdateActiveConfig = async (config: import("@/components/dashboard/PreGenConfigModal").RecipeConfig) => {
    if (!resolvedActiveTaskId) return;
    setGenerationError(null);
    try {
      const res = await updateActiveTaskOptions(resolvedActiveTaskId, {
        caption_style: config.captionStyle as unknown as Record<string, unknown>,
        caption_font: config.captionStyle?.preset,
        aspect_ratio: config.aspectRatio,
        tail_buffer_seconds: config.includeNaturalTail ? 5 : 0,
        thumbnail_outro_seconds: config.includeThumbnailOutro ? 4 : 0,
        niche: config.template,
        enable_motion_graphics: config.enableMotionGraphics,
        enable_auto_sfx: config.enableAutoSfx,
      });
      setJobNotice(res.message);
    } catch (err) {
      setGenerationError(err instanceof Error ? err.message : "Could not update generation settings.");
    }
  };

  if (!mounted) {
    return (
      <div className="flex min-h-screen bg-[#F6F3EC] text-[#141519] items-center justify-center font-sans">
        <DashboardLoading />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen text-[#141519] selection:bg-[#2546D8] selection:text-white font-sans">
      {/* ── Studio Sidebar (Flush to top, sharp edges) ── */}
      <StudioSidebar
        activeTab={activeTab}
        onSelectTab={(t) => setActiveTab(t)}
      />

      {/* ── Main Studio Stage ── */}
      <div className="flex-1 flex flex-col min-w-0 overflow-y-auto">
        {/* Top Header & Upgrade Banner */}
        <StudioHeader onOpenUpgrade={() => setIsUpgradeModalOpen(true)} />

        {/* Content Pane */}
        <main className="flex-1 w-full min-w-0 max-w-[1480px] mx-auto p-5 pb-24 sm:p-8 sm:pb-24 lg:pb-10 xl:px-12 xl:py-10 space-y-8">
          {paymentSucceeded && (
            <div role="status" className="mx-auto flex max-w-5xl items-center gap-3 rounded-xl border border-emerald-600/25 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              <div><span className="font-semibold">Checkout complete.</span> Your balance updates once RelatiV receives the payment confirmation.</div>
            </div>
          )}
          {uploadNotice && (
            <p role="status" className="mx-auto max-w-[1120px] rounded-lg border border-black/10 bg-white px-4 py-3 text-sm">
              {uploadNotice}
            </p>
          )}
          {jobNotice && (
            <div role="status" className="mx-auto flex max-w-[1120px] items-center justify-between gap-3 rounded-xl border border-[#2546D8]/20 bg-[#EEF1FD]/70 px-4 py-3 text-xs font-medium text-[#141519]">
              <span>{jobNotice}</span>
              <button
                type="button"
                onClick={() => setJobNotice(null)}
                className="shrink-0 cursor-pointer rounded-md px-2 py-1 text-xs font-semibold text-[#2546D8] hover:bg-white/70"
              >
                Dismiss
              </button>
            </div>
          )}
          {/* TAB 1: HOME STUDIO */}
          {activeTab === "home" && (
            <div className="mx-auto max-w-[1120px] space-y-6 sm:space-y-7">
              <h1 className={`${styles.headline} text-balance text-center text-[clamp(1.8rem,3vw,2.5rem)] font-semibold leading-tight tracking-[-0.045em] text-[#141519]`}>Make a clip from any long video.</h1>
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
                onUpdateActiveConfig={(config) => void handleUpdateActiveConfig(config)}
                onStartProcess={(tid) => {
                  if (owner) armStudioUpload(owner, tid);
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
              />

              {/* ── ACTIVE GENERATION / WAITING STATE (Only when actively processing and project is not ready) ── */}
              {isGenerating && (!activeProject || (activeProject.status !== "ready" && (activeProject.clips?.length || 0) === 0)) && (
                <div className="rounded-2xl border border-[#141519]/10 bg-white p-4 sm:p-6 shadow-[0_16px_42px_rgba(20,21,25,0.07)]">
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
                    estimatedRemainingSeconds={estimatedRemainingSec}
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
              {!isGenerating && projects.some((p) => p.status === "processing") && (
                <div className="space-y-2.5">
                  {projects.filter((p) => p.status === "processing").map((proj) => (
                    <div
                      key={proj.id}
                      className="flex items-center justify-between gap-4 rounded-xl border border-[#2546D8]/20 bg-white px-4 py-3 shadow-[0_6px_20px_rgba(20,21,25,0.05)]"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        {proj.sourceThumbnailUrl ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={proj.sourceThumbnailUrl}
                            alt=""
                            className="h-12 w-20 shrink-0 rounded-lg object-cover bg-[#EDE8DD]"
                          />
                        ) : (
                          <span className="grid h-12 w-20 shrink-0 place-items-center rounded-lg bg-[#EEF1FD] text-[#2546D8]">
                            <Video className="h-5 w-5" />
                          </span>
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#EEF1FD] px-2 py-0.5 text-[11px] font-semibold text-[#2546D8]">
                              <span className="h-1.5 w-1.5 rounded-full bg-[#2546D8] animate-pulse" />
                              Processing
                            </span>
                            {typeof proj.progress === "number" && proj.progress > 0 && (
                              <span className="text-xs font-medium text-[#666E7D] tabular-nums">
                                {Math.min(99, Math.round(proj.progress))}%
                              </span>
                            )}
                          </div>
                          <p className="mt-1 truncate text-sm font-semibold text-[#141519]">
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
                            className="rounded-lg border border-rose-600/25 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 transition cursor-pointer disabled:opacity-50"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => router.replace(`/dashboard?taskId=${encodeURIComponent(proj.taskId!)}`)}
                            className="rounded-lg bg-[#141519] px-3.5 py-2 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] transition cursor-pointer"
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
                <div className="p-3.5 rounded-lg bg-rose-50 border border-rose-600/20 flex items-center justify-between gap-3 text-xs font-medium text-rose-800">
                  <div className="flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                    <span>{generationError}</span>
                  </div>
                  <button
                    onClick={() => setGenerationError(null)}
                    className="text-xs font-semibold text-rose-800 hover:text-rose-950 underline cursor-pointer"
                  >
                    Dismiss
                  </button>
                </div>
              )}

              {generationSummary && homeProject && homeProject === activeProject && <p role="status" className="text-sm text-[#4B5260]">{generationSummary}</p>}
              {homeProject && renderProjectClips(homeProject, false, isGenerating && homeProject === activeProject ? generationTotal : null)}

              {/* ── Empty Vault ── */}
              {showSamples && !isGenerating && !homeProject && (
                <section className={`${styles.homeCard} flex flex-col items-center px-4 py-7 text-center sm:py-9`}>
                  <div aria-hidden="true" className="relative mb-4 aspect-[9/16] w-[54px] overflow-hidden rounded-2xl bg-linear-to-b from-[#9AB8FF] via-[#7566C2] to-[#202355] shadow-md">
                    <svg viewBox="0 0 54 96" className="absolute inset-0 size-full">
                      <circle cx="37" cy="25" r="10" fill="#FFE4B8" />
                      <path d="M0 49 15 29 35 49 46 38 54 43V96H0Z" fill="#484AA1" />
                      <path d="M0 52 21 62 54 43V96H0Z" fill="#202355" />
                      <path d="M7 88H47" stroke="white" strokeOpacity=".35" strokeWidth="2" />
                      <path d="M7 88H24" stroke="white" strokeWidth="2" />
                    </svg>
                    <div className="relative mx-auto mt-8 grid size-6 place-items-center rounded-full bg-white text-accent">
                      <Play size={12} className="ml-0.5 fill-current" />
                    </div>
                    <span className="relative mt-2 block text-[7px] font-extrabold tracking-tight text-white">THE <span className="text-[#FFE4B8]">MOMENT</span></span>
                  </div>
                  <h2 className="text-base font-semibold tracking-tight text-[#141519] sm:text-lg">Your clips will show up here</h2>
                  <p className="mt-1 text-sm leading-5 text-text-secondary">Paste a video link or upload footage to create your first set of clips.</p>
                  <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-xs font-medium text-text-secondary">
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
          )}

          {activeTab === "projects" && (
            vaultProject ? (
              <section className="space-y-5">
                <button
                  type="button"
                  onClick={() => setVaultProjectId(null)}
                  className="inline-flex items-center gap-2 rounded-lg border border-[#141519]/12 bg-white px-2.5 py-1.5 text-xs font-medium text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] transition hover:bg-[#FAF8F3] hover:text-[#141519]"
                >
                  <ArrowLeft size={14} aria-hidden="true" />
                  Back to Clip Vault
                </button>
                {vaultProject.clips?.length ? renderProjectClips(vaultProject, true) : (
                  <div className="rounded-xl border border-[#141519]/10 bg-white px-5 py-8">
                    <h2 className="text-lg font-medium">{vaultProject.title}</h2>
                    <p className="mt-2 text-sm text-[#666E7D]">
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
            <div className="rounded-xl border border-[#141519]/10 bg-white p-10 text-center space-y-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <div className="w-10 h-10 rounded-lg bg-[#FAF8F3] border border-[#141519]/10 text-[#4B5260] flex items-center justify-center mx-auto">
                <Palette className="w-5 h-5" />
              </div>
              <div className="max-w-sm mx-auto space-y-1.5">
                <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-600/25">
                  👑 Pro Feature
                </span>
                <h2 className="text-base font-bold text-[#141519]">Brand Kits & Custom Watermarks</h2>
                <p className="text-xs text-[#666E7D]">
                  Set custom brand fonts, logo stamps, and remove default watermark exports across all generated clips.
                </p>
              </div>
              <button
                onClick={() => setIsUpgradeModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#141519] text-[#FAF8F3] font-semibold text-xs hover:bg-[#2546D8] transition cursor-pointer"
              >
                <Crown className="w-3.5 h-3.5" />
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

      {pendingYouTubeConfirms[0] && (
        <YouTubePublishDialog
          key={pendingYouTubeConfirms[0].clipId}
          clip={{
            id: pendingYouTubeConfirms[0].clipId,
            title: pendingYouTubeConfirms[0].title,
            videoUrl: pendingYouTubeConfirms[0].videoUrl,
            description: pendingYouTubeConfirms[0].description,
            hashtags: pendingYouTubeConfirms[0].hashtags,
            thumb: pendingYouTubeConfirms[0].thumb,
          }}
          channel={pendingYouTubeConfirms[0].channel}
          initialVisibility={pendingYouTubeConfirms[0].visibility}
          onClose={() => setPendingYouTubeConfirms((prev) => prev.slice(1))}
          onQueued={(post) => {
            calendar.updatePosts((posts) => [post, ...posts.filter((item) => item.id !== post.id)]);
          }}
        />
      )}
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
  const score =
    typeof clip.hook_score === "number" && clip.hook_score > 0
      ? clip.hook_score
      : typeof clip.story_score === "number" && clip.story_score > 0
      ? clip.story_score
      : typeof (clip as any).score === "number" && (clip as any).score > 0
      ? (clip as any).score
      : Math.max(72, 91 - index * 5);
  const durationSec = clip.duration_s || 60;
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
          ? "border-[#2546D8] bg-[#F5F7FF]"
          : "border-transparent hover:border-[#141519]/10 hover:bg-white/70 focus-within:border-[#141519]/10 focus-within:bg-white/70"
      }`}
    >
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selectionMode ? isSelected : undefined}
        aria-label={selectionMode ? `${isSelected ? "Deselect" : "Select"} ${title}` : `Preview ${title}`}
        className={`group relative block aspect-[2/3] w-full cursor-pointer overflow-hidden rounded-xl bg-[#EDE8DD] text-[#8A919E] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] ${
          isSelected ? "ring-2 ring-[#2546D8] ring-offset-2 ring-offset-[#F5F7FF]" : ""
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
                ? "border-[#2546D8] bg-[#2546D8] text-white"
                : "border-white bg-black/35 text-transparent"
            }`}
          >
            ✓
          </span>
        ) : (
          <span className="absolute inset-0 grid place-items-center bg-black/25 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden="true">
            <span className="grid h-11 w-11 place-items-center rounded-full bg-white text-black">
              <Play className="ml-0.5 h-4 w-4 fill-current" />
            </span>
          </span>
        )}
        <span className="absolute bottom-2 right-2 rounded bg-black/80 px-1.5 py-0.5 font-mono text-[10px] text-white">
          {mins}:{secs}
        </span>
      </button>

      <div className="mt-2 flex items-start justify-between gap-1">
        <h3 className="min-w-0 text-sm font-semibold leading-snug text-[#141519] sm:text-base" title={title}>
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
            className="grid h-8 w-8 cursor-pointer list-none place-items-center rounded-lg text-[#4B5260] hover:bg-[#141519]/[0.06] hover:text-[#141519] [&::-webkit-details-marker]:hidden"
          >
            <EllipsisVertical className="h-5 w-5" aria-hidden="true" />
          </summary>
          <div className="absolute right-0 top-full z-40 mt-1 w-44 max-w-[calc(100vw-2rem)] rounded-xl border border-[#141519]/12 bg-white p-1 shadow-[0_14px_38px_rgba(20,21,25,0.14)]">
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
                className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[#323741] hover:bg-[#F6F3EC] focus-visible:bg-[#F6F3EC]"
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
              </button>
            ))}
          </div>
        </details>
      </div>
      <div className="mt-1 text-xs font-medium text-[#666E7D]">Clip score <span className="font-semibold text-[#B45309]">{score}</span></div>
      <VaultSourceLink href={sourceHref} elevated={false} />
      {clip.copyright_check && (
        <button type="button" onClick={onSelect}
          className={`mt-1 text-left text-xs font-semibold underline-offset-2 hover:underline ${clip.copyright_check.hold || clip.copyright_check.reported ? "text-amber-800" : "text-[#2546D8]"}`}>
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
        <div className="min-h-screen bg-[#F6F3EC] flex flex-col items-center justify-center p-6 text-center text-[#141519] font-sans">
          <div className="max-w-md space-y-4 rounded-2xl border border-[#141519]/10 bg-white p-8 shadow-[0_16px_42px_rgba(20,21,25,0.08)]">
            <div className="w-12 h-12 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 text-[#B45309] flex items-center justify-center mx-auto">
              <AlertCircle className="w-6 h-6" />
            </div>
            <h1 className="text-lg font-bold text-[#141519]">Studio Session Recovered</h1>
            <p className="text-xs text-[#666E7D] leading-relaxed">
              A temporary browser state occurred. Click below to refresh your workspace.
            </p>
            <div className="pt-2 flex flex-col gap-2">
              <button
                onClick={() => {
                  this.setState({ hasError: false, error: null });
                  window.location.reload();
                }}
                className="w-full py-2.5 px-4 rounded-lg bg-[#141519] text-[#FAF8F3] font-semibold text-xs hover:bg-[#2546D8] transition cursor-pointer"
              >
                Reload Studio
              </button>
              <button
                onClick={() => {
                  clearAllStoredProjects();
                  this.setState({ hasError: false, error: null });
                  window.location.href = "/dashboard";
                }}
                className="w-full py-2 px-4 rounded-lg bg-white border border-[#141519]/12 text-[#4B5260] hover:text-[#141519] font-medium text-xs transition cursor-pointer"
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
