import type { AnalyticsResponse } from "./socials";

export function analyticsDisplay(data: AnalyticsResponse | null, days: number, platform: string, now = new Date()) {
  const accounts = data?.accounts.filter(a => platform === "all" || a.platform === platform) ?? [];
  const youtubeOnly = accounts.length > 0 && accounts.every(a => a.platform === "youtube");
  const reach = accounts.some(a => a.platform === "instagram") && !accounts.some(a => a.platform === "youtube");
  const calendar = new Intl.DateTimeFormat("sv-SE", { timeZone: reach ? "UTC" : "America/Los_Angeles" });
  const today = calendar.format(now);
  const start = new Date(today);
  start.setUTCDate(start.getUTCDate() - days + 1);
  const since = start.toISOString().slice(0, 10);
  const available = (data?.videos ?? []).filter(v => platform === "all" || v.platform === platform);
  const videos = available.filter(video => {
    if (!video.published_at || !Number.isFinite(Date.parse(video.published_at))) return false;
    const date = calendar.format(new Date(video.published_at));
    return date >= since && date <= today;
  });
  const daily = (data?.daily ?? []).filter(d => d.date >= since && d.date <= today);
  const uploads = videos.filter(v => v.platform === "youtube" && v.views != null);
  const uploadViews = uploads.reduce((n, v) => n + (v.views ?? 0), 0);
  const reported = daily.reduce((n, d) => n + d.views, 0);
  const useUploads = !reach && !reported && uploadViews > 0;
  const metric = reach ? "reach" : "views";
  const items = useUploads
    ? uploads.map(v => ({ label: v.title, value: v.views ?? 0 }))
    : daily.map(d => ({ label: d.date.slice(5), value: d.views }));
  const listed = [...available.filter(v => v.platform === "youtube"), ...videos.filter(v => v.platform !== "youtube")];
  return { videos, listed, reach, youtubeOnly, metric, items, useUploads, reported,
    value: useUploads ? uploadViews : daily.length ? reported : null,
    through: daily.at(-1)?.date, today };
}
