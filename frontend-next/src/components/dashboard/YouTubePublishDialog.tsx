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
  publishAt,
  channel,
  onClose,
  onQueued,
  onCopyUpdated,
}: {
  clip: YouTubePublishClip;
  publishAt?: string;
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

  const releaseLabel = publishAt && new Date(publishAt).toLocaleString(undefined, {dateStyle:"medium", timeStyle:"long"});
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
        privacy_status: publishAt ? "private" : visibility,
        publish_at: publishAt,
      });
      if (publishAt && (!approval.publish_at || Date.parse(approval.publish_at) !== Date.parse(publishAt) || approval.privacy_status !== "private")) {
        throw new Error("Could not confirm that release time. Nothing was submitted to YouTube.");
      }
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
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose(); }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="youtube-publish-title"
        className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[#141519]/12 bg-white p-5 shadow-[0_24px_64px_rgba(20,21,25,0.22)] sm:p-6"
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#141519]/10 pb-3">
          <div>
            <h2 id="youtube-publish-title" className="text-base font-semibold text-[#141519]">
              {publishAt ? "Schedule on YouTube" : "Upload to YouTube now"}
            </h2>
            <p className="mt-1 text-xs text-[#666E7D]">
              Check the clip and the exact text below. Only this video will be uploaded.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close"
            className="rounded-md p-1 text-[#666E7D] hover:text-[#141519] disabled:opacity-50 cursor-pointer"
          >
            <X size={16} />
          </button>
        </div>

        {queued ? (
          <div className="space-y-4 py-6 text-sm text-[#141519]">
            <p className="flex items-center gap-2 font-semibold text-emerald-700">
              <CheckCircle2 size={18} /> Upload submitted
            </p>
            <p className="text-xs leading-relaxed text-[#4B5260]">
              {publishAt ? <>Private upload submitted for public release on {releaseLabel}. Check the calendar for confirmation from YouTube.</> : <>RelatiV is uploading this clip to <strong>{channelName}</strong> as{" "}
              <strong>{VISIBILITY_COPY[visibility].split(" — ")[0].toLowerCase()}</strong>. Track it in
              the calendar. YouTube processes new Shorts for a few minutes.</>}
            </p>
            {queued.publish_results?.youtube?.post_url && (
              <a
                href={queued.publish_results.youtube.post_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#2546D8]"
              >
                Open on YouTube <ExternalLink size={12} />
              </a>
            )}
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onClose}
                className="h-9 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 pt-4">
            <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
              <div className="overflow-hidden rounded-lg bg-[#141519]">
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
                  <div className="grid aspect-[9/16] place-items-center text-xs text-white/60">No preview</div>
                )}
              </div>

              <div className="space-y-3">
                <div className="rounded-lg border border-[#141519]/10 bg-[#FAF8F3] p-3 text-xs">
                  <p className="text-[10px] font-medium uppercase tracking-wide text-[#666E7D]">Channel</p>
                  <p className="mt-0.5 font-semibold text-[#141519]">{channelName}</p>
                  <p className="mt-1 text-[11px] text-[#4B5260]">
                    {channel.platform_account_id || "YouTube"} · Shorts
                  </p>
                </div>

                <label className="block text-[11px] font-medium text-[#4B5260]">
                  Title
                  <input
                    value={title}
                    onChange={event => setTitle(event.target.value)}
                    maxLength={100}
                    className="mt-1 h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  />
                  <span className="mt-1 block text-[10px] text-[#8A919E]">{title.length}/100</span>
                </label>

                <label className="block text-[11px] font-medium text-[#4B5260]">
                  Description
                  <textarea
                    value={description}
                    onChange={event => {
                      descriptionEdited.current = true;
                      setDescription(event.target.value);
                    }}
                    rows={4}
                    maxLength={5000}
                    className="mt-1 w-full rounded-md border border-[#141519]/12 bg-white px-3 py-2 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  />
                  {loadingCopy && <span className="mt-1 block text-[10px] text-[#8A919E]">Writing a description…</span>}
                </label>

                {publishAt ? <p className="text-sm font-semibold">Public release · {releaseLabel}</p> : <label className="block text-[11px] font-medium text-[#4B5260]">
                  Visibility
                  <select
                    value={visibility}
                    onChange={event => setVisibility(event.target.value as YouTubeVisibility)}
                    className="mt-1 h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                  >
                    {(["private", "unlisted", "public"] as YouTubeVisibility[]).map(value => (
                      <option key={value} value={value}>{VISIBILITY_COPY[value]}</option>
                    ))}
                  </select>
                </label>}
              </div>
            </div>

            <div className="flex items-start gap-2 rounded-lg border border-[#2546D8]/20 bg-[#F5F7FF] p-3 text-[11px] leading-relaxed text-[#2B3550]">
              <ShieldCheck size={16} className="mt-0.5 shrink-0 text-[#2546D8]" />
              <p>
                By confirming, you ask RelatiV to upload this one clip to <strong>{channelName}</strong>{" "}
                {publishAt ? <>privately now and have YouTube make it <strong>public on {releaseLabel}</strong>. Manage changes in YouTube Studio.</> :
                  <>immediately as <strong>{VISIBILITY_COPY[visibility]}</strong>. No calendar time applies.</>}
              </p>
            </div>

            {error && <p role="alert" className="text-xs font-medium text-rose-700">{error}</p>}
            {isYouTubeUploadLimitError(error) && <YouTubeUploadLimitNotice />}

            <div className="flex flex-col-reverse gap-2 border-t border-[#141519]/10 pt-3 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-[10px] text-[#8A919E]">
                This confirmation expires in 10 minutes and can be used once.
              </p>
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  disabled={busy}
                  className="h-9 rounded-md border border-[#141519]/12 px-3 text-xs font-medium text-[#4B5260] hover:text-[#141519] disabled:opacity-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={confirmUpload}
                  disabled={busy || !channel.can_publish}
                  className="flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] transition hover:bg-[#2546D8] disabled:opacity-60 cursor-pointer"
                >
                  {busy && <Loader2 size={13} className="animate-spin" />}
                  {busy ? "Submitting…" : publishAt ? "Confirm public release" : "Confirm upload now"}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
