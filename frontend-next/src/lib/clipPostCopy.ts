import type { Clip } from "@/types";

// Older clips can contain an array of tags and only the on-screen hook.
export function clipPostCopy(clip: Pick<Clip, "description" | "caption" | "hashtags" | "viral_title">) {
  const raw = Array.isArray(clip.hashtags) ? clip.hashtags.join(" ") : clip.hashtags || "";
  const tags = raw.match(/#[\p{L}\p{M}\p{N}_]+/gu) || [];
  const caption = clip.caption?.trim() || "";
  return {
    description: clip.description?.trim() || (caption !== clip.viral_title ? caption : ""),
    hashtags: tags.filter(tag => !/^#(viral|trending|shorts|reels|fyp|foryou)$/i.test(tag)).slice(0, 5).join(" "),
  };
}
