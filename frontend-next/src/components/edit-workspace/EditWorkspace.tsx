"use client";
/* eslint-disable @next/next/no-img-element */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { modes } from "@/app/edit/playground/plan";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Bell,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  Film,
  FolderOpen,
  Home,
  Loader2,
  Menu,
  Music,
  Plus,
  Search,
  Send,
  Sparkles,
  Upload,
  Video,
  X,
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import { COPIED_FORMAT_STORAGE_PREFIX } from "@/components/CopyFormatModal";
import { useAuth } from "@/lib/AuthContext";
import {
  accessAssets,
  listAssets,
  maxFileSize,
  type Asset,
} from "@/lib/assetLibrary";
import {
  analyzeReferenceFormat,
  checkProcessingStatus,
  fetchCredits,
  getActiveProcessingTasks,
  getFormatTaskStatus,
  submitLocalVideo,
  submitYouTubeUrl,
  uploadClipAssets,
  uploadVideoFile,
  type EditSubmissionBrief,
} from "@/lib/api";
import { createEditBrief, fetchEditAccess, fetchEditBriefs } from "@/lib/edit-api";
import {
  buildBrief,
  buildBrollBriefItems,
  isScenePhoto,
  photoKeywords,
  MAX_BROLL_CLIPS,
  loadLocalBriefs,
  mergeBriefs,
  relativeTime,
  saveLocalBrief,
  tierLabel,
  updateLocalBrief,
  type EditAccess,
  type EditBrief,
  type EditEffort,
  type EditTier,
} from "@/lib/edit-brief";
import type { StoredProject } from "@/lib/projectStorage";
import type { Clip, FormatBlueprint, TaskStatus } from "@/types";
import {
  fetchScheduledPosts,
  fetchSocialAccounts,
  fetchSocialAnalytics,
  type AnalyticsResponse,
  type ConnectedAccount,
  type ScheduledPost,
} from "@/lib/socials";
import { CreativeControls } from "./CreativeControls";
import { defaults, savedProfile } from "@/lib/creative-profile";
import ActiveJobClipCard from "./ActiveJobClipCard";
import Studio from "@/app/edit/studio/Studio";
import RivStudio from "@/app/edit/RivStudio";
import {
  type BrollAttachment,
  type ReferenceAttachment,
  type SourceAttachment,
} from "./EditComposer";
import styles from "./edit-workspace.module.css";

type WorkspaceTab = {
  id: string;
  kind: "home" | "publish" | "brief";
  title: string;
  briefId?: string;
};

type MediaBin = "all" | "assets" | "refs";

interface MediaTileItem {
  id: string;
  name: string;
  bin: Exclude<MediaBin, "all">;
  thumbUrl?: string;
  duration?: string;
  kind: "asset" | "ref";
  file?: File;
  url?: string;
}

function greetingForHour(hour: number): string {
  if (hour < 12) return "Morning";
  if (hour < 18) return "Afternoon";
  return "Evening";
}

function firstNameOf(name?: string | null, email?: string | null): string {
  const clean = (name || "").trim();
  if (clean) return clean.split(/\s+/)[0];
  const local = (email || "").split("@")[0];
  return local ? local.charAt(0).toUpperCase() + local.slice(1) : "Creator";
}

function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toLocaleString();
}

interface ActiveEditJob {
  taskId: string;
  briefId?: string;
  label: string;
  status: TaskStatus;
  progress: number;
  step: string;
  clips: Clip[];
  error?: string | null;
}

const ACTIVE_TASK_KEY_PREFIX = "relativ:edit-take-v1:";

function saveEditorHandoff(
  clipId: string,
  brief: { prompt: string; tier: EditTier; effort: EditEffort; referenceLabel?: string | null } | null,
  blueprint?: FormatBlueprint | null,
) {
  if (typeof window === "undefined") return;
  try {
    if (brief) {
      window.sessionStorage.setItem(`relativ:edit-brief:${clipId}`, JSON.stringify(brief));
    }
    if (blueprint) {
      window.sessionStorage.setItem(
        `${COPIED_FORMAT_STORAGE_PREFIX}${clipId}`,
        JSON.stringify({
          style: blueprint.recommended_style,
          styleOverrides: blueprint.style_overrides,
        }),
      );
    }
  } catch {
    /* sessionStorage unavailable */
  }
}

export default function EditWorkspace({ draft, interactive = false, playground = false, loq = false }: { draft?: import("@/lib/editor-flight").EditDraft; interactive?: boolean; playground?: boolean; loq?: boolean }) {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();

  const [skill, setSkill] = useState<NonNullable<EditSubmissionBrief["skill"]> | "">("");
  const [revisions, setRevisions] = useState(false);
  const [creative, setCreative] = useState(defaults);
  const [mode, setMode] = useState("editorial_collage");
  const [language, setLanguage] = useState("en");
  const [access, setAccess] = useState<EditAccess | null>(null);
  const scenePhotos = !interactive && !!access?.remotion_skills && skill === "faceless";
  const [accessLoading, setAccessLoading] = useState(true);
  const [accessError, setAccessError] = useState<string | null>(null);

  const [creditBalance, setCreditBalance] = useState<number | null>(null);
  const [briefs, setBriefs] = useState<EditBrief[]>(() => loadLocalBriefs());
  const [projects] = useState<StoredProject[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [assetUrls, setAssetUrls] = useState<Record<string, string>>({});

  const [analyticsPlatform, setAnalyticsPlatform] = useState<"all" | "youtube" | "instagram">("all");
  const [analytics, setAnalytics] = useState<AnalyticsResponse | null>(null);
  const [scheduledPosts, setScheduledPosts] = useState<ScheduledPost[]>([]);
  const [accounts, setAccounts] = useState<ConnectedAccount[]>([]);

  const [tabs, setTabs] = useState<WorkspaceTab[]>([
    { id: "home", kind: "home", title: "Home" },
    { id: "publish", kind: "publish", title: "Publish" },
  ]);
  const [activeTabId, setActiveTabId] = useState("home");
  const [greetingPrefix, setGreetingPrefix] = useState("Welcome back");
  const [mobileRailOpen, setMobileRailOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [briefsExpanded, setBriefsExpanded] = useState(true);
  const [mediaBin, setMediaBin] = useState<MediaBin>("all");

  // Composer state
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [studioOpen, setStudioOpen] = useState<boolean | "send" | "faceless">(false);
  const [prompt, setPrompt] = useState(draft?.brief ?? "");
  const [tier, setTier] = useState<EditTier>("go");
  const [effort, setEffort] = useState<EditEffort>("high");
  const [source, setSource] = useState<SourceAttachment | null>(() =>
    draft?.file ? {kind:"file", file:draft.file, label:draft.file.name} :
    draft?.url ? {kind:"youtube", url:draft.url, label:draft.url} : null);
  const [broll, setBroll] = useState<BrollAttachment[]>(() =>
    draft?.assets?.map((file,index) => ({ id:"dashboard-"+index, file, label:file.name, mode:"fullscreen" })) ?? []);
  const [brollUrlsByAssetId, setBrollUrlsByAssetId] = useState<Record<string, string>>({});
  const [reference, setReference] = useState<ReferenceAttachment | null>(() => draft?.reference ? {file:draft.reference,label:draft.reference.name} : null);
  const brollBlobUrlsRef = useRef<Record<string, string>>({});
  const [analyzingReference, setAnalyzingReference] = useState(false);
  const [activeJob, setActiveJob] = useState<ActiveEditJob | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const searchInputRef = useRef<HTMLInputElement>(null);
  const composerInputRef = useRef<HTMLTextAreaElement>(null);
  const assetUploadInputRef = useRef<HTMLInputElement>(null);

  // Check beta access first
  useEffect(() => {
    if (authLoading || !user?.id) return;
    let active = true;
    if (interactive) {
      queueMicrotask(() => {
        if (!active) return;
        setAccess({allowed:true,gate_enabled:true,default_tier:"go",tiers:[{id:"go",label:"Riv GO",model_hint:"",available:true}]});
        setAccessLoading(false);
      });
      return () => { active=false; };
    }
    fetchEditAccess()
      .then((payload) => {
        if (!active) return;
        setCreative(savedProfile(user.id, payload.motion_library ?? []));
        setRevisions(false);
        setAccess(payload);
        setTier(payload.default_tier || "go");
        setAccessError(null);
      })
      .catch((err) => {
        if (!active) return;
        setAccessError(err instanceof Error ? err.message : "Could not check Edit access.");
      })
      .finally(() => {
        if (active) setAccessLoading(false);
      });
    return () => {
      active = false;
    };
  }, [authLoading, user?.id, interactive]);

  // Load workspace data once access is allowed
  useEffect(() => {
    if (!access?.allowed || !user?.id) return;
    let active = true;

    fetchCredits()
      .then((summary) => {
        if (active && typeof summary.balance === "number") setCreditBalance(summary.balance);
      })
      .catch(() => {});

    fetchEditBriefs()
      .then((remote) => {
        if (active) setBriefs((local) => mergeBriefs(remote, local));
      })
      .catch(() => {});

    listAssets(user.id)
      .then((items) => {
        if (active) setAssets(items);
      })
      .catch(() => {});

    fetchScheduledPosts()
      .then((res) => {
        if (active && Array.isArray(res.posts)) setScheduledPosts(res.posts);
      })
      .catch(() => {});

    fetchSocialAccounts()
      .then((res) => {
        if (active && Array.isArray(res.accounts)) setAccounts(res.accounts);
      })
      .catch(() => {});

    getActiveProcessingTasks("edit")
      .then((res) => {
        if (!active || !res.active || !res.tasks.length) return;
        const first = res.tasks[0];
        setActiveJob((current) =>
          current ?? {
            taskId: first.task_id,
            label: first.source_name || "Active video job",
            status: (first.status as TaskStatus) || "processing",
            progress: typeof first.progress === "number" ? first.progress : 15,
            step: "Editing your recording…",
            clips: [],
          },
        );
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [access?.allowed, user?.id]);

  // Restore stored active job id if user refreshed after launching from /edit
  useEffect(() => {
    if (!access?.allowed || !user?.id || typeof window === "undefined") return;
    try {
      const storedTaskId = window.localStorage.getItem(`${ACTIVE_TASK_KEY_PREFIX}${user.id}`);
      if (!storedTaskId) return;
      queueMicrotask(() => {
        setActiveJob((current) =>
          current ?? {
            taskId: storedTaskId,
            label: "Latest edit job",
            status: "processing",
            progress: 10,
            step: "Checking status…",
            clips: [],
          },
        );
      });
    } catch {
      /* ignore */
    }
  }, [access?.allowed, user?.id]);

  // Poll active job status right inside /edit while queued or processing
  useEffect(() => {
    if (!activeJob?.taskId) return;
    if (activeJob.status !== "queued" && activeJob.status !== "processing") return;
    let active = true;
    const poll = () => {
      checkProcessingStatus(activeJob.taskId)
        .then((status) => {
          if (!active) return;
          const nextClips = Array.isArray(status.clips) ? status.clips : [];
          setActiveJob((prev) =>
            prev && prev.taskId === activeJob.taskId
              ? {
                  ...prev,
                  label: prev.label,
                  status: status.status,
                  progress: typeof status.progress === "number" ? status.progress : prev.progress,
                  step: status.current_step || status.step_name || prev.step,
                  clips: nextClips.length > 0 ? nextClips : prev.clips,
                  error: status.error || null,
                }
              : prev,
          );
          if (status.status === "complete") {
            if (activeJob.briefId) {
              updateLocalBrief(activeJob.briefId, { status: "sent" });
              setBriefs((prev) =>
                prev.map((item) =>
                  item.id === activeJob.briefId ? { ...item, status: "sent" } : item,
                ),
              );
            }
            void fetchCredits()
              .then((summary) => {
                if (active && typeof summary.balance === "number") setCreditBalance(summary.balance);
              })
              .catch(() => {});
          }
        })
        .catch(() => {
          /* transient status polling failure; retry next tick */
        });
    };
    poll();
    const timer = window.setInterval(poll, 3000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [activeJob?.taskId, activeJob?.status, activeJob?.briefId]);

  // Fetch weekly analytics when platform filter changes
  useEffect(() => {
    if (!access?.allowed) return;
    let active = true;
    fetchSocialAnalytics(7, analyticsPlatform)
      .then((res) => {
        if (active) setAnalytics(res);
      })
      .catch(() => {
        if (active) setAnalytics(null);
      });
    return () => {
      active = false;
    };
  }, [access?.allowed, analyticsPlatform]);

  // Create and revoke object URLs for IndexedDB assets cleanly
  useEffect(() => {
    const next: Record<string, string> = {};
    for (const asset of assets) {
      next[asset.id] = URL.createObjectURL(asset.file);
    }
    queueMicrotask(() => setAssetUrls(next));
    return () => {
      for (const url of Object.values(next)) {
        URL.revokeObjectURL(url);
      }
    };
  }, [assets]);

  // Clean up any session B-roll blob URLs on unmount
  useEffect(() => {
    const urlsRef = brollBlobUrlsRef;
    return () => {
      for (const url of Object.values(urlsRef.current)) {
        URL.revokeObjectURL(url);
      }
      urlsRef.current = {};
    };
  }, []);

  const startNewBrief = useCallback(() => {
    setActiveTabId("home");
    setPrompt("");
    setSource(null);
    setBroll([]);
    setReference(null);
    setStatusMessage(null);
    setErrorMessage(null);
    setMobileRailOpen(false);
    queueMicrotask(() => composerInputRef.current?.focus());
  }, []);

  useEffect(() => {
    queueMicrotask(() => setGreetingPrefix(greetingForHour(new Date().getHours())));
  }, []);

  // Keyboard shortcuts: Cmd/Ctrl+N for New video, Cmd/Ctrl+K for Search
  useEffect(() => {
    if (studioOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInputRef.current?.focus();
      } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "n") {
        event.preventDefault();
        startNewBrief();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [startNewBrief, studioOpen]);

  const loadBriefIntoComposer = useCallback((brief: EditBrief) => {
    setBroll([]);
    setPrompt(brief.prompt);
    setTier(brief.tier);
    setEffort(brief.effort);
    setSelectedProjectId(brief.project_id ?? null);
    setSource(
      brief.source_url
        ? { kind: "youtube", label: brief.source_url, url: brief.source_url }
        : null,
    );
    setReference(
      brief.reference_url || brief.reference_name
        ? { label: brief.reference_name || brief.reference_url || "Reference", url: brief.reference_url }
        : null,
    );
    setStatusMessage(null);
    setErrorMessage(null);
    setTabs((prev) => {
      if (prev.some((tab) => tab.briefId === brief.id)) return prev;
      const headline = brief.prompt.slice(0, 28) + (brief.prompt.length > 28 ? "…" : "");
      return [...prev, { id: `brief:${brief.id}`, kind: "brief", title: headline, briefId: brief.id }];
    });
    setActiveTabId(`brief:${brief.id}`);
    setMobileRailOpen(false);
  }, []);

  const attachAsBroll = useCallback((file: File, idHint?: string) => {
    setBroll((prev) => {
      if (prev.some((existing) => existing.file === file || (idHint && existing.id === idHint))) {
        return prev;
      }
      return [
        ...prev,
        {
          id: idHint || `broll_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
          label: isScenePhoto(file) ? photoKeywords(file.name) : file.name,
          file,
          mode: "fullscreen",
        },
      ];
    });
  }, []);

  const handleAddMediaAsset = async (file: File | undefined | null) => {
    if (!file || !user?.id) return;
    if (file.size > maxFileSize) {
      setErrorMessage("Keep media files under 100 MB in the asset bin.");
      return;
    }
    const item: Asset = {
      id: `asset_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      owner: user.id,
      file,
      addedAt: Date.now(),
    };
    await accessAssets("readwrite", (store) => store.put(item));
    const refreshed = await listAssets(user.id);
    setAssets(refreshed);
    if (scenePhotos && isScenePhoto(file)) {
      attachAsBroll(file, `asset:${item.id}`);
    } else if (file.type.startsWith("video/") && !(scenePhotos && source)) {
      if (!scenePhotos && (source || mediaBin === "assets")) {
        attachAsBroll(file, item.id);
      } else {
        setSource({ kind: "file", label: file.name, file });
      }
    }
  };

  const analyzeAttachedReference = useCallback(
    async (target?: ReferenceAttachment | null): Promise<FormatBlueprint | null> => {
      const refItem = target ?? reference;
      if (!refItem || (!refItem.url && !refItem.file)) return null;
      if (refItem.blueprint) return refItem.blueprint;
      setAnalyzingReference(true);
      setErrorMessage(null);
      try {
        const res = await analyzeReferenceFormat({
          ...(refItem.file ? { file: refItem.file } : { referenceUrl: refItem.url || undefined }),
          sync: true,
        });
        let blueprint = res.blueprint ?? null;
        if (!blueprint && res.task_id) {
          for (let attempt = 0; attempt < 8; attempt += 1) {
            await new Promise((resolve) => window.setTimeout(resolve, 1500));
            const status = await getFormatTaskStatus(res.task_id);
            if (status.status === "complete" && status.blueprint) {
              blueprint = status.blueprint;
              break;
            }
            if (status.status === "failed") {
              throw new Error(status.error || "Reference analysis failed.");
            }
          }
        }
        if (blueprint) {
          setReference((cur) => (cur ? { ...cur, blueprint } : cur));
          setStatusMessage(
            `Reference matched: ${blueprint.recommended_style.toUpperCase()} — ${blueprint.match_reason}`,
          );
        }
        return blueprint;
      } catch (err) {
        setErrorMessage(err instanceof Error ? err.message : "Could not analyze reference video.");
        return null;
      } finally {
        setAnalyzingReference(false);
      }
    },
    [reference],
  );

  const handleSubmit = async () => {
    if (submitting) return;
    const selected = !interactive && access?.remotion_skills ? skill : "";
    if (scenePhotos && broll.some(item => !isScenePhoto(item.file) || (!item.label.trim() && item.t0 === undefined))) {
      setErrorMessage("Use JPG, PNG or WebP photos with a spoken keyword or a scene time.");
      return;
    }
    if (!scenePhotos && broll.some(item => isScenePhoto(item.file))) {
      setErrorMessage("Choose Faceless or remove the attached photos.");
      return;
    }
    if (!scenePhotos && selected && selected !== "th2" && broll.length) {
      setErrorMessage("Use TH2 or Standard for attached B-roll, or remove the attachments.");
      return;
    }
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt && !source) return;
    if (broll.length && !source) {
      setErrorMessage("Choose a video file or YouTube link as A-roll to use these cutaways.");
      return;
    }
    if (broll.length > MAX_BROLL_CLIPS || broll.some((item) => (item.file?.size ?? 0) > maxFileSize)) {
      setErrorMessage(`Choose up to ${MAX_BROLL_CLIPS} attachments, each at most 100 MB.`);
      return;
    }
    if (broll.some(({ t0, t1 }) => t1 !== undefined && t1 - (t0 ?? 0) < 0.2)) {
      setErrorMessage("Set each B-roll end time at least 0.2 seconds after its start.");
      return;
    }

    setSubmitting(true);
    setUploadProgress(null);
    setErrorMessage(null);
    setStatusMessage(null);

    const effectivePrompt =
      cleanPrompt || (source ? `Edit ${source.label} into a sharp vertical short.` : "");

    try {
      const refUrl = reference?.url || null;
      const sourceUrl = source?.kind === "youtube" ? source.url || null : null;

      let matchedBlueprint = reference?.blueprint ?? null;
      if (reference && !matchedBlueprint && (reference.file || reference.url)) {
        try {
          matchedBlueprint = await analyzeAttachedReference(reference);
        } catch {
          /* non-fatal: continue with brief prompt + reference_url */
        }
      }

      // Save canonical brief on server (fallback to local brief if network lags)
      let saved: EditBrief;
      try {
        saved = await createEditBrief({
          prompt: effectivePrompt,
          tier,
          effort,
          sourceUrl,
          referenceUrl: refUrl,
          referenceName: reference?.label || null,
          projectId: selectedProjectId,
          clipId: null,
        });
      } catch {
        saved = buildBrief({
          prompt: effectivePrompt,
          tier,
          effort,
          sourceUrl,
          referenceUrl: refUrl,
          referenceName: reference?.label || null,
          projectId: selectedProjectId,
          clipId: null,
        });
      }

      saveLocalBrief(saved);
      setBriefs((prev) => mergeBriefs([saved], prev));

      let resolvedBroll = broll;
      if (broll.length > 0 && (source?.kind === "file" || source?.kind === "youtube")) {
        const pendingUploads = broll.filter((item) => item.file && !item.assetId);
        if (pendingUploads.length > 0) {
          const uploadedIds = await uploadClipAssets(
            pendingUploads.map((item) => item.file!),
            (msg) => setStatusMessage(msg),
          );
          const idByItemId = new Map<string, string>();
          const newBlobUrls: Record<string, string> = {};
          pendingUploads.forEach((item, index) => {
            const assetId = uploadedIds[index];
            if (!assetId) return;
            idByItemId.set(item.id, assetId);
            if (item.file && !brollBlobUrlsRef.current[assetId]) {
              const url = URL.createObjectURL(item.file);
              brollBlobUrlsRef.current[assetId] = url;
              newBlobUrls[assetId] = url;
            }
          });
          if (Object.keys(newBlobUrls).length > 0) {
            setBrollUrlsByAssetId((prev) => ({ ...prev, ...newBlobUrls }));
          }
          resolvedBroll = broll.map((item) => {
            const nextAssetId = idByItemId.get(item.id);
            return nextAssetId ? { ...item, assetId: nextAssetId } : item;
          });
          setBroll(resolvedBroll);
        }
      }

      const brollBrief = buildBrollBriefItems(resolvedBroll);
      const briefPayload: EditSubmissionBrief = {
        ...(selected ? { skill: selected } : {}),
        ...(selected && access?.motion_library?.length
          ? { creative: { ...creative, revisions: revisions && creative.motion !== "off" } }
          : {}),
        ...(selected === "faceless" ? { faceless_mode: mode, language } : {}),
        prompt: effectivePrompt,
        tier,
        effort,
        source_url: sourceUrl,
        reference_url: refUrl,
        ...(brollBrief.length > 0 ? { broll: brollBrief } : {}),
      };



      if (source?.kind === "file" && source.file) {
        const uploaded = await uploadVideoFile(source.file, (pct) => setUploadProgress(pct));
        setUploadProgress(null);
        const init = await submitLocalVideo(uploaded.filePath, uploaded.fileName, undefined, "en", {
          brief: briefPayload,
        });
        updateLocalBrief(saved.id, { status: "queued" });
        setBriefs((prev) =>
          prev.map((item) => (item.id === saved.id ? { ...item, status: "queued" } : item)),
        );
        if (user?.id && typeof window !== "undefined") {
          window.localStorage.setItem(`${ACTIVE_TASK_KEY_PREFIX}${user.id}`, init.taskId);
        }
        setActiveJob({
          taskId: init.taskId,
          briefId: saved.id,
          label: source.label,
          status: init.status || "queued",
          progress: 12,
          step: "Queued for RelatiV Edit…",
          clips: [],
        });
        setStatusMessage("Render queued right here — stay on this screen or keep filming.");
        return;
      }

      if (source?.kind === "youtube" && source.url) {
        const init = await submitYouTubeUrl(source.url, {
          enableEditing: true,

          brief: briefPayload,
        });
        updateLocalBrief(saved.id, { status: "queued" });
        setBriefs((prev) =>
          prev.map((item) => (item.id === saved.id ? { ...item, status: "queued" } : item)),
        );
        if (user?.id && typeof window !== "undefined") {
          window.localStorage.setItem(`${ACTIVE_TASK_KEY_PREFIX}${user.id}`, init.taskId);
        }
        setActiveJob({
          taskId: init.taskId,
          briefId: saved.id,
          label: source.label,
          status: init.status || "queued",
          progress: 12,
          step: "Queued for RelatiV Edit…",
          clips: [],
        });
        setStatusMessage("Edit queued. The finished video will appear below.");
        return;
      }

      void matchedBlueprint;
      setStatusMessage("Direction saved. Attach a video file or YouTube link to start editing.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Could not submit edit request.");
    } finally {
      setUploadProgress(null);
      setSubmitting(false);
    }
  };

  // Filtered projects, briefs, and media
  const normalizedQuery = searchQuery.trim().toLowerCase();

  const filteredBriefs = useMemo(() => {
    if (!normalizedQuery) return briefs;
    return briefs.filter(
      (item) =>
        item.prompt.toLowerCase().includes(normalizedQuery) ||
        (item.reference_name || "").toLowerCase().includes(normalizedQuery),
    );
  }, [briefs, normalizedQuery]);

  const mediaItems = useMemo<MediaTileItem[]>(() => {
    const items: MediaTileItem[] = [];
    for (const asset of assets) {
      items.push({
        id: `asset:${asset.id}`,
        name: asset.file.name,
        bin: "assets",
        thumbUrl: asset.file.type.startsWith("image/") ? assetUrls[asset.id] : undefined,
        kind: "asset",
        file: asset.file,
      });
    }
    for (const brief of briefs) {
      if (brief.reference_url || brief.reference_name) {
        items.push({
          id: `ref:${brief.id}`,
          name: brief.reference_name || brief.reference_url || "Reference",
          bin: "refs",
          kind: "ref",
          url: brief.reference_url || undefined,
        });
      }
    }
    return items.filter((item) => {
      if (mediaBin !== "all" && item.bin !== mediaBin) return false;
      if (normalizedQuery && !item.name.toLowerCase().includes(normalizedQuery)) return false;
      return true;
    });
  }, [assets, assetUrls, briefs, mediaBin, normalizedQuery]);

  const activeTab = tabs.find((tab) => tab.id === activeTabId) ?? tabs[0];
  const displayCredits = creditBalance ?? user?.credit_balance ?? null;
  const firstName = firstNameOf(user?.name, user?.email);
  const greeting = `${greetingPrefix}, ${firstName}`;
  const connectedPlatformsCount = accounts.length;
  const recentRows = useMemo(() => {
    const briefRows = briefs.slice(0, 6).map((item) => ({
      id: `brief:${item.id}`,
      kind: "brief" as const,
      title: item.prompt,
      subtitle: `${tierLabel(item.tier)}${item.reference_url || item.reference_name ? " · with reference" : ""}`,
      status: item.status,
      at: item.created_at,
      views: null as number | null,
      brief: item,
      clipId: item.clip_id || null,
    }));
    const videoRows = (analytics?.videos || []).slice(0, 6).map((video) => ({
      id: `video:${video.id}`,
      kind: "video" as const,
      title: video.title,
      subtitle: video.platform,
      status: "live",
      at: video.published_at || "",
      views: video.views,
      thumbUrl: video.thumbnail_url || undefined,
      url: video.url || undefined,
    }));
    return { briefRows, videoRows };
  }, [analytics?.videos, briefs]);

  if (studioOpen && playground && user?.id) {
    return (
      <Studio
        key={user.id}
        posts={analytics?.videos}
        owner={user.id}
        initial={studioOpen === "send" ? source?.file : undefined}
        brief={prompt}
        startWithPrompt={studioOpen === "send"}
        startFaceless={studioOpen === "faceless"}
        exit={() => setStudioOpen(false)}
      />
    );
  }
  if (authLoading || accessLoading) {
    return (
      <div className={styles.gateShell}>
        <div className="flex items-center gap-3 text-sm text-[#a5aeaa]">
          <Loader2 size={18} className="animate-spin text-[#34d399]" />
          <span>Opening RelatiV Edit…</span>
        </div>
      </div>
    );
  }

  if (accessError) {
    return (
      <div className={styles.gateShell}>
        <div className={styles.gateCard} role="alert">
          <div className="flex items-center gap-2">
            <BrandLogo iconWidth={24} onDark />
            <span className={styles.editTag}>edit</span>
          </div>
          <h1 className="text-lg font-semibold m-0">Couldn&apos;t verify Edit access</h1>
          <p className="text-sm text-[#a5aeaa] m-0">{accessError}</p>
          <div className="flex gap-2 pt-2">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className={styles.trayBtn}
            >
              Retry
            </button>
            {playground && <button className={styles.studioSwitchLink} onClick={() => setStudioOpen(true)}>Saved cuts</button>}
          {playground && <Link href={interactive ? "/edit?workspace=classic" : "/edit"} className={styles.studioSwitchLink}>{interactive ? "Standard edit" : "Riv GO"}</Link>}
            <Link href="/dashboard" className={styles.studioSwitchLink}>
              Back to Clip Studio
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!access?.allowed) {
    return (
      <div className={styles.gateShell}>
        <div className={styles.gateCard}>
          <div className="flex items-center gap-2">
            <BrandLogo iconWidth={24} onDark />
            <span className={styles.editTag}>private test</span>
          </div>
          <h1 className="text-xl font-semibold tracking-tight m-0">
            RelatiV Edit is coming soon
          </h1>
          <p className="text-sm leading-relaxed text-[#a5aeaa] m-0">
            Signed in as <strong className="text-[#f3f5f4]">{user?.email || "your account"}</strong>.
            The Edit workspace is opening to invited creators first while Clip Studio
            remains live for everyone.
          </p>
          <div className="flex flex-wrap gap-2 pt-2">
            {playground && <button className={styles.studioSwitchLink} onClick={() => setStudioOpen(true)}>Saved cuts</button>}
          {playground && <Link href={interactive ? "/edit?workspace=classic" : "/edit"} className={styles.studioSwitchLink}>{interactive ? "Standard edit" : "Riv GO"}</Link>}
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-2 h-9 px-4 rounded-lg bg-[#f3f5f4] text-[#0b0d0d] text-xs font-semibold no-underline"
            >
              Open Clip Studio
            </Link>
            <Link href="/contact" className={styles.studioSwitchLink}>
              Request invite
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className={styles.workspace}>
      {/* Top Window / Tab Strip */}
      <header className={styles.topBar}>
        <div className={styles.topBarLeft}>
          <button
            type="button"
            aria-label="Toggle workspace navigation"
            className={`${styles.iconBtn} ${styles.mobileMenuBtn}`}
            onClick={() => setMobileRailOpen((open) => !open)}
          >
            <Menu size={15} />
          </button>

          <Link href="/edit" className={styles.brandBadge} onClick={() => setActiveTabId("home")}>
            <BrandLogo iconWidth={22} onDark />
            <span className={styles.editTag}>edit</span>
          </Link>

          <div className={styles.tabStrip} role="tablist" aria-label="Workspace tabs">
            {tabs.map((tab) => {
              const selected = tab.id === activeTabId;
              return (
                <div
                  key={tab.id}
                  className={`${styles.tabButton} ${selected ? styles.tabButtonActive : ""}`}
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => {
                      setActiveTabId(tab.id);
                      if (tab.briefId) {
                        const match = briefs.find((b) => b.id === tab.briefId);
                        if (match) loadBriefIntoComposer(match);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 min-w-0 bg-transparent border-0 text-inherit cursor-pointer p-0"
                  >
                    {tab.kind === "home" && <Home size={13} aria-hidden="true" />}
                    {tab.kind === "publish" && <Send size={13} aria-hidden="true" />}
                    {tab.kind === "brief" && <Sparkles size={13} className="text-[#34d399]" aria-hidden="true" />}
                    <span className="truncate">{tab.title}</span>
                  </button>
                  {tab.kind === "brief" && (
                    <button
                      type="button"
                      aria-label={`Close ${tab.title}`}
                      className={styles.tabClose}
                      onClick={() => {
                        setTabs((prev) => prev.filter((item) => item.id !== tab.id));
                        if (activeTabId === tab.id) setActiveTabId("home");
                      }}
                    >
                      <X size={11} />
                    </button>
                  )}
                </div>
              );
            })}
            <button
              type="button"
              aria-label="New edit brief"
              title="New edit brief (⌘N)"
              className={styles.railMiniBtn}
              onClick={startNewBrief}
            >
              <Plus size={14} />
            </button>
          </div>
        </div>

        <div className={styles.topBarRight}>
          {displayCredits !== null && (
            <span className={styles.creditsPill} title="Available RelatiV credits">
              <Sparkles size={12} className="text-[#34d399]" aria-hidden="true" />
              <span>{displayCredits.toLocaleString()}</span>
            </span>
          )}

          {playground && <button className={styles.studioSwitchLink} onClick={() => setStudioOpen(true)}>Saved cuts</button>}
          {playground && <Link href={interactive ? "/edit?workspace=classic" : "/edit"} className={styles.studioSwitchLink}>{interactive ? "Standard edit" : "Riv GO"}</Link>}
          <div className="relative">
            <button
              type="button"
              aria-label="Workspace activity"
              className={styles.iconBtn}
              onClick={() => setNotificationsOpen((open) => !open)}
            >
              <Bell size={14} />
              {(briefs.length > 0 || scheduledPosts.length > 0) && (
                <span className={styles.badgeCount}>
                  {Math.min(99, briefs.length + scheduledPosts.length)}
                </span>
              )}
            </button>
            {notificationsOpen && (
              <div
                className={styles.pillPopover}
                style={{ right: 0, left: "auto", top: "calc(100% + 8px)", bottom: "auto", width: 270 }}
              >
                <div className="px-2 py-1 text-[11px] font-semibold text-[#6c7672]">
                  Recent activity
                </div>
                {briefs.slice(0, 4).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={styles.popoverItem}
                    onClick={() => {
                      setNotificationsOpen(false);
                      loadBriefIntoComposer(item);
                    }}
                  >
                    <span className="truncate">{item.prompt}</span>
                    <span className="text-[10.5px] text-[#34d399] shrink-0">{item.status}</span>
                  </button>
                ))}
                {briefs.length === 0 && (
                  <div className="px-2 py-2 text-xs text-[#6c7672]">
                    No saved edit briefs yet.
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </header>

      <div className={styles.bodyShell}>
        {mobileRailOpen && (
          <div
            className={styles.mobileBackdrop}
            onClick={() => setMobileRailOpen(false)}
            aria-hidden="true"
          />
        )}

        {/* Left Sidebar */}
        <aside
          aria-label="Edit workspace sidebar"
          className={`${styles.sidebar} ${mobileRailOpen ? styles.sidebarOpen : ""}`}
        >
          <div className={styles.sidebarScroll}>
            <div className={styles.searchWrap}>
              <Search size={13} className={styles.searchIcon} aria-hidden="true" />
              <input
                ref={searchInputRef}
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search"
                aria-label="Search briefs, projects, and media"
                className={styles.searchInput}
              />
              <span className={styles.kbdHint}>⌘K</span>
            </div>

            <nav className={styles.railNav} aria-label="Workspace views">
              <button
                type="button"
                className={styles.railItem}
                onClick={startNewBrief}
              >
                <span className="flex items-center gap-2">
                  <Plus size={14} />
                  <span>New video</span>
                </span>
                <span className="font-mono text-[10.5px] text-[#6c7672]">⌘N</span>
              </button>

              <button
                type="button"
                className={`${styles.railItem} ${activeTab.kind === "home" ? styles.railItemActive : ""}`}
                onClick={() => {
                  setActiveTabId("home");
                  setMobileRailOpen(false);
                }}
              >
                <span className="flex items-center gap-2">
                  <Home size={14} />
                  <span>Home</span>
                </span>
              </button>

              <button
                type="button"
                className={`${styles.railItem} ${activeTab.kind === "publish" ? styles.railItemActive : ""}`}
                onClick={() => {
                  setActiveTabId("publish");
                  setMobileRailOpen(false);
                }}
              >
                <span className="flex items-center gap-2">
                  <Send size={14} />
                  <span>Publish</span>
                </span>
                {scheduledPosts.length > 0 && (
                  <span className="text-[11px] font-mono text-[#6c7672]">
                    {scheduledPosts.length}
                  </span>
                )}
              </button>
            </nav>

            {/* Projects & Edit Briefs Tree */}
            <section>
              <div className={styles.railSectionHeader}>
                <span>Projects</span>
                <button
                  type="button"
                  aria-label="Start new brief"
                  className={styles.railMiniBtn}
                  onClick={startNewBrief}
                >
                  <Plus size={13} />
                </button>
              </div>

              <button
                type="button"
                className={styles.treeRow}
                onClick={() => setBriefsExpanded((open) => !open)}
                aria-expanded={briefsExpanded}
              >
                <span className="flex items-center gap-1.5 min-w-0">
                  {briefsExpanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                  <FolderOpen size={13} className="text-[#34d399] shrink-0" />
                  <span className="truncate text-[#f3f5f4]">Edit briefs</span>
                </span>
                <span className="text-[11px] font-mono text-[#6c7672]">
                  {filteredBriefs.length}
                </span>
              </button>

              {briefsExpanded && (
                <div className="space-y-0.5 mt-0.5">
                  {filteredBriefs.slice(0, 8).map((brief) => {
                    const isOpen = activeTab.briefId === brief.id;
                    return (
                      <button
                        key={brief.id}
                        type="button"
                        onClick={() => loadBriefIntoComposer(brief)}
                        className={`${styles.treeChild} ${isOpen ? styles.treeChildActive : ""}`}
                      >
                        <span className="truncate">{brief.prompt}</span>
                      </button>
                    );
                  })}
                  {filteredBriefs.length === 0 && (
                    <div className="pl-6 py-1 text-[11.5px] text-[#6c7672]">
                      No saved briefs yet
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* Media Bins */}
            <section>
              <div className={styles.railSectionHeader}>
                <span className="flex items-center gap-1.5">
                  <span>Media</span>
                  <span className="font-mono text-[11px]">{mediaItems.length}</span>
                </span>
                <button
                  type="button"
                  aria-label="Add media file"
                  className={styles.railMiniBtn}
                  onClick={() => assetUploadInputRef.current?.click()}
                >
                  <Plus size={13} />
                </button>
              </div>
              <input
                ref={assetUploadInputRef}
                type="file"
                accept="video/*,image/*,audio/*"
                className="sr-only"
                onChange={(event) => {
                  void handleAddMediaAsset(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />

              <div className={styles.mediaBins}>
                {(["all", "assets", "refs"] as MediaBin[]).map((bin) => (
                  <button
                    key={bin}
                    type="button"
                    onClick={() => setMediaBin(bin)}
                    className={`${styles.mediaBinChip} ${mediaBin === bin ? styles.mediaBinChipActive : ""}`}
                  >
                    {bin === "all"
                      ? "All"
                      : bin === "assets"
                        ? "B-roll"
                        : "Copy-this"}
                  </button>
                ))}
              </div>

              {mediaItems.length > 0 ? (
                <div className={styles.mediaGrid}>
                  {mediaItems.slice(0, 9).map((item) => {
                    const isVideoAsset = item.kind === "asset" && Boolean(item.file?.type.startsWith("video/"));
                    const attachPrimary = () => {
                      if (item.kind === "ref" && item.url) {
                        setReference({ label: item.name, url: item.url });
                      } else if (item.kind === "asset" && item.file) {
                        if (scenePhotos && isScenePhoto(item.file)) {
                          attachAsBroll(item.file, item.id);
                        } else if (item.file.type.startsWith("video/")) {
                          if (!scenePhotos && (mediaBin === "assets" || source !== null)) {
                            attachAsBroll(item.file, item.id);
                          } else {
                            setSource({ kind: "file", label: item.name, file: item.file });
                          }
                        } else {
                          setReference({ label: item.name, file: item.file });
                        }
                      }
                      setActiveTabId("home");
                      setMobileRailOpen(false);
                    };

                    return (
                      <div key={item.id} className={styles.mediaTile}>
                        <button
                          type="button"
                          title={
                            isVideoAsset && !scenePhotos && (mediaBin === "assets" || source !== null)
                              ? `Add ${item.name} as B-roll`
                              : `Attach ${item.name}`
                          }
                          onClick={attachPrimary}
                          className="w-full p-0 border-0 bg-transparent text-left cursor-pointer"
                        >
                          <div className={styles.mediaThumb}>
                            {item.thumbUrl ? (
                              <img src={item.thumbUrl} alt="" />
                            ) : item.file?.type.startsWith("audio/") ? (
                              <Music size={16} className="text-[#6c7672]" />
                            ) : (
                              <Film size={16} className="text-[#6c7672]" />
                            )}
                            {item.duration && (
                              <span className={styles.mediaDuration}>{item.duration}</span>
                            )}
                          </div>
                          <span className={styles.mediaLabel}>{item.name}</span>
                        </button>
                        {!scenePhotos && isVideoAsset && item.file && (
                          <div className="flex items-center gap-1 px-1 pb-1">
                            <button
                              type="button"
                              onClick={() => {
                                setSource({ kind: "file", label: item.name, file: item.file });
                                setActiveTabId("home");
                                setMobileRailOpen(false);
                              }}
                              className="flex-1 rounded bg-white/5 px-1 py-0.5 text-[9.5px] text-[#a5aeaa] hover:bg-white/15 hover:text-[#f3f5f4] border-0 cursor-pointer"
                            >
                              A-roll
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                attachAsBroll(item.file!, item.id);
                                setActiveTabId("home");
                                setMobileRailOpen(false);
                              }}
                              className="flex-1 rounded bg-[#38bdf8]/15 px-1 py-0.5 text-[9.5px] text-[#38bdf8] hover:bg-[#38bdf8]/25 border-0 cursor-pointer"
                            >
                              + B-roll
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => assetUploadInputRef.current?.click()}
                  className="w-full rounded-lg border border-dashed border-white/10 py-3 px-2 text-xs text-[#6c7672] hover:text-[#a5aeaa] hover:border-white/20 flex items-center justify-center gap-1.5 cursor-pointer bg-transparent"
                >
                  <Upload size={13} />
                  <span>Add footage or B-roll</span>
                </button>
              )}
            </section>
          </div>

          <div className={styles.railFooter}>
            <div className="min-w-0">
              <div className="text-xs font-medium text-[#f3f5f4] truncate">
                {user?.name || user?.email || "Tester"}
              </div>
              <div className="text-[11px] text-[#6c7672] truncate">{user?.email}</div>
            </div>
            <Link
              href="/account"
              className="text-[11px] text-[#a5aeaa] hover:text-[#f3f5f4] no-underline shrink-0"
            >
              Account
            </Link>
          </div>
        </aside>

        {/* Main Workspace Stage */}
        <main className={styles.mainStage}>
          <div className={styles.stageInner}>
            {activeTab.kind === "publish" ? (
              <>
                <div className={styles.greetingBlock}>
                  <h1 className={styles.greetingTitle}>Publish queue</h1>
                  <p className={styles.greetingSub}>
                    Connected accounts and scheduled exports across YouTube, Instagram, and TikTok.
                  </p>
                </div>

                <section className="space-y-3">
                  <div className={styles.sectionHeader}>
                    <h2 className={styles.sectionTitle}>Connected accounts</h2>
                    <Link href="/dashboard?tab=socials" className={styles.studioSwitchLink}>
                      Manage connections
                    </Link>
                  </div>
                  {accounts.length > 0 ? (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {accounts.map((account) => (
                        <div
                          key={account.id}
                          className="rounded-xl border border-white/10 bg-[#141717] p-3.5 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0">
                            <div className="text-sm font-medium truncate">{account.name}</div>
                            <div className="text-xs text-[#6c7672] truncate">
                              {account.platform} · {account.handle}
                            </div>
                          </div>
                          <span className="text-xs font-mono text-[#34d399] shrink-0">
                            {account.followers || "connected"}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="rounded-xl border border-white/10 bg-[#141717] p-4 flex items-center justify-between gap-3 flex-wrap">
                      <span className="text-sm text-[#a5aeaa]">
                        No social channels connected yet.
                      </span>
                      <Link href="/dashboard?tab=socials" className={styles.trayBtn} style={{ display: "inline-flex", alignItems: "center", textDecoration: "none" }}>
                        Connect YouTube or Instagram
                      </Link>
                    </div>
                  )}
                </section>

                <section className="space-y-3">
                  <div className={styles.sectionHeader}>
                    <h2 className={styles.sectionTitle}>Scheduled &amp; published</h2>
                    <Link href="/dashboard?tab=calendar" className={styles.studioSwitchLink}>
                      Open calendar
                    </Link>
                  </div>
                  {scheduledPosts.length > 0 ? (
                    <div className="divide-y divide-white/5 rounded-xl border border-white/10 bg-[#141717]">
                      {scheduledPosts.slice(0, 12).map((post) => (
                        <div
                          key={post.id}
                          className="px-4 py-3 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0">
                            <div className="text-sm font-medium truncate">{post.title}</div>
                            <div className="text-xs text-[#6c7672] flex items-center gap-2 mt-0.5">
                              <span>{post.platforms.join(", ")}</span>
                              <span>·</span>
                              <span>{relativeTime(post.published_at || post.scheduled_at)}</span>
                            </div>
                          </div>
                          <span className="text-xs px-2 py-0.5 rounded-full bg-white/5 text-[#a5aeaa] shrink-0">
                            {post.status}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="rounded-xl border border-white/10 bg-[#141717] p-4 text-sm text-[#6c7672]">
                      No scheduled or published posts yet.
                    </div>
                  )}
                </section>
              </>
            ) : (
              <>
                <div className={styles.greetingBlock}>
                  <h1 className={styles.greetingTitle}>{greeting}</h1>
                  <p className={styles.greetingSub}>
                    {interactive ? "Add a video and describe your first cut." : "Add a recording. We’ll trim pauses and retakes into one finished reel."}
                  </p>
                </div>

                {!interactive && access?.remotion_skills && (
                  <div className={styles.skillControls}>
                    <label>Editing style
                      <select value={skill} disabled={submitting}
                        onChange={(e) => setSkill(e.target.value as typeof skill)}>
                        <option value="">Standard</option>
                        <option value="th1">TH1 · Educational</option>
                        <option value="th2">TH2 · Minimal</option>
                        <option value="th3">TH3 · Premium</option>
                        <option value="faceless">Faceless · Recorded narration</option>
                      </select>
                    </label>
                    {skill === "faceless" && <>
                      <label>Visual mode
                        <select value={mode} disabled={submitting} onChange={(e) => setMode(e.target.value)}>
                          {Object.entries(modes).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
                        </select>
                      </label>
                      <label>Speech language
                        <select value={language} disabled={submitting} onChange={(e) => setLanguage(e.target.value)}>
                          {Object.entries({en:"English", hi:"Hindi", "hi-en":"Hinglish", es:"Spanish", fr:"French", pt:"Portuguese", de:"German", ar:"Arabic", ja:"Japanese"}).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
                        </select>
                      </label>
                    </>}
                  </div>
                )}
                {!interactive && user?.id && skill && access?.motion_library?.length ? (
                  <>
                    <CreativeControls key={user.id} profile={creative} change={setCreative}
                      library={access.motion_library} owner={user.id} />
                    {creative.motion !== "off" && <label className="flex items-center justify-center gap-2 text-xs mb-3">
                      <input type="checkbox" disabled={submitting} checked={revisions} onChange={(e) => setRevisions(e.target.checked)} />
                      Allow timestamp revisions · Keep a clean copy for up to 6 hours
                    </label>}
                  </>
                ) : null}
                <RivStudio enabled={loq} onStudio={interactive ? () => setStudioOpen("send") : undefined} onFaceless={interactive ? () => setStudioOpen("faceless") : undefined}
                  access={access}
                  projects={projects}
                  selectedProjectId={selectedProjectId}
                  onSelectProject={setSelectedProjectId}
                  prompt={prompt}
                  onChangePrompt={setPrompt}
                  tier={tier}
                  onChangeTier={setTier}
                  effort={effort}
                  onChangeEffort={setEffort}
                  source={source}
                  onChangeSource={setSource}
                  scenePhotos={scenePhotos}
                  broll={broll}
                  onChangeBroll={setBroll}
                  reference={reference}
                  onChangeReference={setReference}
                  analyzingReference={analyzingReference}
                  onAnalyzeReference={async () => {
                    await analyzeAttachedReference();
                  }}
                  submitting={submitting}
                  uploadProgress={uploadProgress}
                  statusMessage={statusMessage}
                  errorMessage={errorMessage}
                  onSubmit={handleSubmit}
                  textareaRef={composerInputRef}
                />


                {activeJob && (
                  <section
                    aria-label="Active edit render"
                    className="rounded-2xl border border-white/10 bg-[#141717] p-4 space-y-3"
                  >
                    <div className="flex items-center justify-between gap-3 flex-wrap">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 text-sm font-medium text-[#f3f5f4]">
                          {(activeJob.status === "queued" || activeJob.status === "processing") && (
                            <Loader2 size={14} className="animate-spin text-[#34d399]" />
                          )}
                          <span className="truncate">{activeJob.label}</span>
                        </div>
                        <p className="text-xs text-[#a5aeaa] mt-0.5 m-0">
                          {activeJob.error ? activeJob.error : activeJob.step}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {(activeJob.status === "complete" || activeJob.status === "failed") && (
                          <button
                            type="button"
                            aria-label="Dismiss active render"
                            className={styles.tabClose}
                            onClick={() => {
                              if (user?.id && typeof window !== "undefined") {
                                window.localStorage.removeItem(`${ACTIVE_TASK_KEY_PREFIX}${user.id}`);
                              }
                              setActiveJob(null);
                            }}
                          >
                            <X size={13} />
                          </button>
                        )}
                      </div>
                    </div>

                    {(activeJob.status === "queued" || activeJob.status === "processing") && (
                      <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
                        <div
                          className="h-full bg-[#34d399] transition-[width] duration-300"
                          style={{ width: `${Math.max(8, Math.min(100, activeJob.progress))}%` }}
                        />
                      </div>
                    )}

                    {activeJob.clips.length > 0 && (
                      <div className="grid grid-cols-1 gap-3 pt-1">
                        {activeJob.clips.map((clip) => (
                          <ActiveJobClipCard
                            library={access?.motion_library}
                            key={clip.clip_id}
                            clip={clip}
                            jobStatus={activeJob.status}
                            brollUrls={brollUrlsByAssetId}
                            onOpenInStudio={(targetClip) => {
                              saveEditorHandoff(
                                targetClip.clip_id,
                                prompt.trim()
                                  ? {
                                      prompt: prompt.trim(),
                                      tier,
                                      effort,
                                      referenceLabel: reference?.label || null,
                                    }
                                  : null,
                                reference?.blueprint ?? null,
                              );
                              router.push(`/editor/${encodeURIComponent(targetClip.clip_id)}`);
                            }}
                          />
                        ))}
                      </div>
                    )}
                  </section>
                )}

                {/* This week — Real Analytics Strip */}
                <section className="space-y-3" aria-label="This week analytics">
                  <div className={styles.sectionHeader}>
                    <div className={styles.sectionTitleGroup}>
                      <h2 className={styles.sectionTitle}>This week</h2>
                      <span className={styles.sectionMeta}>
                        Last 7 days · {analyticsPlatform === "all" ? "all platforms" : analyticsPlatform}
                      </span>
                    </div>

                    <div className={styles.platformPills} role="group" aria-label="Platform filter">
                      {(["all", "youtube", "instagram"] as const).map((item) => (
                        <button
                          key={item}
                          type="button"
                          aria-pressed={analyticsPlatform === item}
                          onClick={() => setAnalyticsPlatform(item)}
                          className={`${styles.platformPill} ${analyticsPlatform === item ? styles.platformPillActive : ""}`}
                        >
                          {item === "all" ? "All" : item === "youtube" ? "YouTube" : "Instagram"}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className={styles.kpiGrid}>
                    <div className={styles.kpiCard}>
                      <span className={styles.kpiLabel}>
                        <span className={styles.kpiDot} /> Views
                      </span>
                      <div className={styles.kpiValue}>
                        {formatCompact(analytics?.summary?.views)}
                      </div>
                      <span
                        className={`${styles.kpiBadge} ${!analytics?.connected ? styles.kpiBadgeMuted : ""}`}
                      >
                        {analytics?.connected
                          ? `${analytics.summary?.published_count ?? 0} tracked`
                          : "Connect channel"}
                      </span>
                    </div>

                    <div className={styles.kpiCard}>
                      <span className={styles.kpiLabel}>
                        <span className={styles.kpiDot} /> Avg retention
                      </span>
                      <div className={styles.kpiValue}>
                        {analytics?.summary?.avg_retention_pct !== undefined &&
                        analytics?.summary?.avg_retention_pct !== null
                          ? `${Math.round(analytics.summary.avg_retention_pct)}%`
                          : "—"}
                      </div>
                      <span className={`${styles.kpiBadge} ${styles.kpiBadgeMuted}`}>
                        {analytics?.summary?.watch_time_minutes
                          ? `${Math.round(analytics.summary.watch_time_minutes)} min watch`
                          : "From YouTube Analytics"}
                      </span>
                    </div>

                    <div className={styles.kpiCard}>
                      <span className={styles.kpiLabel}>
                        <span className={styles.kpiDot} /> Published
                      </span>
                      <div className={styles.kpiValue}>
                        {formatCompact(analytics?.summary?.published_count)}
                      </div>
                      <span className={`${styles.kpiBadge} ${styles.kpiBadgeMuted}`}>
                        {analytics?.summary?.likes
                          ? `${formatCompact(analytics.summary.likes)} likes`
                          : "Across connected channels"}
                      </span>
                    </div>

                    <div className={styles.kpiCard}>
                      <span className={styles.kpiLabel}>
                        <span>Followers</span>
                        <span className="text-[#f3f5f4] font-semibold font-mono ml-auto">
                          {analytics?.summary?.subscribers
                            ? formatCompact(analytics.summary.subscribers)
                            : "—"}
                        </span>
                      </span>

                      {connectedPlatformsCount > 0 ? (
                        <div className="space-y-1.5 text-xs">
                          {accounts.slice(0, 3).map((account) => (
                            <div
                              key={account.id}
                              className="flex items-center justify-between gap-2 text-[#a5aeaa]"
                            >
                              <span className="truncate">{account.platform}</span>
                              <span className="font-mono text-[#f3f5f4]">
                                {account.followers || "—"}
                              </span>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <Link
                          href="/dashboard?tab=socials"
                          className="text-xs text-[#34d399] no-underline hover:underline"
                        >
                          Connect YouTube or Instagram →
                        </Link>
                      )}
                    </div>
                  </div>
                </section>

                {/* Latest edits & posts */}
                <section className="space-y-2" aria-label="Latest edits and posts">
                  <div className={styles.tableHeader}>
                    <span>Latest edits &amp; posts</span>
                    <span>Direction / Platform</span>
                    <span className="text-right">Status / Views</span>
                  </div>

                  {recentRows.briefRows.map((row) => (
                    <div key={row.id} className={styles.postRow}>
                      <div className={styles.postPrimary}>
                        <div className={styles.postThumb}>
                          <Video size={15} className="text-[#34d399]" aria-hidden="true" />
                        </div>
                        <div className="min-w-0">
                          <div className={styles.postTitle}>{row.title}</div>
                          <div className={styles.postSub}>
                            <span className="flex items-center gap-1">
                              <Clock size={11} /> {relativeTime(row.at)}
                            </span>
                            <span className={styles.livePill}>{row.status}</span>
                          </div>
                        </div>
                      </div>

                      <div className={`${styles.postMetaCol} text-xs text-[#a5aeaa] truncate`}>
                        {row.subtitle}
                      </div>

                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => loadBriefIntoComposer(row.brief)}
                          className={styles.actionTextBtn}
                        >
                          Load
                        </button>
                        {row.clipId && (
                          <Link
                            href={`/editor/${encodeURIComponent(row.clipId)}`}
                            className={styles.actionTextBtn}
                          >
                            Studio
                          </Link>
                        )}
                      </div>
                    </div>
                  ))}

                  {recentRows.videoRows.map((video) => (
                    <div key={video.id} className={styles.postRow}>
                      <div className={styles.postPrimary}>
                        <div className={styles.postThumb}>
                          {video.thumbUrl ? (
                            <img src={video.thumbUrl} alt="" />
                          ) : (
                            <Film size={15} className="text-[#a5aeaa]" aria-hidden="true" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <div className={styles.postTitle}>{video.title}</div>
                          <div className={styles.postSub}>
                            {video.at && <span>{relativeTime(video.at)}</span>}
                            <span className={styles.livePill}>Live</span>
                          </div>
                        </div>
                      </div>

                      <div className={`${styles.postMetaCol} text-xs text-[#a5aeaa] capitalize`}>
                        {video.subtitle}
                      </div>

                      <div className="flex items-center justify-end gap-2 text-sm font-semibold font-mono text-[#f3f5f4]">
                        <span>{formatCompact(video.views)}</span>
                        {video.url && (
                          <a
                            href={video.url}
                            target="_blank"
                            rel="noreferrer"
                            aria-label={`Open ${video.title}`}
                            className={styles.actionTextBtn}
                          >
                            <ExternalLink size={12} />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}

                  {recentRows.briefRows.length === 0 && recentRows.videoRows.length === 0 && (
                    <div className="rounded-xl border border-white/10 bg-[#141717] px-4 py-6 text-center text-sm text-[#6c7672]">
                      Add a recording or speak an edit direction above — your saved briefs and live posts appear here.
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
