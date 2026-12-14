"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  ExternalLink,
  Film,
  Loader2,
  Plus,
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
import type { CalendarCache } from "@/lib/calendarCache";
import { PlatformMark } from "./SocialAccountsView";

const SOCIAL_PLATFORM_OPTIONS: Array<{
  id: SocialPlatform;
  label: string;
  shortLabel: string;
  accentClass: string;
}> = [
  { id: "youtube", label: "YouTube Shorts", shortLabel: "Shorts", accentClass: "bg-red-600 text-white" },
  {
    id: "instagram",
    label: "Instagram Reels",
    shortLabel: "Reels",
    accentClass: "bg-gradient-to-tr from-amber-500 via-pink-500 to-purple-600 text-white",
  },
  { id: "tiktok", label: "TikTok", shortLabel: "TikTok", accentClass: "bg-[#010101] text-white" },
  { id: "linkedin", label: "LinkedIn", shortLabel: "LinkedIn", accentClass: "bg-[#0A66C2] text-white" },
  { id: "facebook", label: "Facebook Reels", shortLabel: "Facebook", accentClass: "bg-[#1877F2] text-white" },
];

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
  const dayDialog = useRef<HTMLDialogElement>(null);
  const [listDay, setListDay] = useState<Date | null>(null);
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
  const [privacyStatus, setPrivacyStatus] = useState<"public" | "unlisted" | "private">("private");
  const [chosenPlatforms, setTargetPlatforms] = useState<SocialPlatform[] | null>(null);
  const allowed = accounts.filter(a => a.can_publish && CALENDAR_PLATFORMS.has(a.platform));
  const targetPlatforms = chosenPlatforms?.filter(p => allowed.some(a => a.platform === p))
    ?? (allowed.length === 1 ? [allowed[0].platform] : []);
  const [scheduleDate, setScheduleDate] = useState(() => toLocalDateInput(nextSlot()));
  const [scheduleTime, setScheduleTime] = useState(() => nextSlot().toTimeString().slice(0, 5));
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  // Post inspector modal
  const [activePost, setActivePost] = useState<ScheduledPost | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [rescheduleTime, setRescheduleTime] = useState("");
  const [postBusy, setPostBusy] = useState(false);

  const [notice, setNotice] = useState("");
  const [postError, setPostError] = useState("");
  const [generatingCopy, setGeneratingCopy] = useState(false);
  const [copyCache, setCopyCache] = useState<Record<string, { description: string; hashtags: string }>>({});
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
      };
      setCopyCache((prev) => ({ ...prev, [clipId]: nextCopy }));
      if (force || !userEditedCaptionRef.current) {
        if (nextCopy.description) setCaption(nextCopy.description);
      }
      if (force || !userEditedHashtagsRef.current) {
        if (nextCopy.hashtags) setHashtags(nextCopy.hashtags);
      }
      if (res.viral_title) {
        setTitle((cur) => (!cur.trim() || cur.length === 40 || /^[a-z]/.test(cur) ? res.viral_title || cur : cur));
      }
      onClipCopyUpdated?.(clipId, { ...nextCopy, viral_title: res.viral_title });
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
      const busy = current?.some(p => p.status === "queued" || p.status === "publishing");
      if (busy || current?.some(p => p.status === "scheduled") || failed) {
        timer = window.setTimeout(refresh, busy || failed ? 4000 : 30000);
      }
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

  const listedPosts = listDay ? postsByDay.get(toLocalDateInput(listDay)) ?? [] : [];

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
    setPrivacyStatus("private");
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
    userEditedCaptionRef.current = false;
    userEditedHashtagsRef.current = false;
    const cid = clip?.id || "";
    const cached = cid ? copyCache[cid] : undefined;
    setSelectedClipId(cid);
    setVideoUrl("");
    setTitle(clip?.title || "");
    const initialDesc = (clip?.description || cached?.description || "").trim();
    const initialTags = (clip?.hashtags || cached?.hashtags || "").trim();
    setCaption(initialDesc);
    setHashtags(initialTags);
    if (cid && (!initialDesc || !initialTags)) {
      setGeneratingCopy(true);
      void requestClipCopy(cid, { clipTitle: clip?.title, clipCaption: initialDesc });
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
        privacy_status: targetPlatforms.includes("youtube") ? privacyStatus : undefined,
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
  const missingMedia = activePost?.status === "failed" && !activePost.video_url &&
    activePost.error_message?.includes("A video URL or clip file is required to publish.");
  const reviewClip = missingMedia && (!resolvesClipIds || !activePost?.clip_id);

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
      setPrivacyStatus(activePost.privacy_status || "private");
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
          <h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#141519]">
            Publishing calendar
          </h1>
          <p className="mt-1 text-xs text-[#666E7D]">
            Schedule and auto-publish clips to your connected social accounts.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={openSocials}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#4B5260] hover:text-[#141519] cursor-pointer"
          >
            <span
              className={`h-2 w-2 rounded-full ${anyConnected ? "bg-emerald-500" : "bg-[#C9C2B4]"}`}
            />
            <span>{loading ? (accountError ? "Manage accounts" : "Checking accounts…") : anyConnected ? `${accounts.length} connected` : "No accounts connected"}</span>
          </button>

          <button
            type="button"
            onClick={() => openScheduleModal()}
            className="flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] transition cursor-pointer"
          >
            <Plus size={14} />
            <span>Schedule post</span>
          </button>
        </div>
      </div>

      {/* Prompt when no account is connected */}
      {!loading && !anyConnected && !isScheduleOpen && (
        <div className="flex flex-col gap-3 rounded-xl border border-[#2546D8]/20 bg-[#F5F7FF] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5 text-xs font-medium text-[#2546D8]">
            <span className="h-2 w-2 rounded-full bg-[#2546D8]" />
            <span>
              Connect a social account to schedule and auto-publish clips.
            </span>
          </div>
          <button
            type="button"
            onClick={openSocials}
            className="h-8 shrink-0 rounded-md bg-[#141519] px-3 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
          >
            Connect an account
          </button>
        </div>
      )}

      {notice && <p role="status" className="text-sm text-emerald-800">{notice}</p>}

      {error && (
        <div className="rounded-lg border border-rose-600/25 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      {/* Placement banner — a clip was carried here from the vault */}
      {placing && pendingClip && (
        <div className="flex items-center gap-3 rounded-xl border border-[#2546D8]/30 bg-[#EEF1FD] px-4 py-3 shadow-[0_10px_30px_-14px_rgba(37,70,216,0.45)]">
          {pendingClip.thumb ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={pendingClip.thumb}
              alt=""
              className="h-16 w-9 shrink-0 rounded-md object-cover ring-2 ring-[#2546D8] ring-offset-1 ring-offset-[#EEF1FD]"
            />
          ) : (
            <span className="grid h-16 w-9 shrink-0 place-items-center rounded-md bg-[#2546D8]/10 text-[#2546D8]">
              <Film size={16} />
            </span>
          )}
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-[#141519]">
              Placing: {pendingClip.title}
            </p>
            <p className="text-[11px] text-[#4B5260]">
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
            className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-[#4B5260] hover:bg-white/70 hover:text-[#141519] cursor-pointer"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {/* Calendar Grid */}
      <div className="overflow-hidden rounded-xl border border-[#141519]/10 bg-white shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
        <div className="flex h-14 items-center justify-between border-b border-[#141519]/[0.08] px-4">
          <button
            type="button"
            onClick={() => move(-1)}
            className="grid h-8 w-8 place-items-center rounded-md border border-[#141519]/10 bg-[#FAF8F3] text-[#4B5260] hover:text-[#141519] cursor-pointer"
          >
            <ChevronLeft size={15} />
          </button>
          <div className="flex items-center gap-3">
            {!schedule && !scheduleError && (
              <span role="status"><Loader2 size={14} className="animate-spin text-[#2546D8]" /><span className="sr-only">Loading posts</span></span>
            )}
            <b className="text-sm font-semibold text-[#141519]">
              {cursor.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
            </b>
            <button
              type="button"
              onClick={() => setCursor(new Date())}
              className="rounded border border-[#141519]/10 bg-[#FAF8F3] px-2 py-0.5 text-[10px] font-medium text-[#4B5260] hover:text-[#141519] cursor-pointer"
            >
              Today
            </button>
          </div>
          <button
            type="button"
            onClick={() => move(1)}
            className="grid h-8 w-8 place-items-center rounded-md border border-[#141519]/10 bg-[#FAF8F3] text-[#4B5260] hover:text-[#141519] cursor-pointer"
          >
            <ChevronRight size={15} />
          </button>
        </div>

        <div className="grid grid-cols-7 border-b border-[#141519]/[0.08]">
          {WEEK.map((day) => (
            <div key={day} className="py-3 text-center text-[10px] font-semibold uppercase tracking-wider text-[#666E7D]">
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
            const showDay = (event: React.MouseEvent<HTMLButtonElement>) => {
              event.stopPropagation();
              setListDay(day);
              dayDialog.current?.showModal();
            };

            return (
              <div
                key={key}
                onClick={() => openScheduleModal(day)}
                className={`group min-w-0 h-20 @min-[700px]:h-32 border-b border-r border-[#141519]/[0.07] p-0.5 @min-[700px]:p-2 text-left align-top hover:bg-[#FAF8F3] cursor-pointer transition ${
                  inMonth ? "text-[#323741]" : "text-[#A8AEB9]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span
                    className={`inline-grid h-6 min-w-6 place-items-center rounded-full px-1 text-[11px] ${
                      isToday ? "bg-[#2546D8] font-semibold text-white" : ""
                    }`}
                  >
                    {day.getDate()}
                  </span>
                  <span className="hidden @min-[700px]:block opacity-0 group-hover:opacity-100 text-[10px] text-[#666E7D] transition">
                    +
                  </span>
                </div>

                {dayPosts.length > 0 && (
                  <button type="button" onClick={showDay}
                    aria-label={`View ${dayPosts.length} posts for ${day.toDateString()}`}
                    className="mt-2 block w-full rounded bg-[#2546D8]/10 py-1 text-xs font-semibold text-[#2546D8] @min-[700px]:hidden">
                    {dayPosts.length}
                  </button>
                )}
                <div className="mt-1 hidden space-y-1 @min-[700px]:block">
                  {dayPosts.slice(0, 2).map((post) => {
                    const timeStr = new Date(post.scheduled_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    });
                    const statusDot =
                      post.status === "published"
                        ? "bg-emerald-400"
                        : post.status === "failed"
                        ? "bg-red-400"
                        : "bg-amber-400";

                    const justPlaced =
                      justPlacedKey === key && post.status === "scheduled";
                    return (
                      <button
                        key={post.id}
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openPostDetail(post);
                        }}
                        title={post.title}
                        className={`flex h-6 w-full items-center gap-1.5 rounded border bg-[#F3EFE6] px-1.5 py-1 text-left text-[10px] font-medium text-[#141519] transition cursor-pointer ${
                          justPlaced
                            ? "border-[#2546D8] ring-2 ring-[#2546D8]/40 animate-pulse"
                            : "border-[#141519]/10 hover:border-[#141519]/25"
                        }`}
                      >
                        <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${statusDot}`} />
                        <span className="truncate flex-1 font-medium">{post.title}</span>
                        <span className="text-[9px] whitespace-nowrap text-[#666E7D] shrink-0">{timeStr}</span>
                      </button>
                    );
                  })}
                  {dayPosts.length > 2 && (
                    <button type="button" onClick={showDay}
                      aria-label={`View all ${dayPosts.length} posts for ${day.toDateString()}`}
                      className="block h-5 w-full cursor-pointer rounded px-1 text-left text-[11px] font-semibold text-[#2546D8] hover:bg-[#2546D8]/10">
                      +{dayPosts.length - 2} more
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <dialog ref={dayDialog} onClose={() => setListDay(null)} aria-labelledby="day-posts-title"
        className="fixed inset-0 m-auto w-[min(92vw,28rem)] rounded-xl bg-white text-[#141519] shadow-xl backdrop:bg-black/30">
        <div className="flex items-center justify-between border-b border-black/10 px-4 py-3">
          <h2 id="day-posts-title" className="text-sm font-semibold">
            {listDay?.toLocaleDateString(undefined, { dateStyle: "full" })} · {listedPosts.length}
          </h2>
          <button type="button" aria-label="Close day" onClick={() => dayDialog.current?.close()}
            className="cursor-pointer rounded p-2 hover:bg-black/5"><X size={16} /></button>
        </div>
        <div className="max-h-[60dvh] overflow-y-auto overscroll-contain divide-y divide-black/5">
          {listedPosts.map(post => (
            <button key={post.id} type="button" onClick={() => {
              dayDialog.current?.close();
              openPostDetail(post);
            }} className="flex w-full cursor-pointer items-baseline gap-3 px-4 py-3 text-left text-sm hover:bg-[#FAF8F3]">
              <span className="shrink-0 text-xs tabular-nums text-[#4B5260]">
                {new Date(post.scheduled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </span>
              <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{post.title}</span>
              <span className="text-xs capitalize text-[#4B5260]">{post.status}</span>
            </button>
          ))}
        </div>
      </dialog>

      <p className="flex items-center gap-2 text-[11px] text-[#666E7D]">
        <Clock3 size={13} />
        Times use your device timezone: {Intl.DateTimeFormat().resolvedOptions().timeZone}
      </p>

      {/* Schedule New Post Modal */}
      {isScheduleOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-xl border border-[#141519]/12 bg-white p-6 shadow-[0_24px_64px_rgba(20,21,25,0.22)] max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-[#141519]/10 pb-3.5">
              <h3 className="text-sm font-semibold text-[#141519]">
                {placing ? "Publish or schedule clip" : "Schedule post"}
              </h3>
              <button
                type="button"
                onClick={() => {
                  setIsScheduleOpen(false);
                  if (placing) {
                    setPlacing(false);
                    onPlacementDone?.();
                  }
                }}
                className="rounded-md p-1 text-[#666E7D] hover:text-[#141519] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            <div className="mt-4 space-y-4">
              {loading ? <p role="status">{accountError || "Loading social accounts…"}</p> : (
                <div className="flex items-center justify-between gap-3 text-xs">
                  <span>{anyConnected ? "Choose where to publish." : "Connect an account with publishing access first."}</span>
                  <button type="button" onClick={openSocials} className="shrink-0 font-semibold text-[#2546D8] cursor-pointer">
                    {anyConnected ? "Manage accounts" : "Connect an account"}
                  </button>
                </div>
              )}
              {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
              {paused.length > 0 && <p className="text-xs text-amber-800">Auto-post is off for {paused.map(a => a.handle).join(", ")}. Enable it in Social accounts to schedule, or publish now.</p>}
              {/* Target platforms */}
              <div>
                <label className="mb-1.5 block text-[11px] font-medium text-[#4B5260]">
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
                        className={`flex items-center justify-between rounded-lg border p-2.5 text-left text-xs transition ${
                          !account?.can_publish
                            ? "border-[#141519]/[0.07] bg-[#FAF8F3] text-[#A8AEB9] cursor-not-allowed"
                            : selected
                              ? "border-[#2546D8] bg-[#F5F7FF] text-[#141519] ring-1 ring-[#2546D8]/20 cursor-pointer"
                              : "border-[#141519]/10 bg-white text-[#4B5260] cursor-pointer"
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
                            <div className="text-[10px] text-[#666E7D] truncate">
                              {account ? account.can_publish ? account.handle : "Reconnect to publish" : "Not connected"}
                            </div>
                          </div>
                        </div>
                        {selected && (
                          <CheckCircle2 size={14} className="text-emerald-600 shrink-0" />
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {targetPlatforms.includes("youtube") && (
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                    YouTube visibility
                  </label>
                  <select
                    aria-label="YouTube visibility"
                    value={privacyStatus}
                    onChange={(e) =>
                      setPrivacyStatus(e.target.value as "public" | "unlisted" | "private")
                    }
                    className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  >
                    <option value="private">Private — only you can see it</option>
                    <option value="unlisted">Unlisted — anyone with the link</option>
                    <option value="public">Public — visible on YouTube</option>
                  </select>
                  <p className="mt-1 text-[10px] text-[#666E7D]">
                    RelatiV does not choose YouTube visibility for you.
                  </p>
                </div>
              )}

              {/* Clip selector or URL */}
              {availableClips.length > 0 && (
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                    Select generated clip
                  </label>
                  <select
                    aria-label="Select generated clip"
                    value={selectedClipId}
                    onChange={(e) => selectClip(availableClips.find(clip => clip.id === e.target.value))}
                    className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  >
                    <option value="">Custom video URL...</option>
                    {availableClips.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.title}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {!selectedClipId && (
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                    Video URL (MP4 / public clip URL)
                  </label>
                  <div className="relative">
                    <Film size={13} className="absolute left-3 top-2.5 text-[#8A919E]" />
                    <input
                      type="text"
                      value={videoUrl}
                      onChange={(e) => setVideoUrl(e.target.value)}
                      placeholder="https://..."
                      className="h-9 w-full rounded-md border border-[#141519]/12 bg-white pl-8 pr-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                    />
                  </div>
                </div>

              )}
              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                  Title
                </label>
                <input
                  type="text"
                  value={title}
                  maxLength={200}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Clip title for YouTube Shorts..."
                  className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                />
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <label className="block text-[11px] font-medium text-[#4B5260]">
                    Description
                  </label>
                  {selectedClipId && (
                    <button
                      type="button"
                      disabled={generatingCopy}
                      onClick={() => {
                        userEditedCaptionRef.current = false;
                        userEditedHashtagsRef.current = false;
                        void requestClipCopy(selectedClipId, { force: true, clipTitle: title });
                      }}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-[#2546D8] hover:underline disabled:opacity-50 cursor-pointer"
                    >
                      {generatingCopy ? <Loader2 size={11} className="animate-spin" /> : <Sparkles size={11} />}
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
                  className="w-full rounded-md border border-[#141519]/12 bg-white p-2.5 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none resize-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                    Date
                  </label>
                  <input
                    type="date"
                    min={toLocalDateInput(today)}
                    value={scheduleDate}
                    onChange={(e) => setScheduleDate(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                    Time
                  </label>
                  <input
                    type="time"
                    value={scheduleTime}
                    onChange={(e) => setScheduleTime(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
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
                  className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] font-mono focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                />
              </div>

              {modalError && (
                <p className="rounded-md border border-rose-600/25 bg-rose-50 px-3 py-2 text-[11px] font-medium text-rose-800">
                  {modalError}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={saving || loading || !anyConnected}
                  onClick={() => handleCreateSchedule(true)}
                  className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[#141519]/12 bg-white px-3.5 text-xs font-medium text-[#141519] hover:bg-[#FAF8F3] disabled:opacity-50 cursor-pointer"
                >
                  <Send size={13} />
                  <span>Publish now</span>
                </button>
                <button
                  type="button"
                  disabled={saving || loading || !anyConnected}
                  onClick={() => handleCreateSchedule(false)}
                  className="inline-flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] disabled:opacity-50 cursor-pointer"
                >
                  {saving && <Loader2 size={13} className="animate-spin" />}
                  <span>Save to calendar</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Existing Post Detail Modal */}
      {activePost && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-xl border border-[#141519]/12 bg-white p-6 shadow-[0_24px_64px_rgba(20,21,25,0.22)] space-y-4">
            <div className="flex items-start justify-between gap-3 border-b border-[#141519]/10 pb-3.5">
              <div className="min-w-0">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[#666E7D]">
                  {activePost.status === "partial" ? "Published to some accounts" : activePost.status}
                </span>
                <h3 className="truncate text-sm font-semibold text-[#141519]">{activePost.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setActivePost(null)}
                className="rounded-md p-1 text-[#666E7D] hover:text-[#141519] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            {activePost.hashtags && <p className="text-xs text-[#666E7D]">{activePost.hashtags}</p>}
            {activePost.caption && (
              <p className="text-xs text-[#4B5260] leading-relaxed">{activePost.caption}</p>
            )}

            <div className="flex flex-wrap gap-1.5">
              {activePost.platforms.map((p) => (
                <span
                  key={p}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#141519]/10 bg-[#FAF8F3] px-2.5 py-1 text-[11px] font-medium text-[#141519]"
                >
                  <PlatformMark platform={p} compact />
                  <span className="capitalize">{p}</span>
                </span>
              ))}
            </div>

            {postError && <p role="alert" className="text-xs text-rose-700">{postError}</p>}
            {["queued", "publishing"].includes(activePost.status) && (
              <p role="status" className="flex items-center gap-2 text-sm"><Loader2 className="animate-spin" size={15} />Publishing in the background. You can close this window.</p>
            )}
            {activePost.error_message && !missingMedia && (
              <div className="rounded-md border border-rose-600/25 bg-rose-50 px-3 py-2 text-[11px] font-medium text-rose-800">
                {activePost.error_message}
              </div>
            )}

            {missingMedia && (
              <p role="alert" className="text-sm text-rose-700">
                {reviewClip
                  ? "The video was missing from this upload. Review the clip and channel before creating a replacement post."
                  : "The video was missing from this upload. Publish now will retrieve it from your vault."}
              </p>
            )}
            {!missingMedia && activePost.publish_results && Object.keys(activePost.publish_results).length > 0 && (
              <div className="space-y-1.5 rounded-lg border border-[#141519]/[0.08] bg-[#FAF8F3] p-3 text-xs">
                {Object.entries(activePost.publish_results).map(([plat, res]) => (
                  <div key={plat} className="flex items-center justify-between gap-2">
                    <span className="capitalize text-[#4B5260]">{plat}</span>
                    {res.post_url ? (
                      <a
                        href={res.post_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-emerald-700 hover:underline"
                      >
                        <span>View post</span>
                        <ExternalLink size={11} />
                      </a>
                    ) : (
                      <span className={res.error ? "text-rose-700 text-[11px]" : "text-emerald-700 text-[11px]"}>{res.error || res.status}</span>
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
                  className="h-9 rounded-md border border-[#141519]/12 bg-white px-2.5 text-xs text-[#141519]"
                />
                <input
                  type="time"
                  value={rescheduleTime}
                  onChange={(e) => setRescheduleTime(e.target.value)}
                  className="h-9 rounded-md border border-[#141519]/12 bg-white px-2.5 text-xs text-[#141519]"
                />
              </div>
            )}

            <div className="flex items-center justify-between border-t border-[#141519]/10 pt-3">
              <button
                type="button"
                disabled={postBusy || ["queued", "publishing"].includes(activePost.status)}
                onClick={handleDeletePost}
                className="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-rose-700 hover:bg-rose-50 cursor-pointer"
              >
                <Trash2 size={13} />
                <span>Delete</span>
              </button>

              {["scheduled", "failed"].includes(activePost.status) && (
                <div className="flex items-center gap-2">
                  {!reviewClip && <button
                    type="button"
                    disabled={postBusy}
                    onClick={handleReschedule}
                    className="h-8 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#141519] hover:bg-[#FAF8F3] cursor-pointer"
                  >
                    Reschedule
                  </button>}
                  <button
                    type="button"
                    disabled={postBusy}
                    onClick={handlePublishNow}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#141519] px-3 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
                  >
                    {postBusy && <Loader2 size={12} className="animate-spin" />}
                    <span>{reviewClip ? "Review clip" : "Publish now"}</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

    </div>
  );
}
