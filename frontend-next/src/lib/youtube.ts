/**
 * YouTube URL parsing, normalization, and thumbnail helpers for RelatiVClips
 */

const STRICT_VIDEO_ID_RE = /^[\w-]{11}$/;
const SEARCH_VIDEO_ID_RE =
  /(?:youtu\.be\/|youtube(?:-nocookie)?\.com\/(?:live\/|embed\/|v\/|shorts\/|watch\?(?:[^#\s]*&)?v=))([\w-]{11})(?![\w-])/i;

const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
]);
const YOUTU_BE_HOSTS = new Set(["youtu.be", "www.youtu.be"]);
const NOCOOKIE_HOSTS = new Set(["youtube-nocookie.com", "www.youtube-nocookie.com"]);

/**
 * Validate and normalize a user-supplied YouTube URL across watch, live, shorts,
 * embed, v, mobile, music, and youtu.be variants.
 */
export function normalizeYouTubeUrl(value?: string | null): string | null {
  const candidate = value?.trim();
  if (!candidate || /\s/.test(candidate)) return null;
  if (candidate.includes("://") && !/^https?:\/\//i.test(candidate)) return null;
  if (!candidate.includes("://")) {
    const head = candidate.split(/[/?#]/, 1)[0];
    if (head.includes(":") && !/:\d+$/.test(head)) return null;
  }

  try {
    const parsed = new URL(/^https?:\/\//i.test(candidate) ? candidate : `https://${candidate}`);
    if (parsed.username || parsed.password) return null;
    const hostname = parsed.hostname.toLowerCase().replace(/\.$/, "");
    const path = parsed.pathname.replace(/\/$/, "");
    let videoId: string | null = null;

    if (YOUTU_BE_HOSTS.has(hostname)) {
      const seg = path.slice(1);
      videoId = seg && !seg.includes("/") ? seg : null;
    } else if (NOCOOKIE_HOSTS.has(hostname)) {
      videoId = path.match(/^\/embed\/([^/]+)$/i)?.[1] ?? null;
    } else if (YOUTUBE_HOSTS.has(hostname)) {
      videoId = path === "/watch"
        ? parsed.searchParams.get("v")
        : path.match(/^\/(?:live|shorts|embed|v)\/([^/]+)$/i)?.[1] ?? null;
    } else {
      return null;
    }

    return videoId && STRICT_VIDEO_ID_RE.test(videoId) ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function isValidYouTubeUrl(value?: string | null): boolean {
  return normalizeYouTubeUrl(value) !== null;
}

export function extractYouTubeVideoId(url?: string | null): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  const normalized = normalizeYouTubeUrl(trimmed);
  if (normalized) {
    const parsed = new URL(normalized);
    const hostname = parsed.hostname.toLowerCase().replace(/\.$/, "");
    const path = parsed.pathname.replace(/\/$/, "");
    if (YOUTU_BE_HOSTS.has(hostname)) return path.slice(1);
    if (path === "/watch") return parsed.searchParams.get("v");
    return path.match(/^\/(?:live|shorts|embed|v)\/([^/]+)$/i)?.[1] ?? null;
  }
  // Support legacy prefixed task titles such as "YouTube [universal]: https://youtu.be/...".
  const match = trimmed.match(SEARCH_VIDEO_ID_RE);
  return match ? match[1] : null;
}

export function getYouTubeThumbnail(url?: string | null): string | null {
  const id = extractYouTubeVideoId(url);
  if (!id) return null;
  return `https://img.youtube.com/vi/${id}/maxresdefault.jpg`;
}

export function getYouTubeThumbnailFallback(url?: string | null): string | null {
  const id = extractYouTubeVideoId(url);
  if (!id) return null;
  return `https://img.youtube.com/vi/${id}/hqdefault.jpg`;
}

/** Accept one complete link only. Never use the legacy title fallback on raw input. */
export function clipSourceUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const link = normalizeYouTubeUrl(value);
  if (!link) return null;
  const id = extractYouTubeVideoId(link);
  return id ? "https://www.youtube.com/watch?v=" + id : null;
}
