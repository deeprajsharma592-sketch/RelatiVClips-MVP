/** Old servers can issue tickets against the frontend hostname. */
export function normalizeMediaUrl(url: string, pageOrigin: string): string {
  const parsed = new URL(url, pageOrigin);
  if (parsed.origin === pageOrigin && /^\/(?:api\/v1\/)?download\//.test(parsed.pathname)) {
    return `/api/proxy${parsed.pathname}${parsed.search}`;
  }
  return url;
}
