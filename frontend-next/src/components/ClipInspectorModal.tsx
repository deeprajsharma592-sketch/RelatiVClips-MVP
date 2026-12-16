"use client";

import React, { useState, useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X,
  Calendar,
  Download,
  Heart,
  ThumbsDown,
  Check,
  Pencil,
  Copy,
} from "lucide-react";
import type { Clip } from "@/types";
import { apiPath } from "@/lib/apiBase";
import { cleanClipTitle, clipPostCopy, clipSearchHashtags, formatPostDescription } from "@/lib/clipPostCopy";
import {
  createYouTubeApproval,
  fetchSocialAccounts,
  publishYouTubeClip,
  type ConnectedAccount,
} from "@/lib/socials";
import { getDirectMediaUrl, invalidateDirectMediaUrl, useDirectMediaUrl } from "@/lib/directMedia";
import { sendClipFeedback } from "@/lib/feedback";
import DislikeFeedbackPopup, { type DislikeFeedbackData } from "./DislikeFeedbackPopup";

function CopyrightReview({ clipId, report, onSaved }: {
  clipId: string;
  report: NonNullable<Clip["copyright_check"]>;
  onSaved?: () => void;
}) {
  const [reported, setReported] = useState(!!report.reported);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  async function toggleReport() {
    setSaving(true);
    setError(false);
    try {
      const response = await fetch(apiPath(`/api/v1/clips/${encodeURIComponent(clipId)}/copyright-report`), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reported: !reported }),
      });
      if (!response.ok) throw new Error();
      setReported(!reported);
      onSaved?.();
    } catch {
      setError(true);
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="space-y-2 rounded-lg border border-[#141519]/10 bg-[#FAF8F3] p-3 text-xs leading-relaxed text-[#4B5260]">
      <h3 className="font-semibold text-[#141519]">
        {reported ? "Copyright claim reported" : report.hold ? "Review rights before posting" : "Copyright check · Lower risk"}
      </h3>
      <ul className="list-disc space-y-1 pl-4">
        {report.reasons.map(reason => <li key={reason}>{reason}</li>)}
      </ul>
      {report.hold && <p className="font-semibold text-amber-800">Automatic YouTube upload held.{report.shortened && " Export shortened to stay under 59 seconds."}</p>}
      <p>{report.reference_count ? `Compared with ${report.reference_count} local references.` : "No reference footage was checked."} YouTube may still issue a claim.</p>
      <p>{reported ? "Future checks on your account will flag overlapping footage." : "If YouTube claimed this clip, flag this section for your future checks."}</p>
      <button type="button" disabled={saving} onClick={toggleReport} className="font-semibold text-[#2546D8] hover:underline disabled:opacity-60">
        {saving ? "Saving…" : reported ? "Undo claim report" : "Report a claim"}
      </button>
      {error && <p role="alert">Couldn’t save this report. Try again from Clip Vault.</p>}
    </section>
  );
}

function YouTubeIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
    </svg>
  );
}

interface ClipInspectorModalProps {
  clip: Clip | null;
  index: number;
  isOpen: boolean;
  onClose: () => void;
  onRequestDownload: (clip: Clip) => void;
  onClaimSaved?: () => void;
  onOpenEditor?: (clip: Clip) => void;
}

function formatTime(seconds: number): string {
  if (isNaN(seconds) || seconds < 0) return "00:00";
  const m = Math.floor(seconds / 60).toString().padStart(2, "0");
  const s = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

export default function ClipInspectorModal({
  clip,
  index,
  isOpen,
  onClose,
  onRequestDownload,
  onClaimSaved,
  onOpenEditor,
}: ClipInspectorModalProps) {
  const [liked, setLiked] = useState<"heart" | "dislike" | null>(null);
  const [showDislikePopup, setShowDislikePopup] = useState(false);
  const [showScheduler, setShowScheduler] = useState(false);
  const [copiedCaption, setCopiedCaption] = useState(false);

  // Playback state
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(60);
  const [videoLoading, setVideoLoading] = useState(true);
  const [videoError, setVideoError] = useState<string | null>(null);
  const [overrideUrl, setOverrideUrl] = useState<string | null>(null);
  const retriedTicketRef = useRef(false);

  // YouTube upload state. Every upload needs its own confirmation; nothing
  // here can schedule, repeat, or auto-publish a post.
  const [scheduleTitle, setScheduleTitle] = useState("");
  const [scheduleCaption, setScheduleCaption] = useState("");
  const [schedulePrivacy, setSchedulePrivacy] = useState<"public" | "unlisted" | "private">("private");
  const [isScheduling, setIsScheduling] = useState(false);
  const [scheduleSuccess, setScheduleSuccess] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [youtubeChannel, setYoutubeChannel] = useState<ConnectedAccount | null | undefined>(undefined);

  // Direct-from-origin streaming keeps MP4 bytes off the Vercel edge proxy.
  // Skip fetching a ticket when the clip already carries a direct HTTPS URL.
  const hasDirectHttpDownload = Boolean(clip?.download_url && clip.download_url.startsWith("http"));
  const directUrl = useDirectMediaUrl(isOpen && !hasDirectHttpDownload ? (clip?.clip_id ?? null) : null);

  useEffect(() => {
    if (clip) {
      setScheduleTitle(cleanClipTitle(clip, index));
      setScheduleCaption(formatPostDescription(clip));
      setScheduleSuccess(false);
      setScheduleError(null);
      setSchedulePrivacy("private");
      setShowScheduler(false);
      setCurrentTime(0);
      setDuration(clip.duration_s || 60);
      setVideoLoading(true);
      setVideoError(null);
      setOverrideUrl(null);
      retriedTicketRef.current = false;
      setLiked(null);
      setShowDislikePopup(false);
    }
  }, [clip, index]);

  if (!isOpen || !clip) return null;

  const score = Math.round(
    typeof clip.hook_score === "number" && clip.hook_score > 0
      ? clip.hook_score
      : typeof clip.story_score === "number" && clip.story_score > 0
      ? clip.story_score
      : typeof (clip as any).score === "number" && (clip as any).score > 0
      ? (clip as any).score
      : Math.max(72, 91 - index * 5)
  );

  const hookGrade = score >= 90 ? "A" : score >= 80 ? "A-" : "B+";
  const flowGrade = score >= 88 ? "A-" : "B+";
  const valueGrade = score >= 85 ? "A-" : "B";
  const trendGrade = score >= 85 ? "A-" : "B";

  // Direct-from-origin streaming keeps MP4 bytes off the Vercel edge proxy.
  // Avoid firing a slow proxy request before a direct ticket resolves when clip_id is present.
  const videoUrl = overrideUrl
    ? overrideUrl
    : hasDirectHttpDownload && clip.download_url
    ? clip.download_url
    : directUrl
    ? directUrl
    : clip.file_path && clip.file_path.startsWith("http")
    ? clip.file_path
    : clip.download_url && !clip.clip_id
    ? apiPath(clip.download_url)
    : undefined;

  const handleRetryVideo = async () => {
    setVideoError(null);
    setVideoLoading(true);
    if (clip.clip_id) {
      invalidateDirectMediaUrl(clip.clip_id, false);
      try {
        const fresh = await getDirectMediaUrl(clip.clip_id, false);
        setOverrideUrl(fresh);
        return;
      } catch {
        setOverrideUrl(apiPath(`/download/${clip.clip_id}`));
        return;
      }
    }
    videoRef.current?.load();
  };

  const handleVideoError = () => {
    if (clip.clip_id && !retriedTicketRef.current) {
      retriedTicketRef.current = true;
      void handleRetryVideo();
      return;
    }
    setVideoLoading(false);
    setVideoError("Could not load this video.");
  };

  const posterUrl = clip.thumbnail_url
    ? clip.thumbnail_url.startsWith("http")
      ? clip.thumbnail_url
      : apiPath(clip.thumbnail_url)
    : clip.clip_id
    ? apiPath(`/thumbnail/${clip.clip_id}`)
    : undefined;

  const totalDurationStr = formatTime(duration);
  const currentTimeStr = formatTime(currentTime);

  const displayTitle = cleanClipTitle(clip, index);
  const clipDescriptionText = clipPostCopy(clip).description || `${displayTitle}.`;

  const handleCopyCaption = () => {
    const text = `${displayTitle}\n\n${formatPostDescription(clip)}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopiedCaption(true);
      setTimeout(() => setCopiedCaption(false), 1800);
    });
  };

  const openYouTubePanel = async () => {
    setShowScheduler(true);
    setScheduleError(null);
    setScheduleSuccess(false);
    if (youtubeChannel !== undefined) return;
    try {
      const { accounts } = await fetchSocialAccounts();
      setYoutubeChannel(accounts.find(a => a.platform === "youtube" && a.can_publish) ?? null);
    } catch {
      setYoutubeChannel(null);
    }
  };

  const handleScheduleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clip) return;
    setScheduleError(null);
    if (!youtubeChannel) {
      setScheduleError("Connect a YouTube channel with upload access first.");
      return;
    }
    setIsScheduling(true);
    try {
      // Record exactly what is shown here, then queue that one upload.
      const approval = await createYouTubeApproval({
        clip_id: clip.clip_id,
        title: scheduleTitle.trim() || displayTitle,
        description: scheduleCaption,
        privacy_status: schedulePrivacy,
      });
      await publishYouTubeClip(approval.approval_token);
      setScheduleSuccess(true);
    } catch (err) {
      setScheduleError(err instanceof Error ? err.message : "Upload failed. Try again.");
    } finally {
      setIsScheduling(false);
    }
  };

  const handleLikeToggle = async () => {
    const prevLiked = liked;
    const nextLiked = liked === "heart" ? null : "heart";
    const eventType = nextLiked === "heart" ? "like" : "unlike";

    // Optimistic UI update
    setLiked(nextLiked);
    if (showDislikePopup) setShowDislikePopup(false);

    try {
      await sendClipFeedback(clip.clip_id, { event_type: eventType });
    } catch (err) {
      console.error("Failed to record like feedback:", err);
      // Rollback on failure
      setLiked(prevLiked);
    }
  };

  const handleDislikeToggle = async () => {
    const prevLiked = liked;
    if (liked === "dislike") {
      // Optimistic undislike
      setLiked(null);
      setShowDislikePopup(false);
      try {
        await sendClipFeedback(clip.clip_id, { event_type: "undislike" });
      } catch (err) {
        console.error("Failed to record undislike feedback:", err);
        setLiked(prevLiked);
      }
    } else {
      // Optimistic dislike and reveal non-blocking popup
      setLiked("dislike");
      setShowDislikePopup(true);
    }
  };

  const handleDislikeSubmit = async (data: DislikeFeedbackData) => {
    setShowDislikePopup(false);
    try {
      await sendClipFeedback(clip.clip_id, {
        event_type: "dislike",
        reason_codes: data.reason_codes.length > 0 ? data.reason_codes : undefined,
        reason_other_text: data.reason_other_text,
      });
    } catch (err) {
      console.error("Failed to submit dislike feedback:", err);
      setLiked(null);
    }
  };

  const handleDownloadClick = () => {
    // Record download preference event (+3 points server-side)
    sendClipFeedback(clip.clip_id, { event_type: "download" }).catch((err) => {
      console.warn("Could not log download event:", err);
    });
    onRequestDownload(clip);
  };

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-5 md:p-8 overflow-y-auto">
        {/* Backdrop matching Opus Clip */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className="fixed inset-0 bg-black/85 backdrop-blur-md cursor-pointer"
        />

        {/* Modal Window matching image 1 */}
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 12 }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          className="relative w-full max-w-5xl bg-white border border-[#141519]/10 rounded-2xl shadow-[0_28px_80px_rgba(20,21,25,0.24)] overflow-hidden flex flex-col text-[#141519] font-sans z-10"
        >
          {/* Close button top right */}
          <button
            onClick={onClose}
            className="absolute top-4 right-4 z-20 p-1.5 rounded-lg text-[#666E7D] hover:text-[#141519] hover:bg-[#141519]/[0.06] transition cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>

          {/* Main 3-Column Grid */}
          <div className="p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            {/* ── LEFT: Score & 9:16 Video Player (5 cols) ── */}
            <div className="lg:col-span-5 flex gap-4 items-start">
              {/* Score Metric Column */}
              <div className="flex flex-col shrink-0">
                {/* Heart & Dislike icons side by side with non-blocking feedback popup */}
                <div className="relative flex items-center gap-1.5 mb-2.5">
                  <button
                    onClick={handleLikeToggle}
                    title="Favorite clip"
                    className={`p-1.5 rounded-lg border transition cursor-pointer ${
                      liked === "heart"
                        ? "bg-rose-50 border-rose-600/40 text-rose-600"
                        : "border-[#141519]/10 text-[#666E7D] hover:text-rose-600 hover:border-rose-600/30"
                    }`}
                  >
                    <Heart className="w-4 h-4" />
                  </button>
                  <button
                    onClick={handleDislikeToggle}
                    title="Not interested / dislike"
                    className={`p-1.5 rounded-lg border transition cursor-pointer ${
                      liked === "dislike"
                        ? "bg-[#EDE8DD] border-[#141519]/20 text-[#141519]"
                        : "border-[#141519]/10 text-[#666E7D] hover:text-[#141519] hover:border-[#141519]/20"
                    }`}
                  >
                    <ThumbsDown className="w-4 h-4" />
                  </button>

                  {/* 5-second Non-blocking Dislike Reasons Popup */}
                  <DislikeFeedbackPopup
                    isOpen={showDislikePopup}
                    onClose={() => setShowDislikePopup(false)}
                    onSubmit={handleDislikeSubmit}
                    initialTimerSeconds={5}
                  />
                </div>

                {/* Score Number: 89/100 */}
                <div className="flex items-baseline gap-1 my-1">
                  <span className="text-3xl sm:text-4xl font-extrabold text-[#15803D] tracking-tight leading-none font-mono">
                    {score}
                  </span>
                  <span className="text-xs font-mono text-[#8A919E] font-normal">/100</span>
                </div>

                {/* Pillar Ratings (Hook, Flow, Value, Trend) */}
                <div className="space-y-1.5 text-xs font-sans mt-3">
                  <div className="flex items-center gap-2">
                    <span className="text-[#15803D] font-bold w-6 font-mono text-xs">{hookGrade}</span>
                    <span className="text-[#666E7D] text-xs font-medium">Hook</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[#15803D] font-bold w-6 font-mono text-xs">{flowGrade}</span>
                    <span className="text-[#666E7D] text-xs font-medium">Flow</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[#15803D] font-bold w-6 font-mono text-xs">{valueGrade}</span>
                    <span className="text-[#666E7D] text-xs font-medium">Value</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[#15803D] font-bold w-6 font-mono text-xs">{trendGrade}</span>
                    <span className="text-[#666E7D] text-xs font-medium">Trend</span>
                  </div>
                </div>
              </div>

              {/* 9:16 Video Frame */}
              <div className="relative aspect-[9/16] w-full max-w-[270px] bg-[#0B0C10] rounded-xl overflow-hidden border border-[#141519]/25 shadow-[0_18px_40px_rgba(20,21,25,0.22)] shrink-0 mx-auto">
                {/* LOW-RES PREVIEW Badge matching screenshot */}
                <div className="absolute top-2.5 left-2.5 z-10 pointer-events-none">
                  <span className="px-2 py-0.5 rounded text-[10px] font-sans font-bold bg-black/60 text-zinc-300 border border-white/10 backdrop-blur-sm uppercase tracking-wider">
                    LOW-RES PREVIEW
                  </span>
                </div>

                <video
                  ref={videoRef}
                  src={videoUrl}
                  poster={posterUrl}
                  className="w-full h-full object-contain bg-black"
                  controls
                  playsInline
                  autoPlay={false}
                  preload="auto"
                  onLoadStart={() => {
                    setVideoLoading(true);
                    setVideoError(null);
                  }}
                  onWaiting={() => setVideoLoading(true)}
                  onCanPlay={() => setVideoLoading(false)}
                  onLoadedData={() => setVideoLoading(false)}
                  onError={handleVideoError}
                  onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                  onLoadedMetadata={(e) => {
                    if (e.currentTarget.duration && !isNaN(e.currentTarget.duration)) {
                      setDuration(e.currentTarget.duration);
                    }
                  }}
                />

                {videoLoading && !videoError && (
                  <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/35">
                    <div className="h-7 w-7 animate-spin rounded-full border-2 border-white/25 border-t-white" />
                  </div>
                )}

                {videoError && (
                  <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-2.5 bg-black/80 px-4 text-center">
                    <p className="text-xs font-medium text-white/90">{videoError}</p>
                    <button
                      type="button"
                      onClick={() => void handleRetryVideo()}
                      className="rounded-md bg-white px-3 py-1.5 text-[11px] font-semibold text-[#141519] hover:bg-white/90 cursor-pointer"
                    >
                      Retry video
                    </button>
                  </div>
                )}

                {/* Dynamic timestamp pill matching screenshot (e.g. 00:21 01:13) */}
                <div className="absolute bottom-2.5 right-2.5 z-10 pointer-events-none">
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-mono font-medium bg-black/80 text-zinc-300 border border-white/10 backdrop-blur-sm">
                    {currentTimeStr} {totalDurationStr}
                  </span>
                </div>
              </div>
            </div>

            {/* ── CENTER: Clip Title, Description & Hashtags (4 cols) ── */}
            <div className="lg:col-span-4 space-y-4">
              {/* Title */}
              <h2 className="text-base sm:text-lg font-bold text-[#141519] leading-snug line-clamp-2 pr-6">
                #{index + 1} {displayTitle}
              </h2>

              {clip.copyright_check && (
                <CopyrightReview key={clip.clip_id} clipId={clip.clip_id} report={clip.copyright_check} onSaved={onClaimSaved} />
              )}

              {/* Sub-bar with Description label */}
              <div className="flex items-center justify-between text-xs border-b border-[#141519]/10 pb-2.5">
                <span className="font-semibold text-[#141519]">Description</span>
              </div>

              {/* Timestamp Range & Description + Hashtags */}
              <div className="space-y-2">
                <div className="font-mono text-xs text-[#8A919E] font-semibold">
                  [00:00 - {totalDurationStr}]
                </div>

                <div className="text-xs text-[#323741] leading-relaxed max-h-[340px] overflow-y-auto pr-2 space-y-3">
                  <p className="text-[#323741] leading-relaxed">
                    {clipDescriptionText}
                  </p>
                  <p className="text-emerald-700 font-medium">
                    {clipSearchHashtags(clip)}
                  </p>
                </div>

                <button
                  onClick={handleCopyCaption}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] transition cursor-pointer mt-2"
                >
                  {copiedCaption ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedCaption ? "Copied to Clipboard" : "Copy Title & Description"}</span>
                </button>
              </div>
            </div>

            {/* ── RIGHT: Action Column / YouTube upload (3 cols) ── */}
            <div className="lg:col-span-3 lg:pt-7 space-y-2">
              {!showScheduler ? (
                <>
                  {/* Primary: publish one confirmed clip to YouTube */}
                  <button
                    onClick={() => void openYouTubePanel()}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 rounded-lg bg-[#141519] hover:bg-[#2546D8] text-[#FAF8F3] text-xs font-semibold transition-colors cursor-pointer text-left"
                  >
                    <YouTubeIcon className="w-4 h-4 shrink-0 text-red-500" aria-hidden="true" />
                    <span>Publish to YouTube</span>
                  </button>

                  {/* Secondary: Download */}
                  <button
                    onClick={handleDownloadClick}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 rounded-lg bg-white hover:bg-[#FAF8F3] border border-[#141519]/12 text-[#141519] text-xs font-semibold transition-colors cursor-pointer text-left"
                  >
                    <Download className="w-4 h-4 shrink-0 text-[#4B5260]" aria-hidden="true" />
                    <span>Download MP4</span>
                  </button>

                  {/* Secondary: Open in Studio Editor */}
                  {onOpenEditor && (
                    <button
                      onClick={() => onOpenEditor(clip)}
                      className="w-full flex items-center gap-2.5 px-4 py-2.5 rounded-lg bg-white hover:bg-[#FAF8F3] border border-[#141519]/12 text-[#141519] text-xs font-semibold transition-colors cursor-pointer text-left"
                    >
                      <Pencil className="w-4 h-4 shrink-0 text-[#4B5260]" aria-hidden="true" />
                      <span>Open in Studio Editor</span>
                    </button>
                  )}
                </>
              ) : (
                /* YouTube upload panel: one clip, one visible confirmation. */
                <form
                  onSubmit={handleScheduleSubmit}
                  className="p-4 rounded-xl bg-[#FAF8F3] border border-rose-600/25 space-y-3.5"
                >
                  <div className="flex items-center justify-between pb-2 border-b border-[#141519]/10">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-rose-700">
                      <YouTubeIcon className="w-4 h-4 text-red-500" />
                      <span>Publish to YouTube</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setShowScheduler(false)}
                      className="text-[11px] text-[#666E7D] hover:text-[#141519] cursor-pointer"
                    >
                      Cancel
                    </button>
                  </div>

                  {scheduleSuccess ? (
                    <div className="py-5 text-center space-y-2">
                      <div className="w-9 h-9 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center mx-auto">
                        <Check className="w-5 h-5" />
                      </div>
                      <div className="text-xs font-bold text-[#141519]">Upload submitted to YouTube</div>
                      <p className="text-[11px] text-[#666E7D] leading-relaxed">
                        This clip is being uploaded to {youtubeChannel?.handle || "your channel"} as you
                        confirmed it. Check the calendar for status.
                      </p>
                      <button
                        type="button"
                        onClick={() => setShowScheduler(false)}
                        className="mt-2 text-xs font-medium text-emerald-700 hover:underline cursor-pointer"
                      >
                        Back to clip details
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="rounded-lg border border-[#141519]/10 bg-white px-2.5 py-2 text-[11px]">
                        <p className="text-[10px] font-mono uppercase text-[#666E7D]">Channel</p>
                        <p className="font-semibold text-[#141519]">
                          {youtubeChannel === undefined
                            ? "Checking connection…"
                            : youtubeChannel
                              ? youtubeChannel.handle || youtubeChannel.name
                              : "No YouTube channel connected"}
                        </p>
                      </div>

                      <div className="space-y-1">
                        <label className="text-[10px] font-mono text-[#666E7D] uppercase">
                          Short Title
                        </label>
                        <input
                          type="text"
                          value={scheduleTitle}
                          onChange={(e) => setScheduleTitle(e.target.value)}
                          maxLength={100}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15"
                          placeholder="Viral Hook Title #Shorts"
                          required
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-[10px] font-mono text-[#666E7D] uppercase">
                          YouTube visibility
                        </label>
                        <select
                          value={schedulePrivacy}
                          onChange={(e) =>
                            setSchedulePrivacy(e.target.value as "public" | "unlisted" | "private")
                          }
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15"
                        >
                          <option value="private">Private — only you can see it</option>
                          <option value="unlisted">Unlisted — anyone with the link</option>
                          <option value="public">Public — visible on YouTube</option>
                        </select>
                        <p className="text-[10px] text-[#666E7D]">
                          RelatiV does not choose this for you.
                        </p>
                      </div>

                      <div className="space-y-1">
                        <label className="text-[10px] font-mono text-[#666E7D] uppercase">
                          Description & Hashtags
                        </label>
                        <textarea
                          rows={3}
                          value={scheduleCaption}
                          onChange={(e) => setScheduleCaption(e.target.value)}
                          maxLength={5000}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15 resize-none font-sans"
                        />
                      </div>

                      <p className="rounded-lg border border-rose-600/20 bg-rose-50 px-2.5 py-2 text-[10px] leading-relaxed text-rose-900">
                        Confirming uploads this one clip to{" "}
                        <strong>{youtubeChannel?.handle || "your channel"}</strong> with the title,
                        description and visibility above. RelatiV will not post anything else and does
                        not publish on a schedule.
                      </p>

                      {scheduleError && (
                        <p className="rounded-lg border border-rose-600/25 bg-rose-50 px-2.5 py-2 text-[11px] font-medium text-rose-800">
                          {scheduleError}
                        </p>
                      )}

                      <button
                        type="submit"
                        disabled={isScheduling || !youtubeChannel}
                        className="w-full py-2.5 px-3 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs flex items-center justify-center gap-1.5 shadow-md shadow-red-600/30 transition cursor-pointer disabled:opacity-50"
                      >
                        <Calendar className="w-3.5 h-3.5" />
                        <span>{isScheduling ? "Submitting…" : "Confirm and publish"}</span>
                      </button>
                    </>
                  )}
                </form>
              )}
            </div>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
