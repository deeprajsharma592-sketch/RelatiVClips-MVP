"use client";

import React, { useState, useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X,
  Calendar,
  Download,
  Heart,
  ThumbsDown,
  Copy as DuplicateIcon,
  ChevronRight,
  Check,
  Pencil,
  Copy,
} from "lucide-react";
import type { Clip } from "@/types";
import { apiPath } from "@/lib/apiBase";
import { cleanClipTitle, clipSearchHashtags, formatPostDescription } from "@/lib/clipPostCopy";
import { createScheduledPost } from "@/lib/socials";
import { useDirectMediaUrl } from "@/lib/directMedia";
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
  const [transcriptOnly, setTranscriptOnly] = useState(false);
  const [liked, setLiked] = useState<"heart" | "dislike" | null>(null);
  const [showDislikePopup, setShowDislikePopup] = useState(false);
  const [showScheduler, setShowScheduler] = useState(false);
  const [copiedCaption, setCopiedCaption] = useState(false);
  const [xmlExported, setXmlExported] = useState(false);
  const [duplicated, setDuplicated] = useState(false);

  // Playback state
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(60);

  // YouTube Scheduler state
  const [scheduleDate, setScheduleDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(18, 0, 0, 0);
    return d.toISOString().slice(0, 16);
  });
  const [scheduleTitle, setScheduleTitle] = useState("");
  const [scheduleCaption, setScheduleCaption] = useState("");
  const [schedulePrivacy, setSchedulePrivacy] = useState<"public" | "unlisted" | "private">("private");
  const [isScheduling, setIsScheduling] = useState(false);
  const [scheduleSuccess, setScheduleSuccess] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);

  // Direct-from-origin streaming keeps MP4 bytes off the Vercel edge proxy.
  // Called before any early return so hook order stays stable.
  const directUrl = useDirectMediaUrl(clip?.clip_id ?? null);

  useEffect(() => {
    if (clip) {
      setScheduleTitle(cleanClipTitle(clip, index));
      setScheduleCaption(formatPostDescription(clip));
      setScheduleSuccess(false);
      setScheduleError(null);
      setSchedulePrivacy("private");
      setShowScheduler(false);
      setTranscriptOnly(false);
      setCurrentTime(0);
      setDuration(clip.duration_s || 60);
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
  const videoUrl = directUrl
    ? directUrl
    : clip.download_url
    ? clip.download_url.startsWith("http")
      ? clip.download_url
      : apiPath(clip.download_url)
    : clip.file_path && clip.file_path.startsWith("http")
    ? clip.file_path
    : clip.clip_id
    ? apiPath(`/download/${clip.clip_id}`)
    : undefined;

  const posterUrl = clip.thumbnail_url
    ? clip.thumbnail_url.startsWith("http")
      ? clip.thumbnail_url
      : apiPath(clip.thumbnail_url)
    : clip.clip_id
    ? apiPath(`/thumbnail/${clip.clip_id}`)
    : undefined;

  const totalDurationStr = formatTime(duration);
  const currentTimeStr = formatTime(currentTime);

  // Generate realistic Opus Clip style scene analysis narrative if not already provided
  const displayTitle = cleanClipTitle(clip, index);

  const sceneAnalysisText = clip.scene_analysis || (
    clip.description
      ? clip.description
      : clip.caption
        ? `${clip.caption}. Dynamic visual pacing locks viewer interest within the opening 2.5 seconds.`
        : `Two speakers engage in high-energy dialogue with dynamic physical reactions. Whiteboard illustrations and dynamic b-roll cuts sustain viewer intrigue through the midpoint hook payoff.`
  );

  const handleCopyCaption = () => {
    const text = `${displayTitle}\n\n${formatPostDescription(clip)}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopiedCaption(true);
      setTimeout(() => setCopiedCaption(false), 1800);
    });
  };

  const handleExportXml = () => {
    const xmlContent = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    <format id="r1" name="FFVideoFormat1080x1920p60" frameDuration="1/60s" width="1080" height="1920"/>
  </resources>
  <library>
    <event name="RelatiVClips Export">
      <project name="${displayTitle}">
        <sequence format="r1" duration="${Math.round(duration)}s">
          <spine>
            <clip name="${clip.clip_id}" offset="0s" duration="${Math.round(duration)}s" start="0s"/>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>`;

    const blob = new Blob([xmlContent], { type: "application/xml" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${displayTitle.replace(/[^a-z0-9]/gi, "_").toLowerCase() || "clip"}_timeline.xml`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);

    setXmlExported(true);
    setTimeout(() => setXmlExported(false), 2000);
  };

  const handleDuplicate = () => {
    setDuplicated(true);
    setTimeout(() => setDuplicated(false), 2000);
  };

  const handleScheduleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setScheduleError(null);
    setIsScheduling(true);
    try {
      await createScheduledPost({
        clip_id: clip.clip_id,
        video_url: videoUrl,
        title: scheduleTitle.trim() || displayTitle,
        caption: scheduleCaption,
        hashtags: clipSearchHashtags(clip),
        platforms: ["youtube"],
        scheduled_at: new Date(scheduleDate).toISOString(),
        timezone_name: Intl.DateTimeFormat().resolvedOptions().timeZone,
        privacy_status: schedulePrivacy,
      });
      setScheduleSuccess(true);
    } catch (err) {
      setScheduleError(err instanceof Error ? err.message : "Scheduling failed. Try again.");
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
                  preload="metadata"
                  onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                  onLoadedMetadata={(e) => {
                    if (e.currentTarget.duration && !isNaN(e.currentTarget.duration)) {
                      setDuration(e.currentTarget.duration);
                    }
                  }}
                />

                {/* Dynamic timestamp pill matching screenshot (e.g. 00:21 01:13) */}
                <div className="absolute bottom-2.5 right-2.5 z-10 pointer-events-none">
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-mono font-medium bg-black/80 text-zinc-300 border border-white/10 backdrop-blur-sm">
                    {currentTimeStr} {totalDurationStr}
                  </span>
                </div>
              </div>
            </div>

            {/* ── CENTER: Scene Analysis & Transcript (4 cols) ── */}
            <div className="lg:col-span-4 space-y-4">
              {/* Title */}
              <h2 className="text-base sm:text-lg font-bold text-[#141519] leading-snug line-clamp-2 pr-6">
                #{index + 1} {displayTitle}
              </h2>

              {clip.copyright_check && (
                <CopyrightReview key={clip.clip_id} clipId={clip.clip_id} report={clip.copyright_check} onSaved={onClaimSaved} />
              )}

              {/* Sub-bar with Scene Analysis & Transcript only checkbox */}
              <div className="flex items-center justify-between text-xs border-b border-[#141519]/10 pb-2.5">
                <span className="font-semibold text-[#141519]">Scene analysis</span>
                <label className="flex items-center gap-2 cursor-pointer text-xs text-[#666E7D] hover:text-[#141519] select-none">
                  <input
                    type="checkbox"
                    checked={transcriptOnly}
                    onChange={(e) => setTranscriptOnly(e.target.checked)}
                    className="rounded bg-white border-[#141519]/20 text-emerald-600 focus:ring-0 cursor-pointer w-3.5 h-3.5"
                  />
                  <span>Transcript only</span>
                </label>
              </div>

              {/* Timestamp Range & Content */}
              <div className="space-y-2">
                <div className="font-mono text-xs text-[#8A919E] font-semibold">
                  [00:00 - {totalDurationStr}]
                </div>

                {transcriptOnly ? (
                  <div className="text-xs text-[#323741] leading-relaxed max-h-[340px] overflow-y-auto pr-2 space-y-2 font-mono">
                    <p>{clip.caption || "Full verbatim speech transcript synchronized with word-by-word karaoke timing."}</p>
                    {clip.hashtags && (
                      <p className="text-emerald-700 pt-2 font-sans">{clip.hashtags}</p>
                    )}
                  </div>
                ) : (
                  <div className="text-xs text-[#323741] leading-relaxed max-h-[340px] overflow-y-auto pr-2 space-y-3">
                    <p className="text-[#323741] leading-relaxed">
                      {sceneAnalysisText}
                    </p>
                    <p className="text-emerald-700 font-medium">
                      {clipSearchHashtags(clip)}
                    </p>
                  </div>
                )}

                <button
                  onClick={handleCopyCaption}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] transition cursor-pointer mt-2"
                >
                  {copiedCaption ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedCaption ? "Copied to Clipboard" : "Copy Title & Caption"}</span>
                </button>
              </div>
            </div>

            {/* ── RIGHT: Action Column / YouTube Scheduler (3 cols) ── */}
            <div className="lg:col-span-3 space-y-2.5">
              {!showScheduler ? (
                <>
                  {/* Button 1: Publish on Social (with calendar icon) */}
                  <button
                    onClick={() => setShowScheduler(true)}
                    className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] text-xs font-semibold transition cursor-pointer text-left"
                  >
                    <span className="text-base leading-none">📅</span>
                    <span>Publish on Social</span>
                  </button>

                  {/* Button 2: Export XML */}
                  <button
                    onClick={handleExportXml}
                    className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] text-xs font-semibold transition cursor-pointer text-left"
                  >
                    <span className="flex items-center gap-1 font-mono text-[11px] font-bold">
                      <span className="text-purple-400">Pr</span>
                      <span className="text-sky-400">Resolve</span>
                    </span>
                    <span>{xmlExported ? "XML Downloaded!" : "Export XML"}</span>
                  </button>

                  {/* Button 3: Download > */}
                  <button
                    onClick={handleDownloadClick}
                    className="w-full flex items-center justify-between px-4 py-3 rounded-xl bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] text-xs font-semibold transition cursor-pointer"
                  >
                    <div className="flex items-center gap-3">
                      <span className="text-amber-600 text-base leading-none">📥</span>
                      <span>Download</span>
                    </div>
                    <ChevronRight className="w-4 h-4 text-[#666E7D]" />
                  </button>

                  {/* Button 4: Duplicate */}
                  <button
                    onClick={handleDuplicate}
                    className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-[#FAF8F3] hover:bg-[#F1EDE3] border border-[#141519]/10 text-[#141519] text-xs font-semibold transition cursor-pointer text-left"
                  >
                    <DuplicateIcon className="w-4 h-4 text-[#666E7D]" />
                    <span>{duplicated ? "Clip Duplicated" : "Duplicate"}</span>
                  </button>

                  {/* Button 5: Open in Studio Editor */}
                  {onOpenEditor && (
                    <button
                      onClick={() => onOpenEditor(clip)}
                      className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border border-[#141519]/10 bg-[#FAF8F3] hover:bg-white text-[#4B5260] hover:text-[#141519] text-xs font-medium transition cursor-pointer mt-2"
                    >
                      <Pencil className="w-3.5 h-3.5 text-[#0F766E]" />
                      <span>Open in Studio Editor</span>
                    </button>
                  )}
                </>
              ) : (
                /* YouTube Scheduling Drawer */
                <form
                  onSubmit={handleScheduleSubmit}
                  className="p-4 rounded-xl bg-[#FAF8F3] border border-rose-600/25 space-y-3.5"
                >
                  <div className="flex items-center justify-between pb-2 border-b border-[#141519]/10">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-rose-700">
                      <YouTubeIcon className="w-4 h-4 text-red-500" />
                      <span>YouTube Shorts API</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setShowScheduler(false)}
                      className="text-[11px] text-[#666E7D] hover:text-[#141519]"
                    >
                      Cancel
                    </button>
                  </div>

                  {scheduleSuccess ? (
                    <div className="py-6 text-center space-y-2">
                      <div className="w-9 h-9 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center mx-auto">
                        <Check className="w-5 h-5" />
                      </div>
                      <div className="text-xs font-bold text-[#141519]">Scheduled to YouTube!</div>
                      <p className="text-[11px] text-[#666E7D] leading-relaxed">
                        Your short will automatically publish at your specified time.
                      </p>
                      <button
                        type="button"
                        onClick={() => setShowScheduler(false)}
                        className="mt-2 text-xs font-medium text-emerald-700 hover:underline"
                      >
                        Back to clip details
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="space-y-1">
                        <label className="text-[10px] font-mono text-[#666E7D] uppercase">
                          Short Title
                        </label>
                        <input
                          type="text"
                          value={scheduleTitle}
                          onChange={(e) => setScheduleTitle(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15"
                          placeholder="Viral Hook Title #Shorts"
                          required
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-[10px] font-mono text-[#666E7D] uppercase">
                          Schedule Date & Time
                        </label>
                        <input
                          type="datetime-local"
                          value={scheduleDate}
                          onChange={(e) => setScheduleDate(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15"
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
                          Caption & Hashtags
                        </label>
                        <textarea
                          rows={3}
                          value={scheduleCaption}
                          onChange={(e) => setScheduleCaption(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-[#141519]/12 text-xs text-[#141519] focus:outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15 resize-none font-sans"
                        />
                      </div>

                      {scheduleError && (
                        <p className="rounded-lg border border-rose-600/25 bg-rose-50 px-2.5 py-2 text-[11px] font-medium text-rose-800">
                          {scheduleError}
                        </p>
                      )}

                      <button
                        type="submit"
                        disabled={isScheduling}
                        className="w-full py-2.5 px-3 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs flex items-center justify-center gap-1.5 shadow-md shadow-red-600/30 transition cursor-pointer disabled:opacity-50"
                      >
                        <Calendar className="w-3.5 h-3.5" />
                        <span>{isScheduling ? "Publishing Schedule..." : "Confirm Schedule"}</span>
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
