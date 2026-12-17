import type { Clip } from "@/types";

const FILLER_PREFIX_RE = /^(?:(?:okay|ok|alright|so|well|um+|uh+|yeah|yep|yes|no|look|listen|meanwhile|basically|actually|literally|honestly|right|boys|guys|man|bro|here\s+we\s+go|you\s+know|i\s+mean|let'?s\s+go)\b[\s,!.\-:;]*)+/i;
const TRAILING_STOPWORDS = new Set([
  "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
  "has", "have", "he", "her", "hers", "him", "his", "in", "into", "is",
  "it", "its", "my", "of", "on", "or", "our", "out", "she", "so", "that",
  "the", "their", "them", "they", "this", "to", "was", "were", "with", "your",
]);
const BANNED_SUBSTRINGS = [
  "this moment hits", "this moment", "moment hits", "top moment",
  "watch this", "watch now", "must see", "must watch", "best moment",
  "best clip", "viral clip", "viral story", "you won't believe",
  "wait for it", "wait until", "stay tuned", "don't miss",
  "epic moment", "amazing moment", "incredible moment", "key moment", "key highlight",
];
const KEYWORD_STOPWORDS = new Set([
  ...TRAILING_STOPWORDS,
  "about", "after", "again", "all", "also", "always", "another", "any",
  "because", "been", "before", "being", "between", "both", "can", "clip",
  "could", "did", "does", "doing", "done", "each", "even", "every", "get",
  "getting", "going", "good", "got", "great", "had", "here", "how",
  "just", "keep", "key", "know", "like", "make", "making", "many", "more",
  "most", "much", "need", "never", "new", "not", "now", "only", "other",
  "over", "people", "really", "right", "said", "same", "say", "see",
  "should", "show", "since", "some", "still", "such", "take", "takeaway",
  "than", "then", "there", "these", "thing", "things", "think", "those",
  "through", "time", "today", "too", "under", "until", "very", "want",
  "way", "well", "what", "when", "where", "which", "while", "who", "why",
  "will", "would", "you", "youtube",
]);

function looksLikeRawSnippet(raw: string): boolean {
  const cleaned = raw.trim();
  if (!cleaned) return true;
  const low = cleaned.toLowerCase();
  if (low === "highlight" || BANNED_SUBSTRINGS.some(p => low.includes(p))) return true;
  const words = cleaned.match(/[\p{L}\p{N}']+/gu) || [];
  if (words.length < 2) return true;
  if (/^[a-z]/.test(cleaned)) return true;
  if (FILLER_PREFIX_RE.test(cleaned)) return true;
  if (words.length >= 3 && TRAILING_STOPWORDS.has(words[words.length - 1].toLowerCase())) return true;
  const breaks = cleaned.match(/[.!?]+/g) || [];
  if (breaks.length >= 2 || (breaks.length === 1 && cleaned.slice(0, -1).includes("."))) return true;
  return false;
}

function toHeadlineCase(text: string, forceTitleCase = false): string {
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  if (!forceTitleCase) {
    const mixed = words.some(w => /[A-Z]/.test(w) && /[a-z]/.test(w));
    if (mixed && !/^[a-z]/.test(words[0])) return words.join(" ");
  }
  return words
    .map((w, i) => {
      const bare = w.replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9]+$/g, "");
      if (bare.length >= 2 && bare.length <= 4 && bare === bare.toUpperCase() && /^[A-Z]+$/.test(bare)) return w;
      const low = bare.toLowerCase();
      if (i > 0 && i < words.length - 1 && TRAILING_STOPWORDS.has(low)) return low;
      return w.charAt(0).toUpperCase() + w.slice(1).toLowerCase();
    })
    .join(" ");
}

function extractCleanHeadline(source: string): string {
  const normalized = source.replace(/[*_`]+/g, "").replace(/^\s*(?:#\d+\s*|\d+[.)]\s*)/, "").replace(/\s+/g, " ").trim();
  if (!normalized) return "";
  const clauses = normalized.split(/[.!?\n]+/).map(s => s.trim()).filter(Boolean);
  for (const clause of [...clauses, normalized]) {
    const stripped = clause.replace(FILLER_PREFIX_RE, "").replace(/^[\s,;:-]+|[\s,;:-]+$/g, "");
    const words = stripped.split(/\s+/).filter(Boolean);
    const meaningful = words.filter(w => !TRAILING_STOPWORDS.has(w.toLowerCase()));
    if (words.length >= 2 && meaningful.length >= 2) {
      const kept: string[] = [];
      for (const w of words.slice(0, 8)) {
        if ([...kept, w].join(" ").length > 58 && kept.length) break;
        kept.push(w);
      }
      while (kept.length > 2 && TRAILING_STOPWORDS.has(kept[kept.length - 1].replace(/[.,!?;:]+$/, "").toLowerCase())) {
        kept.pop();
      }
      if (kept.length >= 2) return toHeadlineCase(kept.join(" ").replace(/[,;:-]+$/, ""), true);
    }
  }
  return "";
}

/** Return a crisp, searchable clip title without truncated raw speech fragments. */
export function cleanClipTitle(
  clip: Pick<Clip, "viral_title" | "description" | "caption">,
  index?: number,
): string {
  const raw = (clip.viral_title || "").replace(/[*_`]+/g, "").replace(/^\s*#\d+\s*/, "").trim();
  if (/[\u0900-\u097F]/u.test(raw)) return raw;
  if (raw && !looksLikeRawSnippet(raw)) {
    return toHeadlineCase(raw.replace(/[.,;:]+$/, ""));
  }
  for (const src of [clip.description || "", clip.caption || ""]) {
    const derived = extractCleanHeadline(src);
    if (derived && !looksLikeRawSnippet(derived)) return derived;
  }
  return typeof index === "number" ? `Clip #${index + 1}` : "Key Takeaway";
}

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

/** Return searchable hashtags, synthesizing topic keywords if clip metadata has none. */
export function clipSearchHashtags(
  clip: Pick<Clip, "description" | "caption" | "hashtags" | "viral_title">,
): string {
  const { description, hashtags } = clipPostCopy(clip);
  if (hashtags) return hashtags;
  const fallback: string[] = [];
  const seen = new Set<string>();
  const source = `${cleanClipTitle(clip)} ${description} ${clip.caption || ""}`;
  for (const word of source.match(/[A-Za-z][A-Za-z0-9]{2,20}/g) || []) {
    const low = word.toLowerCase();
    if (KEYWORD_STOPWORDS.has(low) || seen.has(low)) continue;
    seen.add(low);
    fallback.push(`#${word[0].toUpperCase()}${word.slice(1)}`);
    if (fallback.length >= 5) break;
  }
  return fallback.length ? fallback.join(" ") : "#Highlights #KeyTakeaway";
}

/** Format a clip's post description with non-duplicate searchable hashtags attached. */
export function formatPostDescription(
  clip: Pick<Clip, "description" | "caption" | "hashtags" | "viral_title">,
): string {
  const { description } = clipPostCopy(clip);
  const title = cleanClipTitle(clip);
  const body = description || `${title}.`;
  const rawTags = clipSearchHashtags(clip);
  const existing = new Set((body.match(/#[\p{L}\p{M}\p{N}_]+/gu) || []).map(t => t.toLowerCase()));
  const extra = (rawTags.match(/#[\p{L}\p{M}\p{N}_]+/gu) || []).filter(t => !existing.has(t.toLowerCase()));
  if (!extra.length) return body;
  return `${body}\n\n${extra.join(" ")}`;
}
