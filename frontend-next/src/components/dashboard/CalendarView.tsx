"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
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
  Send,
  Trash2,
  X,
} from "lucide-react";
import {
  ConnectedAccount,
  ScheduledPost,
  SocialPlatform,
  createScheduledPost,
  deleteScheduledPost,
  fetchScheduledPosts,
  fetchSocialAccounts,
  publishScheduledPostNow,
  updateScheduledPost,
} from "@/lib/socials";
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

const WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export interface CalendarClipOption {
  id: string;
  title: string;
  videoUrl: string;
  thumb?: string;
}

export interface PendingScheduleClip {
  id: string;
  title: string;
  videoUrl: string;
  thumb?: string;
}

function toLocalDateInput(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function CalendarView({
  onOpenSocials,
  availableClips = [],
  pendingClip = null,
  onPlacementDone,
}: {
  onOpenSocials: () => void;
  availableClips?: CalendarClipOption[];
  pendingClip?: PendingScheduleClip | null;
  onPlacementDone?: () => void;
}) {
  const [cursor, setCursor] = useState(() => new Date());
  const [accounts, setAccounts] = useState<ConnectedAccount[]>([]);
  const [posts, setPosts] = useState<ScheduledPost[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Placement mode: a clip was "taken" from the vault and is being carried
  // to a date on this calendar. Picking a day opens the setup popup.
  const [placing, setPlacing] = useState(false);
  const [justPlacedKey, setJustPlacedKey] = useState<string | null>(null);

  // Schedule modal state
  const [isScheduleOpen, setIsScheduleOpen] = useState(false);
  const [selectedClipId, setSelectedClipId] = useState<string>("");
  const [videoUrl, setVideoUrl] = useState("");
  const [title, setTitle] = useState("");
  const [caption, setCaption] = useState("");
  const [hashtags, setHashtags] = useState("#shorts #reels");
  const [privacyStatus, setPrivacyStatus] = useState<"public" | "unlisted" | "private">("private");
  const [targetPlatforms, setTargetPlatforms] = useState<SocialPlatform[]>([]);
  const [scheduleDate, setScheduleDate] = useState(() => toLocalDateInput(new Date()));
  const [scheduleTime, setScheduleTime] = useState("18:30");
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  // Post inspector modal
  const [activePost, setActivePost] = useState<ScheduledPost | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [rescheduleTime, setRescheduleTime] = useState("");
  const [postBusy, setPostBusy] = useState(false);

  // YouTube Auto-Upload modal state

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [accRes, schedRes] = await Promise.all([
        fetchSocialAccounts(),
        fetchScheduledPosts(),
      ]);
      const accList = accRes.accounts || [];
      setAccounts(accList);
      setPosts(schedRes.posts || []);
      setTargetPlatforms(
        accList
          .map((a) => a.platform)
          .filter((p): p is SocialPlatform => CALENDAR_PLATFORMS.has(p)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calendar.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Clip handoff from the vault: preselect it and enter placement mode.
  useEffect(() => {
    if (!pendingClip) return;
    setSelectedClipId(pendingClip.id);
    setVideoUrl(pendingClip.videoUrl);
    setTitle(pendingClip.title);
    setPlacing(true);
    setIsScheduleOpen(false);
  }, [pendingClip]);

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
    return map;
  }, [posts]);

  const anyConnected = accounts.length > 0;

  const move = (amount: number) =>
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + amount, 1));
  const today = new Date();

  const openScheduleModal = (day?: Date) => {
    setScheduleDate(toLocalDateInput(day || new Date()));
    setScheduleTime("18:30");
    setPrivacyStatus("private");
    setModalError(null);
    if (pendingClip) {
      setSelectedClipId(pendingClip.id);
      setVideoUrl(pendingClip.videoUrl);
      if (!title) setTitle(pendingClip.title);
    } else if (availableClips.length > 0 && !selectedClipId) {
      setSelectedClipId(availableClips[0].id);
      setVideoUrl(availableClips[0].videoUrl);
      if (!title) setTitle(availableClips[0].title);
    }
    setIsScheduleOpen(true);
  };

  const togglePlatform = (p: SocialPlatform) => {
    setTargetPlatforms((prev) =>
      prev.includes(p) ? prev.filter((item) => item !== p) : [...prev, p]
    );
  };

  const handleClipSelect = (clipId: string) => {
    setSelectedClipId(clipId);
    const found = availableClips.find((c) => c.id === clipId);
    if (found) {
      setVideoUrl(found.videoUrl);
      if (!title.trim()) setTitle(found.title);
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
    const iso = new Date(`${scheduleDate}T${scheduleTime}:00`).toISOString();
    setSaving(true);
    try {
      const res = await createScheduledPost({
        clip_id: selectedClipId || undefined,
        video_url: videoUrl.trim() || undefined,
        title: title.trim(),
        caption: caption.trim(),
        hashtags: hashtags.trim() || undefined,
        platforms: targetPlatforms,
        scheduled_at: iso,
        timezone_name: Intl.DateTimeFormat().resolvedOptions().timeZone,
        privacy_status: targetPlatforms.includes("youtube") ? privacyStatus : undefined,
        publish_now: publishNow,
      });
      setPosts((prev) => [...prev, res.post]);
      setIsScheduleOpen(false);
      setTitle("");
      setCaption("");
      if (placing) {
        setJustPlacedKey(toLocalDateInput(new Date(`${scheduleDate}T${scheduleTime}:00`)));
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
    setActivePost(post);
    const dt = new Date(post.scheduled_at);
    setRescheduleDate(toLocalDateInput(dt));
    setRescheduleTime(
      `${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`
    );
  };

  const handleReschedule = async () => {
    if (!activePost) return;
    setPostBusy(true);
    try {
      const iso = new Date(`${rescheduleDate}T${rescheduleTime}:00`).toISOString();
      const res = await updateScheduledPost(activePost.id, { scheduled_at: iso });
      setPosts((prev) => prev.map((p) => (p.id === activePost.id ? res.post : p)));
      setActivePost(res.post);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reschedule post.");
    } finally {
      setPostBusy(false);
    }
  };

  const handlePublishNow = async () => {
    if (!activePost) return;
    setPostBusy(true);
    try {
      const res = await publishScheduledPostNow(activePost.id);
      setPosts((prev) => prev.map((p) => (p.id === activePost.id ? res.post : p)));
      setActivePost(res.post);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setPostBusy(false);
    }
  };

  const handleDeletePost = async () => {
    if (!activePost) return;
    setPostBusy(true);
    try {
      await deleteScheduledPost(activePost.id);
      setPosts((prev) => prev.filter((p) => p.id !== activePost.id));
      setActivePost(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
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
            onClick={onOpenSocials}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#4B5260] hover:text-[#141519] cursor-pointer"
          >
            <span
              className={`h-2 w-2 rounded-full ${anyConnected ? "bg-emerald-500" : "bg-[#C9C2B4]"}`}
            />
            <span>{anyConnected ? `${accounts.length} connected` : "No accounts connected"}</span>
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
      {!loading && !anyConnected && (
        <div className="flex flex-col gap-3 rounded-xl border border-[#2546D8]/20 bg-[#F5F7FF] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5 text-xs font-medium text-[#2546D8]">
            <span className="h-2 w-2 rounded-full bg-[#2546D8]" />
            <span>
              Connect a social account to schedule and auto-publish clips.
            </span>
          </div>
          <button
            type="button"
            onClick={onOpenSocials}
            className="h-8 shrink-0 rounded-md bg-[#141519] px-3 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
          >
            Connect an account
          </button>
        </div>
      )}

      {/* Prompt if neither YouTube nor Instagram is connected */}
      {!loading && !anyConnected && (
        <div className="flex flex-col gap-3 rounded-xl border border-amber-600/25 bg-amber-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5 text-xs font-medium text-amber-900">
            <AlertCircle size={15} className="shrink-0 text-amber-600" />
            <span>
              Connect your YouTube or Instagram API account first to schedule and publish posts directly from the calendar.
            </span>
          </div>
          <button
            type="button"
            onClick={onOpenSocials}
            className="h-8 shrink-0 rounded-md bg-[#141519] px-3 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
          >
            Connect accounts
          </button>
        </div>
      )}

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
            <div key={day} className="p-3 text-center text-[10px] font-semibold uppercase tracking-wider text-[#666E7D]">
              {day}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7">
          {cells.map((day) => {
            const inMonth = day.getMonth() === cursor.getMonth();
            const isToday = day.toDateString() === today.toDateString();
            const key = toLocalDateInput(day);
            const dayPosts = postsByDay.get(key) || [];

            return (
              <div
                key={key}
                onClick={() => openScheduleModal(day)}
                className={`group min-h-24 border-b border-r border-[#141519]/[0.07] p-2 text-left align-top hover:bg-[#FAF8F3] sm:min-h-28 cursor-pointer transition ${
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
                  <span className="opacity-0 group-hover:opacity-100 text-[10px] text-[#666E7D] transition">
                    +
                  </span>
                </div>

                <div className="mt-1.5 space-y-1">
                  {dayPosts.slice(0, 3).map((post) => {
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
                        className={`flex w-full items-center gap-1.5 rounded border bg-[#F3EFE6] px-1.5 py-1 text-left text-[10px] font-medium text-[#141519] transition cursor-pointer ${
                          justPlaced
                            ? "border-[#2546D8] ring-2 ring-[#2546D8]/40 animate-pulse"
                            : "border-[#141519]/10 hover:border-[#141519]/25"
                        }`}
                      >
                        <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${statusDot}`} />
                        <span className="truncate flex-1 font-medium">{post.title}</span>
                        <span className="text-[9px] text-[#666E7D] shrink-0">{timeStr}</span>
                      </button>
                    );
                  })}
                  {dayPosts.length > 3 && (
                    <div className="px-1 text-[10px] text-[#666E7D]">
                      +{dayPosts.length - 3} more
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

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
                {placing ? "Set up your clip" : "Schedule post"}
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
                        disabled={!account}
                        onClick={() => togglePlatform(option.id)}
                        className={`flex items-center justify-between rounded-lg border p-2.5 text-left text-xs transition ${
                          !account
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
                              {account ? account.handle : "Not connected"}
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
                    value={selectedClipId}
                    onChange={(e) => handleClipSelect(e.target.value)}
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

              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                  Title
                </label>
                <input
                  type="text"
                  value={title}
                  autoFocus={placing}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Clip title for YouTube Shorts..."
                  className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                  Caption
                </label>
                <textarea
                  rows={2}
                  value={caption}
                  onChange={(e) => setCaption(e.target.value)}
                  placeholder="Post description..."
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
                  value={hashtags}
                  onChange={(e) => setHashtags(e.target.value)}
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
                  disabled={saving}
                  onClick={() => handleCreateSchedule(true)}
                  className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[#141519]/12 bg-white px-3.5 text-xs font-medium text-[#141519] hover:bg-[#FAF8F3] disabled:opacity-50 cursor-pointer"
                >
                  <Send size={13} />
                  <span>Publish now</span>
                </button>
                <button
                  type="button"
                  disabled={saving}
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
                  {activePost.status}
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

            {activePost.error_message && (
              <div className="rounded-md border border-rose-600/25 bg-rose-50 px-3 py-2 text-[11px] font-medium text-rose-800">
                {activePost.error_message}
              </div>
            )}

            {activePost.publish_results && Object.keys(activePost.publish_results).length > 0 && (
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
                      <span className="text-rose-700 text-[11px] truncate">{res.error || res.status}</span>
                    )}
                  </div>
                ))}
              </div>
            )}

            {activePost.status !== "published" && (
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
                disabled={postBusy}
                onClick={handleDeletePost}
                className="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-rose-700 hover:bg-rose-50 cursor-pointer"
              >
                <Trash2 size={13} />
                <span>Delete</span>
              </button>

              {activePost.status !== "published" && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={postBusy}
                    onClick={handleReschedule}
                    className="h-8 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#141519] hover:bg-[#FAF8F3] cursor-pointer"
                  >
                    Reschedule
                  </button>
                  <button
                    type="button"
                    disabled={postBusy}
                    onClick={handlePublishNow}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#141519] px-3 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
                  >
                    {postBusy && <Loader2 size={12} className="animate-spin" />}
                    <span>Publish now</span>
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
