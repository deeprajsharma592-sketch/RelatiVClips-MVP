"use client";

import { useEffect, useRef, useState } from "react";
import { CheckCircle2, ExternalLink, Loader2, ShieldCheck, X } from "lucide-react";
import {
  createYouTubeApproval,
  generateClipSocialCopy,
  publishYouTubeClip,
  type ConnectedAccount,
  type ScheduledPost,
  type YouTubeVisibility,
} from "@/lib/socials";
import YouTubeUploadLimitNotice, { isYouTubeUploadLimitError } from "./YouTubeUploadLimitNotice";

export interface YouTubePublishClip {
  id: string;
  title: string;
  videoUrl: string;
  description?: string;
  hashtags?: string;
  thumb?: string;
}

const VISIBILITY_COPY: Record<YouTubeVisibility, string> = {
  private: "Private — only you can see it",
  unlisted: "Unlisted — anyone with the link",
  public: "Public — visible on YouTube",
};

/**
 * The only way RelatiV uploads to YouTube.
 *
 * The creator sees the clip, edits the exact title and description that will
 * be published, picks visibility, and confirms one upload to one channel. The
 * backend records that approval and queues exactly this video; nothing is
 * uploaded on a schedule or from a setting.
 */
export default function YouTubePublishDialog({
  clip,
  channel,
  onClose,
  onQueued,
  onCopyUpdated,
}: {
  clip: YouTubePublishClip;
  channel: ConnectedAccount;
  onClose: () => void;
  onQueued: (post: ScheduledPost) => void;
  onCopyUpdated?: (clipId: string, copy: { description: string; hashtags: string }) => void;
}) {
  const [title, setTitle] = useState(clip.title || "");
  const [description, setDescription] = useState(clip.description || "");
  const [visibility, setVisibility] = useState<YouTubeVisibility>("private");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [queued, setQueued] = useState<ScheduledPost | null>(null);
  const [loadingCopy, setLoadingCopy] = useState(false);
  const descriptionEdited = useRef(Boolean((clip.description || "").trim()));

  useEffect(() => {
    if (descriptionEdited.current) return;
    let active = true;
    setLoadingCopy(true);
    generateClipSocialCopy(clip.id)
      .then(copy => {
        if (!active) return;
        if (copy.description && !descriptionEdited.current) setDescription(copy.description);
        onCopyUpdated?.(clip.id, {
          description: copy.description || "",
          hashtags: copy.hashtags || "",
        });
      })
      .catch(() => { /* the creator can type a description instead */ })
      .finally(() => { if (active) setLoadingCopy(false); });
    return () => { active = false; };
  }, [clip.id, onCopyUpdated]);

  const channelName = channel.handle || channel.name || "your YouTube channel";

  async function confirmUpload() {
    setError("");
    if (!title.trim()) {
      setError("Add a title before publishing.");
      return;
    }
    if (!channel.can_publish) {
      setError("Reconnect YouTube with upload access first.");
      return;
    }
    setBusy(true);
    try {
      const approval = await createYouTubeApproval({
        clip_id: clip.id,
        title: title.trim(),
        description: description.trim(),
        privacy_status: visibility,
      });
      const { post } = await publishYouTubeClip(approval.approval_token);
      setQueued(post);
      onQueued(post);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit this upload.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-[#07080B]/80 p-4 backdrop-blur-md"
      onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose(); }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="youtube-publish-title"
        className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-5 text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.65)] sm:p-6"
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#F2EFE9]/[0.08] pb-3.5">
          <div>
            <h2 id="youtube-publish-title" className="text-base font-semibold tracking-[-0.02em] text-[#F2EFE9]">
              Publish to YouTube
            </h2>
            <p className="mt-1 text-xs text-[#F2EFE9]/62">
              Check the clip and the exact text below. Only this video will be uploaded.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close"
            className="rounded-md p-1.5 text-[#F2EFE9]/60 transition hover:bg-[#1D2028] hover:text-[#F2EFE9] disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <X size={16} />
          </button>
        </div>

        {queued ? (
          <div className="space-y-4 py-6 text-sm text-[#F2EFE9]">
            <p className="flex items-center gap-2 font-semibold text-emerald-300">
              <CheckCircle2 size={18} /> Upload submitted
            </p>
            <p className="text-xs leading-relaxed text-[#F2EFE9]/70">
              RelatiV is uploading this clip to <strong className="text-[#F2EFE9]">{channelName}</strong> as{" "}
              <strong className="text-[#F2EFE9]">{VISIBILITY_COPY[visibility].split(" — ")[0].toLowerCase()}</strong>. Track it in
              the calendar; YouTube processes new Shorts for a few minutes.
            </p>
            {queued.publish_results?.youtube?.post_url && (
              <a
                href={queued.publish_results.youtube.post_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#8BA6FF] hover:text-[#4D74FF] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
              >
                Open on YouTube <ExternalLink size={12} />
              </a>
            )}
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onClose}
                className="h-9 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 pt-4">
            <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
              <div className="overflow-hidden rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12]">
                {clip.videoUrl?.startsWith("https://") ? (
                  <video
                    src={clip.videoUrl}
                    poster={clip.thumb}
                    controls
                    playsInline
                    className="aspect-[9/16] w-full object-cover"
                  />
                ) : clip.thumb ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={clip.thumb} alt="" className="aspect-[9/16] w-full object-cover" />
                ) : (
                  <div className="grid aspect-[9/16] place-items-center text-xs text-[#F2EFE9]/45">No preview</div>
                )}
              </div>

              <div className="space-y-3">
                <div className="rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] p-3 text-xs">
                  <p className="text-[11px] font-medium text-[#F2EFE9]/55">Channel</p>
                  <p className="mt-0.5 font-semibold text-[#F2EFE9]">{channelName}</p>
                  <p className="mt-1 text-[11px] text-[#F2EFE9]/62">
                    {channel.platform_account_id || "YouTube"} · Shorts
                  </p>
                </div>

                <label className="block text-[11px] font-medium text-[#F2EFE9]/70">
                  Title
                  <input
                    value={title}
                    onChange={event => setTitle(event.target.value)}
                    maxLength={100}
                    className="mt-1 h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] placeholder:text-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none"
                  />
                  <span className="mt-1 block text-[10px] text-[#F2EFE9]/45 tabular-nums">{title.length}/100</span>
                </label>

                <label className="block text-[11px] font-medium text-[#F2EFE9]/70">
                  Description
                  <textarea
                    value={description}
                    onChange={event => {
                      descriptionEdited.current = true;
                      setDescription(event.target.value);
                    }}
                    rows={4}
                    maxLength={5000}
                    className="mt-1 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 py-2 text-xs text-[#F2EFE9] placeholder:text-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none"
                  />
                  {loadingCopy && <span className="mt-1 block text-[10px] text-[#F2EFE9]/50">Writing a description…</span>}
                </label>

                <label className="block text-[11px] font-medium text-[#F2EFE9]/70">
                  Visibility
                  <select
                    value={visibility}
                    onChange={event => setVisibility(event.target.value as YouTubeVisibility)}
                    className="mt-1 h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none [color-scheme:dark]"
                  >
                    {(["private", "unlisted", "public"] as YouTubeVisibility[]).map(value => (
                      <option key={value} value={value} className="bg-[#15171C] text-[#F2EFE9]">{VISIBILITY_COPY[value]}</option>
                    ))}
                  </select>
                </label>
              </div>
            </div>

            <div className="flex items-start gap-2.5 rounded-lg border border-[#4D74FF]/25 bg-[#4D74FF]/10 p-3 text-[11px] leading-relaxed text-[#F2EFE9]/80">
              <ShieldCheck size={16} className="mt-0.5 shrink-0 text-[#8BA6FF]" />
              <p>
                By confirming, you ask RelatiV to upload this one clip to <strong className="text-[#F2EFE9]">{channelName}</strong>{" "}
                as <strong className="text-[#F2EFE9]">{VISIBILITY_COPY[visibility]}</strong> with the title and description shown
                above. RelatiV will not post anything else, and will not publish on a schedule.
              </p>
            </div>

            {error && (
              <p role="alert" className="rounded-md border border-rose-500/25 bg-rose-500/15 px-3 py-2 text-xs font-medium text-rose-300">
                {error}
              </p>
            )}
            {isYouTubeUploadLimitError(error) && <YouTubeUploadLimitNotice />}

            <div className="flex flex-col-reverse gap-2 border-t border-[#F2EFE9]/[0.08] pt-3.5 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-[10px] text-[#F2EFE9]/45">
                This confirmation expires in 10 minutes and can be used once.
              </p>
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  disabled={busy}
                  className="h-9 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3.5 text-xs font-medium text-[#F2EFE9]/80 transition hover:border-[#F2EFE9]/22 hover:text-[#F2EFE9] disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={confirmUpload}
                  disabled={busy || !channel.can_publish}
                  className="flex h-9 items-center gap-2 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] disabled:opacity-60 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                >
                  {busy && <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />}
                  {busy ? "Submitting…" : "Confirm and publish"}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
