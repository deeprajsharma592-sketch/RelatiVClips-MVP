/**
 * Direct-from-origin media URLs.
 *
 * Video bytes must not transit the Vercel Edge proxy — every streamed MP4
 * counts against Vercel's Fast Origin Transfer quota (10 GB/month on Hobby).
 * Instead the browser fetches a tiny signed ticket (a few hundred bytes)
 * through the proxy and then loads the MP4 straight from the backend server.
 */
import { useEffect, useState } from "react";
import { apiPath } from "./apiBase";
import { normalizeMediaUrl } from "./media-url";

interface TicketCacheEntry {
  url: string;
  expiresAt: number;
}

const cache = new Map<string, TicketCacheEntry>();
const inflight = new Map<string, Promise<string>>();

async function requestTicket(clipId: string, download: boolean): Promise<string> {
  const params = new URLSearchParams({ download: download ? "1" : "0" });
  const response = await fetch(
    apiPath(`/api/v1/download-ticket/${encodeURIComponent(clipId)}?${params}`),
    { credentials: "include", cache: "no-store" },
  );
  if (!response.ok) {
    let message = "Could not open this clip right now.";
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  const data = (await response.json()) as { url: string; expires_in: number };
  // Refresh 60s before expiry so seeking in a long session keeps working.
  return normalizeMediaUrl(data.url, window.location.origin);
}

export function invalidateDirectMediaUrl(clipId: string | null | undefined, download?: boolean): void {
  if (!clipId) return;
  if (download === undefined) {
    cache.delete(`${clipId}:stream`);
    cache.delete(`${clipId}:dl`);
    return;
  }
  cache.delete(`${clipId}:${download ? "dl" : "stream"}`);
}

export async function getDirectMediaUrl(clipId: string, download = false): Promise<string> {
  const key = `${clipId}:${download ? "dl" : "stream"}`;
  const hit = cache.get(key);
  if (hit && hit.expiresAt > Date.now() + 30_000) return hit.url;

  const pending = inflight.get(key);
  if (pending) return pending;

  const promise = requestTicket(clipId, download)
    .then((url) => {
      cache.set(key, { url, expiresAt: Date.now() + 14 * 60 * 1000 });
      return url;
    })
    .finally(() => { inflight.delete(key); });
  inflight.set(key, promise);
  return promise;
}

/**
 * React hook for <video src>. Returns null while the ticket is being fetched;
 * callers keep their existing proxied URL as the fallback.
 */
export function useDirectMediaUrl(clipId: string | null | undefined, download = false): string | null {
  const [state, setState] = useState<{ id: string | null; url: string | null }>({ id: null, url: null });
  const url = state.id === (clipId ?? null) ? state.url : null;

  useEffect(() => {
    if (!clipId) return;
    if (state.id === clipId && state.url) return;
    let active = true;
    void (async () => {
      try {
        const next = await getDirectMediaUrl(clipId, download);
        if (active) setState({ id: clipId, url: next });
      } catch {
        const fallback = apiPath(`/download/${encodeURIComponent(clipId)}${download ? "?download=1" : ""}`);
        if (active) setState({ id: clipId, url: fallback });
      }
    })();
    return () => { active = false; };
  }, [clipId, state.id, state.url, download]);

  return url;
}
