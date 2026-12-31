import type { ScheduledPost } from "./socials";
import type { Clip } from "@/types";

export type ClipCopyrightCheck = NonNullable<Clip["copyright_check"]>;

/** What the creator should understand about a calendar post at a glance. */
export type PostState =
  | "youtube_check"
  | "published"
  | "partial"
  | "failed"
  | "held"
  | "waiting"
  | "publishing"
  | "scheduled"
  | "cancelled";

export interface HeldClipCalendarItem {
  id: string;
  title: string;
  createdAt: number;
  reasons: string[];
  reported: boolean;
  risk: ClipCopyrightCheck["risk"];
}

const WAIT_MARGIN_MS = 30_000;

export function postState(post: ScheduledPost, now = Date.now()): PostState {
  switch (post.status) {
    case "youtube_scheduled":
      return Date.parse(post.scheduled_at) > now ? "scheduled" : "youtube_check";
    case "published":
    case "partial":
    case "failed":
    case "scheduled":
      return post.status;
    case "cancelled":
      return post.error_message?.toLowerCase().includes("automatic upload held") ? "held" : "cancelled";
    case "queued":
      if (post.youtube_publish_at) return "publishing";
      // The server pushes a queued post later when YouTube asks it to wait.
      return Date.parse(post.scheduled_at) > now + WAIT_MARGIN_MS ? "waiting" : "publishing";
    default:
      return "publishing";
  }
}

export const POST_STATE_META: Record<PostState, { label: string; dot: string; badge: string }> = {
  youtube_check: { label: "Check YouTube", dot: "bg-blue-500", badge: "bg-blue-50 text-blue-800 border-blue-600/20" },
  published: { label: "Published", dot: "bg-emerald-500", badge: "bg-emerald-50 text-emerald-800 border-emerald-600/20" },
  partial: { label: "Partly published", dot: "bg-amber-500", badge: "bg-amber-50 text-amber-900 border-amber-600/25" },
  failed: { label: "Failed", dot: "bg-red-500", badge: "bg-rose-50 text-rose-800 border-rose-600/25" },
  held: { label: "Held · Copyright", dot: "bg-amber-500", badge: "bg-amber-50 text-amber-900 border-amber-600/25" },
  waiting: { label: "Waiting to retry", dot: "bg-amber-400", badge: "bg-amber-50 text-amber-900 border-amber-600/25" },
  publishing: { label: "Uploading", dot: "bg-[#2546D8] animate-pulse", badge: "bg-[#EEF1FD] text-[#2546D8] border-[#2546D8]/25" },
  scheduled: { label: "Scheduled", dot: "bg-[#8A919E]", badge: "bg-[#F3EFE6] text-[#4B5260] border-[#141519]/10" },
  cancelled: { label: "Cancelled", dot: "bg-[#C9C2B4]", badge: "bg-[#F6F3EC] text-[#666E7D] border-[#141519]/10" },
};

/** Clips held by Copyright Check that are not already represented by a calendar post. */
export function buildHeldCalendarItems(
  clips: Array<{ id: string; title: string; createdAt?: number; copyrightCheck?: ClipCopyrightCheck | null }>,
  posts: ScheduledPost[],
): HeldClipCalendarItem[] {
  const represented = new Set(
    posts
      .filter((p) => p.clip_id && (p.status !== "cancelled" || postState(p) === "held"))
      .map((p) => p.clip_id as string),
  );
  const items: HeldClipCalendarItem[] = [];
  for (const clip of clips) {
    const check = clip.copyrightCheck;
    if (!check || (!check.hold && !check.reported)) continue;
    if (represented.has(clip.id)) continue;
    represented.add(clip.id);
    const reasons = check.reasons?.length
      ? check.reasons
      : [check.reported ? "Copyright claim reported on this clip." : "Held for copyright rights review."];
    items.push({
      id: clip.id,
      title: clip.title,
      createdAt: typeof clip.createdAt === "number" && Number.isFinite(clip.createdAt) ? clip.createdAt : Date.now(),
      reasons,
      reported: Boolean(check.reported),
      risk: check.risk,
    });
  }
  return items;
}

/** Failed rows whose video link is missing must be rebuilt from the clip, not retried blindly. */
export function needsClipReview(post: ScheduledPost, resolvesClipIds: boolean): boolean {
  const missingMedia = post.status === "failed" && !post.video_url &&
    Boolean(post.error_message?.includes("A video URL or clip file is required to publish."));
  return missingMedia && (!resolvesClipIds || !post.clip_id);
}

export function canRetry(post: ScheduledPost, resolvesClipIds: boolean, now = Date.now()): boolean {
  // A YouTube upload needs a fresh preview and confirmation, so the generic
  // retry path must never re-submit one.
  if ((post.platforms || []).includes("youtube")) return false;
  const state = postState(post, now);
  return (state === "failed" || state === "waiting") && !needsClipReview(post, resolvesClipIds);
}

/** Lets the calendar poll quickly only while something is actually uploading. */
export function isActivelyPublishing(post: ScheduledPost, now = Date.now()): boolean {
  return postState(post, now) === "publishing";
}

export function summarizeDay(posts: ScheduledPost[], now = Date.now(), heldCount = 0): Record<PostState, number> {
  const counts: Record<PostState, number> = {
    youtube_check: 0, published: 0, partial: 0, failed: 0, held: heldCount, waiting: 0, publishing: 0, scheduled: 0, cancelled: 0,
  };
  for (const post of posts) counts[postState(post, now)] += 1;
  return counts;
}
