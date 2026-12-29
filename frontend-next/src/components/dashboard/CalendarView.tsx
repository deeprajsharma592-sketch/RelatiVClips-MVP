"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  ExternalLink,
  Film,
  Loader2,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  ScheduledPost,
  SocialPlatform,
  createScheduledPost,
  immediateClipUrl,
  deleteScheduledPost,
  generateClipSocialCopy,
  publishScheduledPostNow,
  updateScheduledPost,
} from "@/lib/socials";
import { SOCIAL_AUTO_REFRESH_MS, type CalendarCache } from "@/lib/calendarCache";
import {
  POST_STATE_META,
  buildHeldCalendarItems,
  canRetry,
  isActivelyPublishing,
  needsClipReview,
  postState,
  summarizeDay,
  type ClipCopyrightCheck,
  type HeldClipCalendarItem,
  type PostState,
} from "@/lib/calendarPostState";
import { PlatformMark } from "./SocialAccountsView";
import YouTubePublishDialog, { type YouTubePublishClip } from "./YouTubePublishDialog";
import YouTubeUploadLimitNotice, { isYouTubeUploadLimitError } from "./YouTubeUploadLimitNotice";

const DARK_POST_STATE_STYLE: Record<PostState, { dot: string; badge: string }> = {
  published: {
    dot: "bg-emerald-400",
    badge: "bg-emerald-500/15 text-emerald-300 border-emerald-500/25",
  },
  partial: {
    dot: "bg-[#E8A849]",
    badge: "bg-[#E8A849]/15 text-[#E8A849] border-[#E8A849]/30",
  },
  failed: {
    dot: "bg-rose-400",
    badge: "bg-rose-500/15 text-rose-300 border-rose-500/25",
  },
  held: {
    dot: "bg-[#E8A849]",
    badge: "bg-[#E8A849]/15 text-[#E8A849] border-[#E8A849]/30",
  },
  waiting: {
    dot: "bg-[#E8A849]",
    badge: "bg-[#E8A849]/15 text-[#E8A849] border-[#E8A849]/30",
  },
  publishing: {
    dot: "bg-[#4D74FF] animate-pulse motion-reduce:animate-none",
    badge: "bg-[#4D74FF]/15 text-[#8BA6FF] border-[#4D74FF]/30",
  },
  scheduled: {
    dot: "bg-[#4D74FF]",
    badge: "bg-[#4D74FF]/15 text-[#8BA6FF] border-[#4D74FF]/30",
  },
  cancelled: {
    dot: "bg-[#F2EFE9]/35",
    badge: "bg-[#F2EFE9]/[0.06] text-[#F2EFE9]/55 border-[#F2EFE9]/12",
  },
};

const SOCIAL_PLATFORM_OPTIONS: Array<{
  id: SocialPlatform;
  label: string;
  shortLabel: string;
  accentClass: string;
}> = [
  {
    id: "instagram",
    label: "Instagram Reels",
    shortLabel: "Reels",
    accentClass: "bg-gradient-to-tr from-amber-500 via-pink-500 to-purple-600 text-white",
  },
  { id: "tiktok", label: "TikTok", shortLabel: "TikTok", accentClass: "bg-[#0B0C0E] text-[#F2EFE9] ring-1 ring-[#F2EFE9]/15" },
  { id: "linkedin", label: "LinkedIn", shortLabel: "LinkedIn", accentClass: "bg-[#0A66C2] text-white" },
  { id: "facebook", label: "Facebook Reels", shortLabel: "Facebook", accentClass: "bg-[#1877F2] text-white" },
];

// YouTube is deliberately absent: an upload needs a preview plus one explicit
// confirmation per clip, so it runs through YouTubePublishDialog, never a
// schedule or an auto-post toggle.
const CALENDAR_PLATFORMS = new Set<SocialPlatform>(
  SOCIAL_PLATFORM_OPTIONS.map((platform) => platform.id),
);

const EMPTY_POSTS: ScheduledPost[] = [];
const WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export interface CalendarClipOption {
  id: string;
  title: string;
  videoUrl: string;
  description?: string;
  hashtags?: string;
  thumb?: string;
  createdAt?: number;
  copyrightCheck?: ClipCopyrightCheck | null;
}

export interface PendingScheduleClip extends CalendarClipOption {
  compose?: boolean;
}

function nextSlot() {
  return new Date(Date.now() + 30 * 60000);
}

function toLocalDateInput(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function CalendarView({
  cache,
  onOpenSocials,
  availableClips = [],
  pendingClip = null,
  onPlacementDone,
  onClipCopyUpdated,
}: {
  cache: CalendarCache;
  onOpenSocials: (clip?: CalendarClipOption) => void;
  availableClips?: CalendarClipOption[];
  pendingClip?: PendingScheduleClip | null;
  onPlacementDone?: () => void;
  onClipCopyUpdated?: (clipId: string, copy: { description: string; hashtags: string; viral_title?: string }) => void;
}) {
  const [cursor, setCursor] = useState(() => new Date());
  const [accountData, setAccountData] = useState(cache.accounts.read);
  const [schedule, setSchedule] = useState(cache.schedule.read);
  const [accountError, setAccountError] = useState("");
  const [scheduleError, setScheduleError] = useState("");
  const error = accountError || scheduleError;
  const accounts = accountData?.accounts ?? [];
  const posts = schedule?.posts ?? EMPTY_POSTS;
  const resolvesClipIds = Boolean(schedule?.resolves_clip_ids);
  const loading = !accountData;
  const [revision, setRevision] = useState(0);
  const updatePosts = (update: (posts: ScheduledPost[]) => ScheduledPost[]) => {
    cache.updatePosts(update);
    setSchedule(cache.schedule.read());
    setRevision(n => n + 1);
  };

  // Placement mode: a clip was "taken" from the vault and is being carried
  // to a date on this calendar. Picking a day opens the setup popup.
  const [placing, setPlacing] = useState(Boolean(pendingClip));
  const [justPlacedKey, setJustPlacedKey] = useState<string | null>(null);

  // Schedule modal state
  const [isScheduleOpen, setIsScheduleOpen] = useState(Boolean(pendingClip?.compose));
  const [selectedClipId, setSelectedClipId] = useState<string>(pendingClip?.id || "");
  const [videoUrl, setVideoUrl] = useState("");
  const [title, setTitle] = useState(pendingClip?.title || "");
  const [caption, setCaption] = useState(pendingClip?.description || "");
  const [hashtags, setHashtags] = useState(pendingClip?.hashtags || "");
  const [chosenPlatforms, setTargetPlatforms] = useState<SocialPlatform[] | null>(null);
  const allowed = accounts.filter(a => a.can_publish && CALENDAR_PLATFORMS.has(a.platform));
  const targetPlatforms = chosenPlatforms?.filter(p => allowed.some(a => a.platform === p))
    ?? (allowed.length === 1 ? [allowed[0].platform] : []);
  const [scheduleDate, setScheduleDate] = useState(() => toLocalDateInput(nextSlot()));
  const [scheduleTime, setScheduleTime] = useState(() => nextSlot().toTimeString().slice(0, 5));
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  // YouTube uploads: preview + one confirmation per clip, never a schedule.
  const [youtubeTarget, setYoutubeTarget] = useState<YouTubePublishClip | null>(null);
  const youtubeAccount = accounts.find(a => a.platform === "youtube" && a.can_publish);
  const openYouTubePublish = (clip?: CalendarClipOption | null) => {
    const target = clip ?? availableClips.find(c => c.id === selectedClipId) ?? pendingClip;
    if (!target || !youtubeAccount) return;
    setYoutubeTarget({
      id: target.id,
      title: target.title,
      videoUrl: target.videoUrl,
      description: target.description,
      hashtags: target.hashtags,
      thumb: target.thumb,
    });
  };

  // Selected date drawer / panel — clicking any date opens all uploads for that day
  const [selectedDayKey, setSelectedDayKey] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [retryingDay, setRetryingDay] = useState(false);

  // Post inspector modal
  const [activePost, setActivePost] = useState<ScheduledPost | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [rescheduleTime, setRescheduleTime] = useState("");
  const [postBusy, setPostBusy] = useState(false);

  const [notice, setNotice] = useState("");
  const [postError, setPostError] = useState("");
  const [generatingCopy, setGeneratingCopy] = useState(false);
  const [copyCache, setCopyCache] = useState<Record<string, { description: string; hashtags: string; viral_title?: string }>>({});
  const userEditedTitleRef = useRef(false);
  const userEditedCaptionRef = useRef(false);
  const userEditedHashtagsRef = useRef(false);
  const copyRequestGenRef = useRef(0);
  const requestedCopyIdsRef = useRef(new Set<string>());
  const openSocials = () => onOpenSocials(availableClips.find(c => c.id === selectedClipId) || pendingClip || undefined);

  const requestClipCopy = useCallback(async (
    clipId: string,
    opts?: { force?: boolean; clipTitle?: string; clipCaption?: string }
  ) => {
    if (!clipId) return;
    const force = Boolean(opts?.force);
    if (!force && requestedCopyIdsRef.current.has(clipId)) return;
    requestedCopyIdsRef.current.add(clipId);
    const generation = ++copyRequestGenRef.current;
    if (force) {
      userEditedTitleRef.current = false;
      userEditedCaptionRef.current = false;
      userEditedHashtagsRef.current = false;
      setGeneratingCopy(true);
    }
    try {
      const res = await generateClipSocialCopy(clipId, {
        force,
        title: opts?.clipTitle,
        caption: opts?.clipCaption,
      });
      if (copyRequestGenRef.current !== generation) return;
      const nextCopy = {
        description: (res.description || "").trim(),
        hashtags: (res.hashtags || "").trim(),
        viral_title: (res.viral_title || "").trim() || undefined,
      };
      setCopyCache((prev) => ({ ...prev, [clipId]: nextCopy }));
      if (!userEditedCaptionRef.current && nextCopy.description) {
        setCaption(nextCopy.description);
      }
      if (!userEditedHashtagsRef.current && nextCopy.hashtags) {
        setHashtags(nextCopy.hashtags);
      }
      if (!userEditedTitleRef.current && nextCopy.viral_title) {
        setTitle((cur) => {
          if (force) return nextCopy.viral_title || cur;
          if (!cur.trim() || cur.length === 40 || /^[a-z]/.test(cur) || cur === (opts?.clipTitle || "")) {
            return nextCopy.viral_title || cur;
          }
          return cur;
        });
      }
      onClipCopyUpdated?.(clipId, nextCopy);
    } catch {
      // Leave fields editable if AI copy endpoint is temporarily unreachable.
    } finally {
      if (copyRequestGenRef.current === generation) {
        setGeneratingCopy(false);
      }
    }
  }, [onClipCopyUpdated]);

  useEffect(() => {
    if (!isScheduleOpen || !selectedClipId) return;
    const needsDesc = !userEditedCaptionRef.current && !caption.trim();
    const needsTags = !userEditedHashtagsRef.current && !hashtags.trim();
    if (needsDesc || needsTags) {
      const clipObj = availableClips.find((c) => c.id === selectedClipId) || (pendingClip?.id === selectedClipId ? pendingClip : undefined);
      void requestClipCopy(selectedClipId, {
        clipTitle: clipObj?.title,
        clipCaption: clipObj?.description,
      });
    }
  }, [isScheduleOpen, selectedClipId, caption, hashtags, availableClips, pendingClip, requestClipCopy]);

  useEffect(() => {
    let active = true;
    void cache.accounts.refresh().then(data => {
      if (active) setAccountData(data);
    }).catch(() => {
      if (active) setAccountError("Could not refresh social accounts.");
    });
    return () => { active = false; };
  }, [cache]);

  // Refresh independently of account latency. Schedule the next poll only
  // after this one finishes, and never overwrite a more recent local edit.
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    async function refresh() {
      let failed = false;
      try {
        const result = await cache.schedule.refresh();
        if (!active) return;
        if (result === cache.schedule.read()) {
          setSchedule(result);
          setScheduleError("");
          setActivePost(current => current && (result.posts.find(p => p.id === current.id) || null));
        }
      } catch {
        failed = true;
        if (active) setScheduleError("Could not refresh the calendar. Retrying…");
      }
      if (!active) return;
      const current = cache.schedule.read()?.posts;
      const busy = current?.some(p => isActivelyPublishing(p));
      const pending = current?.some(p => p.status === "scheduled" || p.status === "queued");
      const delay = busy || failed ? 4000 : pending ? 30000 : SOCIAL_AUTO_REFRESH_MS;
      timer = window.setTimeout(refresh, delay);
    }
    void refresh();
    return () => { active = false; window.clearTimeout(timer); };
  }, [cache, revision]);

  const cells = useMemo(() => {
    const year = cursor.getFullYear(),
      month = cursor.getMonth();
    const first = new Date(year, month, 1),
      start = new Date(year, month, 1 - first.getDay());
    return Array.from({ length: 42 }, (_, index) => {
      const day = new Date(start);
      day.setDate(start.getDate() + index);
      return day;
    });
  }, [cursor]);

  const postsByDay = useMemo(() => {
    const map = new Map<string, ScheduledPost[]>();
    for (const p of posts) {
      if (!p.scheduled_at) continue;
      const key = toLocalDateInput(new Date(p.scheduled_at));
      const arr = map.get(key) || [];
      arr.push(p);
      map.set(key, arr);
    }
    for (const entries of map.values()) {
      entries.sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at));
    }
    return map;
  }, [posts]);


  const anyConnected = accounts.some(a => a.can_publish);
  const paused = accounts.filter(a => targetPlatforms.includes(a.platform) && !a.auto_publish);

  const move = (amount: number) =>
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + amount, 1));
  const today = new Date();

  const openScheduleModal = (day?: Date) => {
    const soon = nextSlot();
    const date = day || soon;
    setScheduleDate(toLocalDateInput(date));
    setScheduleTime(toLocalDateInput(date) === toLocalDateInput(soon) ? soon.toTimeString().slice(0, 5) : "18:30");
    setModalError(null);
    if (pendingClip || !selectedClipId) {
      selectClip(pendingClip ?? availableClips[0]);
    }
    setIsScheduleOpen(true);
  };

  const togglePlatform = (p: SocialPlatform) => {
    setTargetPlatforms(targetPlatforms.includes(p) ? targetPlatforms.filter(item => item !== p) : [...targetPlatforms, p]);
  };

  const selectClip = (clip?: CalendarClipOption) => {
    userEditedTitleRef.current = false;
    userEditedCaptionRef.current = false;
    userEditedHashtagsRef.current = false;
    const cid = clip?.id || "";
    const cached = cid ? copyCache[cid] : undefined;
    setSelectedClipId(cid);
    setVideoUrl("");
    setTitle(cached?.viral_title || clip?.title || "");
    const initialDesc = (cached?.description || clip?.description || "").trim();
    const initialTags = (cached?.hashtags || clip?.hashtags || "").trim();
    setCaption(initialDesc);
    setHashtags(initialTags);
    if (cid && (!initialDesc || !initialTags)) {
      setGeneratingCopy(true);
      void requestClipCopy(cid, { clipTitle: cached?.viral_title || clip?.title, clipCaption: initialDesc });
    }
  };

  const handleCreateSchedule = async (publishNow: boolean) => {
    setModalError(null);
    if (!title.trim()) {
      setModalError("Please enter a post title.");
      return;
    }
    if (targetPlatforms.length === 0) {
      setModalError("Select at least one connected platform.");
      return;
    }
    if (!selectedClipId && !/^https:\/\//i.test(videoUrl.trim())) {
      setModalError("Select a clip or enter a public HTTPS video URL.");
      return;
    }
    const when = new Date(`${scheduleDate}T${scheduleTime}:00`);
    if (!publishNow && !(when.getTime() > new Date().getTime())) {
      setModalError("Select a future time or choose Publish now.");
      return;
    }
    if (!publishNow && paused.length) {
      setModalError("Enable Auto-post in Social accounts for the selected channels or choose Publish now.");
      return;
    }
    setSaving(true);
    try {
      let source = selectedClipId ? undefined : videoUrl.trim();
      if (publishNow && selectedClipId && !resolvesClipIds) {
        const cached = availableClips.find(c => c.id === selectedClipId)?.videoUrl;
        source = await immediateClipUrl(selectedClipId, cached);
      }
      const res = await createScheduledPost({
        clip_id: selectedClipId || undefined,
        video_url: source,
        title: title.trim(),
        caption: caption.trim(),
        hashtags: hashtags.trim() || undefined,
        platforms: targetPlatforms,
        scheduled_at: publishNow ? undefined : when.toISOString(),
        timezone_name: Intl.DateTimeFormat().resolvedOptions().timeZone,
        publish_now: publishNow,
      });
      updatePosts((prev) => [...prev, res.post]);
      setCursor(new Date(res.post.scheduled_at));
      setNotice(publishNow ? "" : "Post scheduled for " + new Date(res.post.scheduled_at).toLocaleString());
      if (publishNow) openPostDetail(res.post);
      setSelectedClipId("");
      setVideoUrl("");
      setIsScheduleOpen(false);
      setTitle("");
      setCaption("");
      setHashtags("");
      if (placing) {
        setJustPlacedKey(toLocalDateInput(new Date(res.post.scheduled_at)));
        setPlacing(false);
        onPlacementDone?.();
        window.setTimeout(() => setJustPlacedKey(null), 2600);
      }
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Could not schedule post.");
    } finally {
      setSaving(false);
    }
  };

  const openPostDetail = (post: ScheduledPost) => {
    setPostError("");
    setActivePost(post);
    const dt = new Date(post.scheduled_at);
    setRescheduleDate(toLocalDateInput(dt));
    setRescheduleTime(
      `${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`
    );
  };

  const handleReschedule = async () => {
    if (!activePost) return;
    setPostError("");
    setPostBusy(true);
    try {
      const date = new Date(`${rescheduleDate}T${rescheduleTime}:00`);
      if (!(date > new Date())) throw new Error("Choose a future date and time.");
      const iso = date.toISOString();
      const res = await updateScheduledPost(activePost.id, { scheduled_at: iso });
      updatePosts((prev) => prev.map((p) => (p.id === activePost.id ? res.post : p)));
      setCursor(new Date(res.post.scheduled_at));
      setActivePost(res.post);
    } catch (err) {
      setPostError(err instanceof Error ? err.message : "Could not reschedule post.");
    } finally {
      setPostBusy(false);
    }
  };

  // Legacy failed rows cannot have their missing URL patched. Let the user
  // review the destination and clip before submitting a replacement.
  const activeState = activePost ? postState(activePost) : null;
  const missingMedia = activePost?.status === "failed" && !activePost.video_url &&
    activePost.error_message?.includes("A video URL or clip file is required to publish.");
  const reviewClip = activePost ? needsClipReview(activePost, resolvesClipIds) : false;

  const selectedDayDate = useMemo(() => {
    if (!selectedDayKey) return null;
    const [y, m, d] = selectedDayKey.split("-").map(Number);
    return new Date(y, m - 1, d);
  }, [selectedDayKey]);

  const heldByDay = useMemo(() => {
    const map = new Map<string, HeldClipCalendarItem[]>();
    for (const item of buildHeldCalendarItems(availableClips, posts)) {
      const key = toLocalDateInput(new Date(item.createdAt));
      const arr = map.get(key) || [];
      arr.push(item);
      map.set(key, arr);
    }
    return map;
  }, [availableClips, posts]);

  const selectedDayPosts = useMemo(
    () => (selectedDayKey ? postsByDay.get(selectedDayKey) || EMPTY_POSTS : EMPTY_POSTS),
    [selectedDayKey, postsByDay],
  );

  const selectedDayHeld = useMemo(
    () => (selectedDayKey ? heldByDay.get(selectedDayKey) || [] : []),
    [selectedDayKey, heldByDay],
  );

  const openManualUploadForClip = (clipId: string | null | undefined, fallback?: { title?: string; caption?: string; hashtags?: string | null }) => {
    const clip = clipId ? availableClips.find((c) => c.id === clipId) : undefined;
    const soon = nextSlot();
    setScheduleDate(toLocalDateInput(soon));
    setScheduleTime(soon.toTimeString().slice(0, 5));
    setModalError(null);
    if (allowed.some((a) => a.platform === "youtube") && clip) {
      openYouTubePublish(clip);
      return;
    }
    if (clip) {
      selectClip(clip);
    } else {
      setSelectedClipId(clipId || "");
      setVideoUrl("");
      setTitle(fallback?.title || "");
      setCaption(fallback?.caption || "");
      setHashtags(fallback?.hashtags || "");
    }
    setSelectedDayKey(null);
    setActivePost(null);
    setIsScheduleOpen(true);
  };

  const retrySinglePost = async (post: ScheduledPost) => {
    setPostError("");
    setRetryingId(post.id);
    try {
      const res = await publishScheduledPostNow(post.id);
      updatePosts((prev) => prev.map((p) => (p.id === post.id ? res.post : p)));
      setNotice(`Retrying "${post.title}" now.`);
    } catch (err) {
      setPostError(err instanceof Error ? err.message : "Could not retry upload.");
    } finally {
      setRetryingId(null);
    }
  };

  const retryFailedForSelectedDay = async () => {
    const retryable = selectedDayPosts.filter((p) => canRetry(p, resolvesClipIds));
    if (!retryable.length) return;
    setPostError("");
    setRetryingDay(true);
    let queued = 0;
    let firstErr = "";
    for (const post of retryable) {
      try {
        const res = await publishScheduledPostNow(post.id);
        updatePosts((prev) => prev.map((p) => (p.id === post.id ? res.post : p)));
        queued += 1;
      } catch (err) {
        if (!firstErr) firstErr = err instanceof Error ? err.message : "Could not retry upload.";
      }
    }
    setRetryingDay(false);
    if (queued > 0) setNotice(`Queued ${queued} of ${retryable.length} uploads to retry now.`);
    if (firstErr) setPostError(firstErr);
  };

  const handlePublishNow = async () => {
    if (!activePost) return;
    setPostError("");
    if (reviewClip) {
      const clip = availableClips.find(c => c.id === activePost.clip_id);
      setSelectedClipId(clip?.id || "");
      setVideoUrl("");
      setTitle(activePost.title);
      setCaption(activePost.caption);
      setHashtags(activePost.hashtags || "");
      setTargetPlatforms(activePost.platforms.filter(platform =>
        accounts.some(a => a.platform === platform && a.can_publish)));
      setModalError(clip ? null : "Select the clip again or enter its public HTTPS link.");
      setActivePost(null);
      setIsScheduleOpen(true);
      return;
    }
    setPostBusy(true);
    try {
      const res = await publishScheduledPostNow(activePost.id);
      updatePosts((prev) => prev.map((p) => (p.id === activePost.id ? res.post : p)));
      setCursor(new Date(res.post.scheduled_at));
      setActivePost(res.post);
    } catch (err) {
      setPostError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setPostBusy(false);
    }
  };

  const handleDeletePost = async () => {
    if (!activePost) return;
    setPostError("");
    setPostBusy(true);
    try {
      await deleteScheduledPost(activePost.id);
      updatePosts((prev) => prev.filter((p) => p.id !== activePost.id));
      setActivePost(null);
    } catch (err) {
      setPostError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setPostBusy(false);
    }
  };

  return (
    <div className="space-y-5 pb-16">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#F2EFE9]">
            Publishing calendar
          </h1>
          <p className="mt-1 text-xs text-[#F2EFE9]/62">
            Schedule posts for Instagram, TikTok, LinkedIn and Facebook. YouTube
            uploads are previewed and confirmed one clip at a time.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={openSocials}
            className="flex h-9 items-center gap-2 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3 text-xs font-medium text-[#F2EFE9]/80 transition hover:border-[#F2EFE9]/22 hover:text-[#F2EFE9] cursor-pointer tabular-nums focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <span
              className={`h-2 w-2 rounded-full ${anyConnected ? "bg-emerald-400" : "bg-[#F2EFE9]/25"}`}
            />
            <span>{loading ? (accountError ? "Manage accounts" : "Checking accounts…") : anyConnected ? `${accounts.length} connected` : "No accounts connected"}</span>
          </button>

          <button
            type="button"
            onClick={() => openScheduleModal()}
            className="flex h-9 items-center gap-2 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <Plus size={14} />
            <span>Schedule post</span>
          </button>
        </div>
      </div>

      {/* Prompt when no account is connected */}
      {!loading && !anyConnected && !isScheduleOpen && (
        <div className="flex flex-col gap-3 rounded-xl border border-[#4D74FF]/30 bg-[#4D74FF]/12 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5 text-xs font-medium text-[#F2EFE9]">
            <span className="h-2 w-2 rounded-full bg-[#4D74FF]" />
            <span>
              Connect a social account to schedule and auto-publish clips.
            </span>
          </div>
          <button
            type="button"
            onClick={openSocials}
            className="h-8 shrink-0 rounded-md bg-[#4D74FF] px-3 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            Connect an account
          </button>
        </div>
      )}

      {notice && (
        <p role="status" className="rounded-lg border border-emerald-500/25 bg-emerald-500/12 px-4 py-2 text-xs font-medium text-emerald-300">
          {notice}
        </p>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/25 bg-rose-500/15 px-4 py-2.5 text-xs font-medium text-rose-300">
          {error}
        </div>
      )}

      {/* Placement banner — a clip was carried here from the vault */}
      {placing && pendingClip && (
        <div className="flex items-center gap-3 rounded-xl border border-[#4D74FF]/35 bg-[#4D74FF]/14 px-4 py-3 shadow-[0_12px_32px_-12px_rgba(77,116,255,0.35)]">
          {pendingClip.thumb ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={pendingClip.thumb}
              alt=""
              className="h-16 w-9 shrink-0 rounded-md object-cover ring-2 ring-[#4D74FF] ring-offset-1 ring-offset-[#15171C]"
            />
          ) : (
            <span className="grid h-16 w-9 shrink-0 place-items-center rounded-md bg-[#4D74FF]/20 text-[#8BA6FF]">
              <Film size={16} />
            </span>
          )}
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-[#F2EFE9]">
              Placing: {pendingClip.title}
            </p>
            <p className="text-[11px] text-[#F2EFE9]/68">
              Pick any date below, set a time, then fill in the title &amp; description.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setPlacing(false);
              onPlacementDone?.();
            }}
            aria-label="Cancel placement"
            className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-[#F2EFE9]/65 transition hover:bg-[#1D2028] hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {/* Calendar Grid */}
      <div className="overflow-hidden rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] shadow-[0_2px_12px_rgba(0,0,0,0.3)]">
        <div className="flex h-14 items-center justify-between border-b border-[#F2EFE9]/[0.08] px-4">
          <button
            type="button"
            onClick={() => move(-1)}
            aria-label="Previous month"
            className="grid h-8 w-8 place-items-center rounded-md border border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9]/75 transition hover:border-[#F2EFE9]/20 hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <ChevronLeft size={15} />
          </button>
          <div className="flex items-center gap-3">
            {!schedule && !scheduleError && (
              <span role="status"><Loader2 size={14} className="animate-spin motion-reduce:animate-none text-[#4D74FF]" /><span className="sr-only">Loading posts</span></span>
            )}
            <b className="text-sm font-semibold text-[#F2EFE9]">
              {cursor.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
            </b>
            <button
              type="button"
              onClick={() => setCursor(new Date())}
              className="rounded border border-[#F2EFE9]/10 bg-[#1D2028] px-2 py-0.5 text-[10px] font-medium text-[#F2EFE9]/75 transition hover:border-[#F2EFE9]/20 hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            >
              Today
            </button>
          </div>
          <button
            type="button"
            onClick={() => move(1)}
            aria-label="Next month"
            className="grid h-8 w-8 place-items-center rounded-md border border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9]/75 transition hover:border-[#F2EFE9]/20 hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <ChevronRight size={15} />
          </button>
        </div>

        <div className="grid grid-cols-7 border-b border-[#F2EFE9]/[0.08]">
          {WEEK.map((day) => (
            <div key={day} className="py-3 text-center text-[10px] font-semibold uppercase tracking-wider text-[#F2EFE9]/50">
              {day}
            </div>
          ))}
        </div>

        <div className="@container grid grid-cols-7">
          {cells.map((day) => {
            const inMonth = day.getMonth() === cursor.getMonth();
            const isToday = day.toDateString() === today.toDateString();
            const key = toLocalDateInput(day);
            const dayPosts = postsByDay.get(key) || [];
            const dayHeld = heldByDay.get(key) || [];
            const totalItems = dayPosts.length + dayHeld.length;
            const isSelected = selectedDayKey === key;
            const summary = totalItems > 0 ? summarizeDay(dayPosts, today.getTime(), dayHeld.length) : null;
            const visiblePosts = dayPosts.slice(0, 2);
            const visibleHeld = visiblePosts.length < 2 ? dayHeld.slice(0, 2 - visiblePosts.length) : [];
            const overflowCount = totalItems - visiblePosts.length - visibleHeld.length;
            return (
              <div
                key={key}
                role="button"
                tabIndex={0}
                aria-label={`${day.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}, ${totalItems} ${totalItems === 1 ? "upload" : "uploads"}`}
                onClick={() => {
                  if (placing) {
                    openScheduleModal(day);
                  } else {
                    setPostError("");
                    setSelectedDayKey(key);
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    if (placing) openScheduleModal(day);
                    else {
                      setPostError("");
                      setSelectedDayKey(key);
                    }
                  }
                }}
                className={`group min-w-0 h-24 @min-[700px]:h-32 border-b border-r border-[#F2EFE9]/[0.07] p-1 @min-[700px]:p-2 text-left align-top transition cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#4D74FF] ${
                  isSelected
                    ? "bg-[#4D74FF]/12 ring-1 ring-inset ring-[#4D74FF]/45"
                    : "hover:bg-[#1D2028]/70"
                } ${inMonth ? "text-[#F2EFE9]/85" : "text-[#F2EFE9]/30"}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span
                    className={`inline-grid h-6 min-w-6 place-items-center rounded-full px-1 text-[11px] tabular-nums ${
                      isToday ? "bg-[#4D74FF] font-semibold text-[#F2EFE9]" : ""
                    }`}
                  >
                    {day.getDate()}
                  </span>
                  {summary && (
                    <div className="ml-auto flex items-center gap-1 text-[10px] tabular-nums">
                      {summary.failed > 0 && (
                        <span
                          className="inline-flex items-center gap-0.5 rounded bg-rose-500/15 px-1 py-0.5 font-semibold text-rose-300"
                          title={`${summary.failed} failed`}
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                          {summary.failed}
                        </span>
                      )}
                      {summary.held > 0 && (
                        <span
                          className="inline-flex items-center gap-0.5 rounded bg-[#E8A849]/15 px-1 py-0.5 font-semibold text-[#E8A849]"
                          title={`${summary.held} held for copyright review`}
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-[#E8A849]" />
                          {summary.held}
                        </span>
                      )}
                      {summary.waiting > 0 && (
                        <span
                          className="hidden @min-[700px]:inline-flex items-center gap-0.5 rounded bg-[#E8A849]/15 px-1 py-0.5 font-semibold text-[#E8A849]"
                          title={`${summary.waiting} waiting to retry`}
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-[#E8A849]" />
                          {summary.waiting}
                        </span>
                      )}
                      {summary.published > 0 && (
                        <span
                          className="hidden @min-[700px]:inline-flex items-center gap-0.5 rounded bg-emerald-500/15 px-1 py-0.5 font-semibold text-emerald-300"
                          title={`${summary.published} published`}
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                          {summary.published}
                        </span>
                      )}
                      {totalItems > 0 && summary.failed === 0 && summary.held === 0 && summary.waiting === 0 && summary.published === 0 && (
                        <span className="text-[#F2EFE9]/55">{totalItems}</span>
                      )}
                    </div>
                  )}
                </div>

                {totalItems > 0 && (
                  <div className="mt-1.5 space-y-1">
                    {visiblePosts.map((post) => {
                      const timeStr = new Date(post.scheduled_at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      });
                      const state = postState(post);
                      const meta = POST_STATE_META[state];
                      const style = DARK_POST_STATE_STYLE[state];
                      const justPlaced =
                        justPlacedKey === key && post.status === "scheduled";
                      return (
                        <div
                          key={post.id}
                          title={`${post.title} · ${timeStr} · ${meta.label}`}
                          className={`flex h-5 @min-[700px]:h-6 w-full items-center gap-1.5 rounded border px-1.5 text-left text-[10px] font-medium text-[#F2EFE9] ${
                            justPlaced
                              ? "border-[#4D74FF] bg-[#4D74FF]/18 ring-2 ring-[#4D74FF]/40 animate-pulse motion-reduce:animate-none"
                              : state === "failed"
                                ? "border-rose-500/30 bg-rose-500/15"
                                : state === "held"
                                  ? "border-[#E8A849]/30 bg-[#E8A849]/15"
                                  : "border-[#F2EFE9]/10 bg-[#1D2028]"
                          }`}
                        >
                          <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${style.dot}`} />
                          <span className="truncate flex-1 font-medium">{post.title}</span>
                          <span className="hidden @min-[700px]:inline text-[9px] whitespace-nowrap text-[#F2EFE9]/55 tabular-nums shrink-0">{timeStr}</span>
                        </div>
                      );
                    })}
                    {visibleHeld.map((item) => (
                      <div
                        key={`held-${item.id}`}
                        title={`${item.title} · Held for copyright review`}
                        className="flex h-5 @min-[700px]:h-6 w-full items-center gap-1.5 rounded border border-[#E8A849]/30 bg-[#E8A849]/15 px-1.5 text-left text-[10px] font-medium text-[#F2EFE9]"
                      >
                        <span className="h-1.5 w-1.5 rounded-full shrink-0 bg-[#E8A849]" />
                        <span className="truncate flex-1 font-medium">{item.title}</span>
                        <span className="hidden @min-[700px]:inline text-[9px] whitespace-nowrap text-[#E8A849] shrink-0">Held</span>
                      </div>
                    ))}
                    {overflowCount > 0 && (
                      <div className="px-1 text-[10px] font-semibold text-[#8BA6FF] tabular-nums">
                        +{overflowCount} more
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Day Uploads Modal — opens when clicking any date */}
      {selectedDayKey && selectedDayDate && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-[#07080B]/80 p-4 backdrop-blur-md"
          onClick={() => setSelectedDayKey(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Uploads for ${selectedDayDate.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" })}`}
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-[#F2EFE9]/10 bg-[#0E0F12] text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.68)]"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#F2EFE9]/[0.08] bg-[#15171C] px-5 py-4">
              <div>
                <h2 className="text-base font-semibold tracking-[-0.02em] text-[#F2EFE9]">
                  {selectedDayDate.toLocaleDateString(undefined, {
                    weekday: "long",
                    month: "long",
                    day: "numeric",
                    year: "numeric",
                  })}
                </h2>
                <p className="mt-0.5 text-xs text-[#F2EFE9]/60 tabular-nums">
                  {selectedDayPosts.length + selectedDayHeld.length === 0
                    ? "No uploads scheduled for this date."
                    : [
                        selectedDayPosts.length > 0 && `${selectedDayPosts.length} ${selectedDayPosts.length === 1 ? "upload" : "uploads"}`,
                        selectedDayHeld.length > 0 && `${selectedDayHeld.length} held for copyright review`,
                      ].filter(Boolean).join(" · ")}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {selectedDayPosts.some((p) => canRetry(p, resolvesClipIds)) && (
                  <button
                    type="button"
                    disabled={retryingDay}
                    onClick={retryFailedForSelectedDay}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3 text-xs font-semibold text-[#F2EFE9] transition hover:border-[#4D74FF] hover:text-[#8BA6FF] disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    {retryingDay ? <Loader2 size={12} className="animate-spin motion-reduce:animate-none" /> : <RefreshCw size={12} />}
                    <span>Retry failed</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    const d = selectedDayDate;
                    setSelectedDayKey(null);
                    openScheduleModal(d);
                  }}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#4D74FF] px-3 text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  <Plus size={13} />
                  <span>Schedule post</span>
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedDayKey(null)}
                  aria-label="Close day uploads"
                  className="grid h-8 w-8 place-items-center rounded-md text-[#F2EFE9]/60 transition hover:bg-[#1D2028] hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            {postError && (
              <div className="border-b border-rose-500/25 bg-rose-500/15 px-5 py-2.5 text-xs font-medium text-rose-300">
                {postError}
              </div>
            )}

            <div className="flex-1 overflow-y-auto p-4 sm:p-5">
              {selectedDayPosts.length === 0 && selectedDayHeld.length === 0 ? (
                <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#F2EFE9]/15 bg-[#15171C] px-6 py-12 text-center">
                  <p className="text-sm font-medium text-[#F2EFE9]">Nothing scheduled on this day</p>
                  <p className="mt-1 text-xs text-[#F2EFE9]/60">
                    Schedule a clip from your Clip Vault or paste a video link.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      const d = selectedDayDate;
                      setSelectedDayKey(null);
                      openScheduleModal(d);
                    }}
                    className="mt-4 inline-flex h-9 items-center gap-1.5 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    <Plus size={13} />
                    <span>Schedule post for {selectedDayDate.toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span>
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {selectedDayPosts.map((post) => {
                    const state = postState(post);
                    const meta = POST_STATE_META[state];
                    const style = DARK_POST_STATE_STYLE[state];
                    const timeStr = new Date(post.scheduled_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    });
                    const ytUrl = post.publish_results?.youtube?.post_url;
                    const retryable = canRetry(post, resolvesClipIds);
                    return (
                      <div
                        key={post.id}
                        className="rounded-lg border border-[#F2EFE9]/[0.08] bg-[#15171C] p-3.5 transition hover:border-[#F2EFE9]/18"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${style.badge}`}
                              >
                                <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
                                {meta.label}
                              </span>
                              <span className="text-[11px] font-medium text-[#F2EFE9]/58 tabular-nums">
                                {timeStr}
                              </span>
                              <div className="flex items-center gap-1">
                                {post.platforms.map((p) => (
                                  <span
                                    key={p}
                                    className="inline-flex items-center gap-1 rounded border border-[#F2EFE9]/10 bg-[#1D2028] px-1.5 py-0.5 text-[10px] font-medium capitalize text-[#F2EFE9]/75"
                                  >
                                    <PlatformMark platform={p} compact />
                                    <span>{p}</span>
                                  </span>
                                ))}
                              </div>
                            </div>
                            <h3 className="mt-2 text-sm font-semibold text-[#F2EFE9] leading-snug">
                              {post.title}
                            </h3>
                            {post.error_message && (state === "failed" || state === "waiting" || state === "partial" || state === "held") && (
                              <div
                                className={`mt-2 flex items-start gap-2 rounded-md border px-2.5 py-2 text-[11px] leading-relaxed ${
                                  state === "waiting" || state === "held"
                                    ? "border-[#E8A849]/30 bg-[#E8A849]/12 text-[#E8A849]"
                                    : "border-rose-500/25 bg-rose-500/15 text-rose-300"
                                }`}
                              >
                                <AlertCircle size={13} className="mt-0.5 shrink-0" />
                                <span>{post.error_message}</span>
                              </div>
                            )}
                          </div>

                          <div className="flex shrink-0 items-center gap-1.5">
                            {state === "held" && (
                              <button
                                type="button"
                                onClick={() => openManualUploadForClip(post.clip_id, {
                                  title: post.title, caption: post.caption, hashtags: post.hashtags,
                                })}
                                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#4D74FF] px-2.5 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                              >
                                <Send size={12} />
                                <span>Upload manually</span>
                              </button>
                            )}
                            {ytUrl && (
                              <a
                                href={ytUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex h-8 items-center gap-1 rounded-md border border-emerald-500/25 bg-emerald-500/15 px-2.5 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/25 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                              >
                                <span>Watch</span>
                                <ExternalLink size={11} />
                              </a>
                            )}
                            {retryable && (
                              <button
                                type="button"
                                disabled={retryingId === post.id || retryingDay}
                                onClick={() => retrySinglePost(post)}
                                className="inline-flex h-8 items-center gap-1 rounded-md bg-[#4D74FF] px-2.5 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                              >
                                {retryingId === post.id ? (
                                  <Loader2 size={12} className="animate-spin motion-reduce:animate-none" />
                                ) : (
                                  <RefreshCw size={12} />
                                )}
                                <span>Retry</span>
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => openPostDetail(post)}
                              className="inline-flex h-8 items-center rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-2.5 text-xs font-medium text-[#F2EFE9]/85 transition hover:border-[#F2EFE9]/22 hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                            >
                              Details
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                  {selectedDayHeld.map((item) => (
                    <div
                      key={`held-card-${item.id}`}
                      className="rounded-lg border border-[#E8A849]/30 bg-[#15171C] p-3.5"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${DARK_POST_STATE_STYLE.held.badge}`}
                            >
                              <span className={`h-1.5 w-1.5 rounded-full ${DARK_POST_STATE_STYLE.held.dot}`} />
                              {item.reported ? "Copyright claim reported" : "Held · Copyright review"}
                            </span>
                            <span className="inline-flex items-center gap-1 rounded border border-[#F2EFE9]/10 bg-[#1D2028] px-1.5 py-0.5 text-[10px] font-medium text-[#F2EFE9]/75">
                              <PlatformMark platform="youtube" compact />
                              <span>YouTube</span>
                            </span>
                          </div>
                          <h3 className="mt-2 text-sm font-semibold text-[#F2EFE9] leading-snug">
                            {item.title}
                          </h3>
                          <div className="mt-2 flex items-start gap-2 rounded-md border border-[#E8A849]/30 bg-[#E8A849]/12 px-2.5 py-2 text-[11px] leading-relaxed text-[#E8A849]">
                            <AlertCircle size={13} className="mt-0.5 shrink-0" />
                            <div>
                              <p className="font-semibold">Automatic YouTube upload was held:</p>
                              <ul className="mt-0.5 list-disc pl-4 space-y-0.5 text-[#F2EFE9]/80">
                                {item.reasons.map((reason) => (
                                  <li key={reason}>{reason}</li>
                                ))}
                              </ul>
                            </div>
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openManualUploadForClip(item.id, { title: item.title })}
                            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#4D74FF] px-3 text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                          >
                            <Send size={12} />
                            <span>Upload manually</span>
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <p className="flex items-center gap-2 text-[11px] text-[#F2EFE9]/50">
        <Clock3 size={13} />
        Times use your device timezone: {Intl.DateTimeFormat().resolvedOptions().timeZone}
      </p>

      {/* Schedule New Post Modal */}
      {isScheduleOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080B]/80 p-4 backdrop-blur-md">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="schedule-modal-title"
            className="w-full max-w-lg rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-6 text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.68)] max-h-[90vh] overflow-y-auto"
          >
            <div className="flex items-center justify-between border-b border-[#F2EFE9]/[0.08] pb-3.5">
              <h3 id="schedule-modal-title" className="text-sm font-semibold text-[#F2EFE9]">
                {placing ? "Publish or schedule clip" : "Schedule post"}
              </h3>
              <button
                type="button"
                aria-label="Close"
                onClick={() => {
                  setIsScheduleOpen(false);
                  if (placing) {
                    setPlacing(false);
                    onPlacementDone?.();
                  }
                }}
                className="rounded-md p-1 text-[#F2EFE9]/60 transition hover:bg-[#1D2028] hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <X size={16} />
              </button>
            </div>

            <div className="mt-4 space-y-4">
              {loading ? <p role="status" className="text-xs text-[#F2EFE9]/62">{accountError || "Loading social accounts…"}</p> : (
                <div className="flex items-center justify-between gap-3 text-xs text-[#F2EFE9]/70">
                  <span>{anyConnected ? "Choose where to publish." : "Connect an account with publishing access first."}</span>
                  <button type="button" onClick={openSocials} className="shrink-0 font-semibold text-[#8BA6FF] hover:text-[#4D74FF] hover:underline cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded">
                    {anyConnected ? "Manage accounts" : "Connect an account"}
                  </button>
                </div>
              )}
              {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
              {paused.length > 0 && <p className="rounded-md border border-[#E8A849]/30 bg-[#E8A849]/12 px-3 py-2 text-xs text-[#E8A849]">Auto-post is off for {paused.map(a => a.handle).join(", ")}. Enable it in Social accounts to schedule, or publish now.</p>}
              {/* Target platforms */}
              <div>
                <label className="mb-1.5 block text-[11px] font-medium text-[#F2EFE9]/70">
                  Platforms
                </label>
                <div className="grid grid-cols-2 gap-2.5">
                  {SOCIAL_PLATFORM_OPTIONS.map((option) => {
                    const account = accounts.find((a) => a.platform === option.id);
                    const selected = targetPlatforms.includes(option.id);
                    return (
                      <button
                        key={option.id}
                        type="button"
                        disabled={!account?.can_publish}
                        aria-pressed={selected}
                        onClick={() => togglePlatform(option.id)}
                        className={`flex items-center justify-between rounded-lg border p-2.5 text-left text-xs transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                          !account?.can_publish
                            ? "border-[#F2EFE9]/[0.06] bg-[#0E0F12]/60 text-[#F2EFE9]/35 cursor-not-allowed"
                            : selected
                              ? "border-[#4D74FF] bg-[#4D74FF]/14 text-[#F2EFE9] ring-1 ring-[#4D74FF]/30 cursor-pointer"
                              : "border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9]/75 hover:border-[#F2EFE9]/20 cursor-pointer"
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`flex h-6 w-6 items-center justify-center rounded shrink-0 ${option.accentClass}`}
                          >
                            <PlatformMark platform={option.id} compact />
                          </span>
                          <div className="min-w-0">
                            <div className="font-medium truncate">{option.label}</div>
                            <div className="text-[10px] text-[#F2EFE9]/50 truncate">
                              {account ? account.can_publish ? account.handle : "Reconnect to publish" : "Not connected"}
                            </div>
                          </div>
                        </div>
                        {selected && (
                          <CheckCircle2 size={14} className="text-emerald-400 shrink-0" />
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* YouTube is not part of a schedule. Each upload is previewed
                  and confirmed individually so the creator controls what goes live. */}
              {youtubeAccount && (
                <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-[#F2EFE9]">YouTube Shorts</p>
                      <p className="mt-0.5 text-[10px] leading-snug text-[#F2EFE9]/65">
                        Preview the clip, check the title and description, then confirm this one
                        upload to {youtubeAccount.handle || youtubeAccount.name}. Nothing is posted
                        on a schedule.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openYouTubePublish()}
                      disabled={!selectedClipId && !pendingClip}
                      className="h-8 shrink-0 rounded-md bg-[#4D74FF] px-3 text-[11px] font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] disabled:opacity-45 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                    >
                      Preview &amp; publish
                    </button>
                  </div>
                </div>
              )}

              {/* Selected clip preview (when publishing a chosen clip) or clip selector */}
              {placing && selectedClipId ? (() => {
                const chosen = availableClips.find((c) => c.id === selectedClipId)
                  || (pendingClip?.id === selectedClipId ? pendingClip : undefined);
                return chosen ? (
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                      Selected clip
                    </label>
                    <div className="flex items-center gap-3 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] p-2.5">
                      {chosen.thumb ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={chosen.thumb}
                          alt=""
                          className="h-12 w-7 shrink-0 rounded object-cover"
                        />
                      ) : (
                        <span className="grid h-12 w-7 shrink-0 place-items-center rounded bg-[#0E0F12] text-[#F2EFE9]/55">
                          <Film size={14} />
                        </span>
                      )}
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-semibold text-[#F2EFE9]">
                          {chosen.title}
                        </p>
                        <p className="text-[10px] text-[#F2EFE9]/55">
                          Ready to publish or schedule
                        </p>
                      </div>
                    </div>
                  </div>
                ) : null;
              })() : availableClips.length > 0 && (
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    Select generated clip
                  </label>
                  <select
                    aria-label="Select generated clip"
                    value={selectedClipId}
                    onChange={(e) => selectClip(availableClips.find(clip => clip.id === e.target.value))}
                    className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                  >
                    <option value="" className="bg-[#15171C] text-[#F2EFE9]">Custom video URL...</option>
                    {availableClips.map((c) => (
                      <option key={c.id} value={c.id} className="bg-[#15171C] text-[#F2EFE9]">
                        {c.title}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {!selectedClipId && (
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    Video URL (MP4 / public clip URL)
                  </label>
                  <div className="relative">
                    <Film size={13} className="absolute left-3 top-2.5 text-[#F2EFE9]/40" />
                    <input
                      type="text"
                      value={videoUrl}
                      onChange={(e) => setVideoUrl(e.target.value)}
                      placeholder="https://..."
                      className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] pl-8 pr-3 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none"
                    />
                  </div>
                </div>

              )}
              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                  Title
                </label>
                <input
                  type="text"
                  value={title}
                  maxLength={200}
                  onChange={(e) => {
                    userEditedTitleRef.current = true;
                    setTitle(e.target.value);
                  }}
                  placeholder="Clip title for YouTube Shorts..."
                  className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none"
                />
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <label className="block text-[11px] font-medium text-[#F2EFE9]/70">
                    Description
                  </label>
                  {selectedClipId && (
                    <button
                      type="button"
                      disabled={generatingCopy}
                      onClick={() => {
                        void requestClipCopy(selectedClipId, { force: true, clipTitle: title });
                      }}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-[#8BA6FF] hover:text-[#4D74FF] hover:underline disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
                    >
                      {generatingCopy ? <Loader2 size={11} className="animate-spin motion-reduce:animate-none" /> : <Sparkles size={11} />}
                      <span>{generatingCopy ? "Writing..." : "Auto-write with AI"}</span>
                    </button>
                  )}
                </div>
                <textarea
                  aria-label="Description"
                  rows={3}
                  value={caption}
                  onChange={(e) => {
                    userEditedCaptionRef.current = true;
                    setCaption(e.target.value);
                  }}
                  placeholder={generatingCopy ? "Writing a crisp description for this clip..." : "Post description (or edit your own)..."}
                  className="w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] p-2.5 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none resize-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    Date
                  </label>
                  <input
                    type="date"
                    min={toLocalDateInput(today)}
                    value={scheduleDate}
                    onChange={(e) => setScheduleDate(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] tabular-nums focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    Time
                  </label>
                  <input
                    type="time"
                    value={scheduleTime}
                    onChange={(e) => setScheduleTime(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] tabular-nums focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                  Hashtags
                </label>
                <input
                  type="text"
                  aria-label="Hashtags"
                  value={hashtags}
                  onChange={(e) => {
                    userEditedHashtagsRef.current = true;
                    setHashtags(e.target.value);
                  }}
                  placeholder="#Topic #Subtopic #KeyMoment"
                  className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 font-mono focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none"
                />
              </div>

              {modalError && (
                <p className="rounded-md border border-rose-500/25 bg-rose-500/15 px-3 py-2 text-[11px] font-medium text-rose-300">
                  {modalError}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={saving || loading || !anyConnected}
                  onClick={() => handleCreateSchedule(true)}
                  className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3.5 text-xs font-medium text-[#F2EFE9] transition hover:border-[#F2EFE9]/22 hover:bg-[#242833] disabled:opacity-45 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  <Send size={13} />
                  <span>Publish now</span>
                </button>
                <button
                  type="button"
                  disabled={saving || loading || !anyConnected}
                  onClick={() => handleCreateSchedule(false)}
                  className="inline-flex h-9 items-center gap-2 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] disabled:opacity-45 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  {saving && <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />}
                  <span>Save to calendar</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Existing Post Detail Modal */}
      {activePost && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080B]/80 p-4 backdrop-blur-md">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="post-detail-title"
            className="w-full max-w-md rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-6 text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.68)] space-y-4"
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#F2EFE9]/[0.08] pb-3.5">
              <div className="min-w-0">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                    activeState
                      ? DARK_POST_STATE_STYLE[activeState].badge
                      : "border-[#F2EFE9]/12 bg-[#1D2028] text-[#F2EFE9]/65"
                  }`}
                >
                  {activeState && (
                    <span className={`h-1.5 w-1.5 rounded-full ${DARK_POST_STATE_STYLE[activeState].dot}`} />
                  )}
                  {activeState ? POST_STATE_META[activeState].label : activePost.status}
                </span>
                <h3 id="post-detail-title" className="mt-1.5 truncate text-sm font-semibold text-[#F2EFE9]">{activePost.title}</h3>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setActivePost(null)}
                className="rounded-md p-1 text-[#F2EFE9]/60 transition hover:bg-[#1D2028] hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <X size={16} />
              </button>
            </div>

            {activePost.hashtags && <p className="text-xs font-mono text-[#F2EFE9]/55">{activePost.hashtags}</p>}
            {activePost.caption && (
              <p className="text-xs text-[#F2EFE9]/72 leading-relaxed">{activePost.caption}</p>
            )}

            <div className="flex flex-wrap gap-1.5">
              {activePost.platforms.map((p) => (
                <span
                  key={p}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#F2EFE9]/10 bg-[#1D2028] px-2.5 py-1 text-[11px] font-medium text-[#F2EFE9]"
                >
                  <PlatformMark platform={p} compact />
                  <span className="capitalize">{p}</span>
                </span>
              ))}
            </div>

            {postError && <p role="alert" className="text-xs text-rose-300">{postError}</p>}
            {activeState === "publishing" && (
              <p role="status" className="flex items-center gap-2 text-sm text-[#8BA6FF]"><Loader2 className="animate-spin motion-reduce:animate-none" size={15} />Publishing in the background. You can close this window.</p>
            )}
            {activeState === "waiting" && (
              <p role="status" className="text-xs text-[#E8A849] tabular-nums">
                Scheduled to retry automatically at {new Date(activePost.scheduled_at).toLocaleString()}.
              </p>
            )}
            {activePost.error_message && !missingMedia && (
              <div className="rounded-md border border-rose-500/25 bg-rose-500/15 px-3 py-2 text-[11px] font-medium text-rose-300">
                {activePost.error_message}
              </div>
            )}

            {missingMedia && (
              <p role="alert" className="text-sm text-rose-300">
                {reviewClip
                  ? "The video was missing from this upload. Review the clip and channel before creating a replacement post."
                  : "The video was missing from this upload. Publish now will retrieve it from your vault."}
              </p>
            )}
            {!missingMedia && activePost.publish_results && Object.keys(activePost.publish_results).length > 0 && (
              <div className="space-y-1.5 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12]/80 p-3 text-xs">
                {Object.entries(activePost.publish_results).map(([plat, res]) => (
                  <div key={plat} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="capitalize text-[#F2EFE9]/70">{plat}</span>
                      {res.post_url ? (
                        <a
                          href={res.post_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-emerald-300 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
                        >
                          <span>View post</span>
                          <ExternalLink size={11} />
                        </a>
                      ) : (
                        <span className={res.error ? "text-rose-300 text-[11px]" : "text-emerald-300 text-[11px]"}>{res.error || res.status}</span>
                      )}
                    </div>
                    {plat === "youtube" && isYouTubeUploadLimitError(res.error) && (
                      <YouTubeUploadLimitNotice />
                    )}
                  </div>
                ))}
              </div>
            )}

            {!reviewClip && ["scheduled", "failed"].includes(activePost.status) && (
              <div className="grid grid-cols-2 gap-2.5">
                <input
                  type="date"
                  value={rescheduleDate}
                  onChange={(e) => setRescheduleDate(e.target.value)}
                  className="h-9 rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-2.5 text-xs text-[#F2EFE9] tabular-nums focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                />
                <input
                  type="time"
                  value={rescheduleTime}
                  onChange={(e) => setRescheduleTime(e.target.value)}
                  className="h-9 rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-2.5 text-xs text-[#F2EFE9] tabular-nums focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                />
              </div>
            )}

            <div className="flex items-center justify-between border-t border-[#F2EFE9]/[0.08] pt-3">
              <button
                type="button"
                disabled={postBusy || activeState === "publishing"}
                onClick={handleDeletePost}
                className="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/15 disabled:opacity-40 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <Trash2 size={13} />
                <span>Delete</span>
              </button>

              {(["scheduled", "failed"].includes(activePost.status) || activeState === "waiting") && (
                <div className="flex items-center gap-2">
                  {!reviewClip && activeState !== "waiting" && <button
                    type="button"
                    disabled={postBusy}
                    onClick={handleReschedule}
                    className="h-8 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3 text-xs font-medium text-[#F2EFE9] transition hover:border-[#F2EFE9]/22 hover:bg-[#242833] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    Reschedule
                  </button>}
                  <button
                    type="button"
                    disabled={postBusy}
                    onClick={handlePublishNow}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#4D74FF] px-3 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    {postBusy && <Loader2 size={12} className="animate-spin motion-reduce:animate-none" />}
                    <span>{reviewClip ? "Review clip" : activeState === "waiting" ? "Retry now" : "Publish now"}</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {youtubeTarget && youtubeAccount && (
        <YouTubePublishDialog
          clip={youtubeTarget}
          channel={youtubeAccount}
          onClose={() => setYoutubeTarget(null)}
          onQueued={(post) => {
            updatePosts((prev) => (prev.some((p) => p.id === post.id) ? prev : [...prev, post]));
            setNotice("YouTube upload confirmed. RelatiV is publishing this clip now.");
          }}
          onCopyUpdated={onClipCopyUpdated}
        />
      )}

    </div>
  );
}
