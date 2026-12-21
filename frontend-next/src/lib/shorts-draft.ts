export function shortsDraftHref(source: string): string | null {
  let url: URL;
  try {
    url = new URL(source);
  } catch {
    return null;
  }
  if (!["http:", "https:"].includes(url.protocol)) return null;
  if (!/^(?:(?:www|m|music)\.)?youtube\.com$|^(?:www\.)?youtu\.be$/.test(url.hostname)) return null;

  const id = url.hostname.endsWith("youtu.be")
    ? url.pathname.slice(1)
    : url.pathname === "/watch"
      ? url.searchParams.get("v")
      : url.pathname.match(/^\/(?:live|shorts|embed|v)\/([^/]+)$/)?.[1];
  if (!id || !/^[\w-]{11}$/.test(id)) return null;

  const draftUrl = `https://www.youtube.com/watch?v=${id}`;
  return `/dashboard?${new URLSearchParams({ draftUrl })}`;
}
