"use client";

import YouTubeAutoUpload from "./YouTubeAutoUpload";

import { useEffect, useState } from "react";
import {
  CalendarDays,
  ExternalLink,
  Filter,
  Globe,
  Link2,
  Loader2,
  Lock,
  MoveUpRight,
  RefreshCw,
} from "lucide-react";
import {
  AnalyticsResponse,
  AnalyticsVideoItem,
  fetchOlderYoutubeUploads,
  startSocialOAuth,
  fetchSocialAnalytics,
} from "@/lib/socials";
import { SOCIAL_AUTO_REFRESH_MS, type CalendarCache } from "@/lib/calendarCache";
import { analyticsDisplay } from "@/lib/analyticsDisplay";
import { InstagramIcon, YoutubeIcon } from "./SocialAccountsView";

function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString();
}

function formatWatchTime(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  if (minutes >= 60) return `${(minutes / 60).toFixed(1)} hrs`;
  return `${Math.round(minutes)} min`;
}

function formatDurationBadge(seconds: number | null | undefined): string | null {
  if (seconds === null || seconds === undefined || seconds <= 0) return null;
  const total = Math.round(seconds);
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function formatStudioDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export default function AnalyseView({
  cache,
  onConnectAccount,
}: {
  cache?: CalendarCache;
  onConnectAccount?: () => void;
}) {
  const [days, setDays] = useState<7 | 28 | 90>(7);
  const [platform, setPlatform] = useState<"all" | "youtube" | "instagram">("all");
  const initial = cache?.analytics.read(days, platform) ?? null;
  const [data, setData] = useState<AnalyticsResponse | null>(initial);
  const [loading, setLoading] = useState(!initial);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<number | null>(() => cache?.analytics.updatedAt(days, platform) ?? null);
  const [error, setError] = useState<string | null>(null);

  const [connecting, setConnecting] = useState(false);

  const [refreshTick, setRefreshTick] = useState<{ count: number; force: boolean }>({ count: 0, force: false });
  useEffect(() => {
    let current = true;
    const req = cache
      ? cache.analytics.refresh(days, platform, refreshTick.force)
      : fetchSocialAnalytics(days, platform, refreshTick.force);
    req
      .then((result) => {
        if (!current) return;
        setData(result);
        setLastUpdated(Date.now());
        setError(null);
      })
      .catch((err) => {
        if (current) setError(err instanceof Error ? err.message : "Failed to load analytics.");
      })
      .finally(() => {
        if (current) {
          setLoading(false);
          setRefreshing(false);
        }
      });
    return () => { current = false; };
  }, [cache, days, platform, refreshTick]);

  // Fixed-interval background refresh (every 60s while tab is visible).
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        setRefreshing(true);
        setRefreshTick((prev) => ({ count: prev.count + 1, force: false }));
      }
    }, SOCIAL_AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, []);

  const loadAnalytics = (force = true) => {
    setError(null);
    setRefreshing(true);
    setRefreshTick((prev) => ({ count: prev.count + 1, force }));
  };

  const connectYouTube = async () => {
    setConnecting(true);
    setError(null);
    try {
      const { auth_url } = await startSocialOAuth("youtube");
      window.location.assign(auth_url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect YouTube.");
      setConnecting(false);
    }
  };

  function changeFilters(nextDays: typeof days, nextPlatform: typeof platform) {
    const cached = cache?.analytics.read(nextDays, nextPlatform);
    setDays(nextDays);
    setPlatform(nextPlatform);
    setData(cached ?? null);
    setLastUpdated(cache?.analytics.updatedAt(nextDays, nextPlatform) ?? null);
    setLoading(!cached);
    setRefreshing(!!cached);
    setError(null);
  }

  const cycleDays = () => changeFilters(days === 7 ? 28 : days === 28 ? 90 : 7, platform);
  const cyclePlatform = () => changeFilters(
    days, platform === "all" ? "youtube" : platform === "youtube" ? "instagram" : "all"
  );

  const summary = data?.summary;
  const display = analyticsDisplay(data, days, platform);
  const chartItems = display.items;
  const { videos, reach, useUploads, reported, through, today } = display;
  const pending = useUploads || !through;
  const notes = [...new Set(data?.notes || [])];
  if (through && through < today && !reach && !notes.some(note => note.includes(through))) {
    notes.push(`YouTube reports through ${through}. Video totals can update sooner.`);
  }
  if (useUploads) notes.push("The chart shows lifetime views for recent YouTube uploads published in the selected period while daily reports catch up.");
  const hasYoutube = data?.accounts.some(a => a.platform === "youtube") && platform !== "instagram";
  if (useUploads && Object.keys(data?.youtube_pages ?? {}).length) {
    notes.push("The recent upload chart covers the latest 50 uploads per channel. Load older videos below.");
  }
  const maxChartVal = Math.max(1, ...chartItems.map((c) => c.value));

  return (
    <div className="space-y-6 pb-16">
      {/* Header */}
      <div className="flex flex-col gap-4 border-b border-[#141519]/10 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#141519]">
            Analytics
          </h1>
          <p className="mt-1.5 max-w-xl text-xs leading-5 text-[#666E7D]">
            Track views and watch time across your connected channels.
            {lastUpdated && (
              <span className="ml-2 text-[11px] text-[#8A919E] tabular-nums">
                Updated {new Date(lastUpdated).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · Auto-refreshes every 60s
              </span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={connectYouTube} disabled={connecting}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:bg-[#FAF8F3] cursor-pointer"
          >
            {connecting ? <Loader2 size={14} className="animate-spin" /> : <YoutubeIcon className="h-4 w-4 text-red-600" />}
            <span>{data?.accounts?.some((a) => a.platform === "youtube") ? "Reconnect YouTube" : "Connect YouTube"}</span>
          </button>
          <button
            type="button"
            onClick={cycleDays}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:text-[#141519] cursor-pointer"
          >
            <CalendarDays size={14} />
            <span>Last {days} days</span>
          </button>
          <button
            type="button"
            onClick={cyclePlatform}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:text-[#141519] cursor-pointer capitalize"
          >
            <Filter size={14} />
            <span>{platform === "all" ? "All platforms" : platform}</span>
          </button>
          <button
            type="button"
            onClick={() => loadAnalytics(true)}
            disabled={loading || refreshing}
            className="grid h-9 w-9 place-items-center rounded-md border border-[#141519]/12 bg-white text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:text-[#141519] cursor-pointer"
            title="Refresh analytics"
          >
            <RefreshCw size={14} className={loading || refreshing ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      <YouTubeAutoUpload cache={cache} onConnect={onConnectAccount} />

      {error && (
        <div className="rounded-lg border border-rose-600/25 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      {/* Not Connected Empty State */}
      {!loading && !error && (!data || !data.connected) ? (
        <div className="relative min-h-[480px] overflow-hidden rounded-xl border border-[#141519]/10 bg-white">
          <div className="absolute inset-x-0 top-0 grid grid-cols-4 border-b border-[#141519]/[0.08] opacity-70">
            {["Views", "Watch time", "Retention", "Published"].map((label) => (
              <div key={label} className="border-r border-[#141519]/[0.08] p-5 last:border-r-0">
                <p className="text-[10px] font-medium text-[#666E7D]">{label}</p>
                <div className="mt-3 h-5 w-20 rounded bg-[#EDE8DD]" />
              </div>
            ))}
          </div>
          <div
            className="absolute inset-x-8 bottom-20 top-32 opacity-30"
            style={{
              backgroundImage:
                "linear-gradient(rgba(20,21,25,.06) 1px, transparent 1px), linear-gradient(90deg, rgba(20,21,25,.05) 1px, transparent 1px)",
              backgroundSize: "100% 25%, 16.66% 100%",
            }}
          />
          <div className="relative z-10 mx-auto flex min-h-[480px] max-w-md flex-col items-center justify-center px-6 text-center">
            <span className="grid h-11 w-11 place-items-center rounded-full border border-[#141519]/10 bg-[#FAF8F3] text-[#B45309]">
              <Link2 size={18} />
            </span>
            <h2 className="mt-4 text-base font-semibold text-[#141519]">Connect where you publish</h2>
            <p className="mt-2 text-xs leading-5 text-[#666E7D]">
              Connect YouTube or Instagram to see views, watch time, and video performance.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={connectYouTube} disabled={connecting}
                className="flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
              >
                {connecting ? <Loader2 size={14} className="animate-spin" /> : <YoutubeIcon />}
                <span>Connect YouTube</span>
              </button>
              {onConnectAccount && (
                <button
                  type="button"
                  onClick={onConnectAccount}
                  className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-4 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:bg-[#FAF8F3] cursor-pointer"
                >
                  <span>Social accounts</span>
                  <MoveUpRight size={13} />
                </button>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {/* API Notes */}
          {notes.length > 0 && (
            <div className="rounded-lg border border-[#141519]/10 bg-[#FAF8F3] px-4 py-2.5 text-[11px] text-[#4B5260]">
              {notes.map(note => <p key={note}>{note}</p>)}
            </div>
          )}

          {/* KPI Strip */}
          <div className={`grid grid-cols-2 gap-3 ${hasYoutube ? "sm:grid-cols-3 xl:grid-cols-5" : "sm:grid-cols-4"}`}>
            {hasYoutube && (
              <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
                <p className="text-[11px] font-medium text-[#666E7D]">YouTube views · All time</p>
                <p className="mt-2 text-2xl font-semibold text-[#141519]">
                  {loading ? "—" : summary?.youtube_channel_views?.toLocaleString() ?? "—"}
                </p>
              </div>
            )}
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">{useUploads ? "Recent upload views" : reach ? "Sum of daily reach" : "Reported views"}</p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : formatNumber(display.value)}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">
                {reach ? "Likes on listed posts" : "Watch time"}
              </p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : reach ? formatNumber(videos.reduce((sum, v) => sum + v.likes, 0))
                  : pending ? "—" : formatWatchTime(summary?.watch_time_minutes)}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">
                {reach ? "Comments on listed posts" : "Avg retention"}
              </p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : reach ? formatNumber(videos.reduce((sum, v) => sum + v.comments, 0))
                  : pending ? "—" : reported && summary?.avg_retention_pct != null ? `${summary.avg_retention_pct}%` : "—"}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">{display.youtubeOnly ? "Channel videos · All time" : "Uploads in period"}</p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : formatNumber(display.youtubeOnly ? summary?.published_count : videos.length)}
              </p>
            </div>
          </div>

          {/* Chart */}
          <div className="rounded-xl border border-[#141519]/10 bg-white p-5 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-xs font-semibold text-[#141519]">
                {useUploads ? "Views by recent upload" : `Daily ${display.metric}`}
              </h2>
              <span className="text-[11px] font-medium text-[#666E7D]">
                {chartItems.length} data points
              </span>
            </div>

            {chartItems.length === 0 ? (
              <div className="flex h-40 items-center justify-center text-xs text-[#666E7D]">
                No {display.metric} data returned for this period yet.
              </div>
            ) : (
              <div className="flex h-44 items-stretch gap-2 overflow-x-auto pt-4">
                {chartItems.map((item, idx) => {
                  const heightPct = item.value ? Math.max(1, item.value / maxChartVal * 100) : 0;
                  return (
                    <div
                      key={`${item.label}-${idx}`}
                      className="flex min-w-12 flex-1 flex-col items-center gap-1.5"
                    >
                      <span className="max-w-full text-[10px] text-[#666E7D] truncate">
                        {formatNumber(item.value)}
                      </span>
                      <div className="flex w-full flex-1 items-end justify-center">
                        <div
                          className="w-full max-w-[36px] rounded-t bg-[#2546D8]/75 hover:bg-[#2546D8] transition"
                          style={{ height: `${heightPct}%` }}
                          title={`${item.label}: ${item.value.toLocaleString()} ${display.metric}`}
                        />
                      </div>
                      <span className="w-full truncate text-center text-[10px] text-[#666E7D]">
                        {item.label}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <UploadList
            key={JSON.stringify([platform, days, data?.accounts.map(a => a.id), data?.youtube_pages, data?.videos.map(v => v.id)])}
            initial={display.listed}
            pages={data?.youtube_pages ?? {}}
            hasYoutube={!!hasYoutube}
          />
        </div>
      )}
    </div>
  );
}

function UploadList({ initial, pages, hasYoutube }: {
  initial: AnalyticsVideoItem[];
  pages: Record<string, string>;
  hasYoutube: boolean;
}) {
  const [older, setOlder] = useState<AnalyticsVideoItem[]>([]);
  const [remaining, setRemaining] = useState(pages);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const next = Object.entries(remaining)[0];
  const videos = [...new Map([...older, ...initial].map(v => [v.platform + v.id, v])).values()]
    .sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));

  async function loadMore() {
    if (!next || busy) return;
    const [account, token] = next;
    setBusy(true);
    setFailed(false);
    try {
      const page = await fetchOlderYoutubeUploads(account, token);
      setOlder(prev => [...prev, ...page.videos]);
      const cursors = { ...remaining };
      if (page.next_page && page.next_page !== token) cursors[account] = page.next_page;
      else delete cursors[account];
      setRemaining(cursors);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="overflow-hidden rounded-xl border border-[#141519]/10 bg-white shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
      <div className="border-b border-[#141519]/[0.08] px-5 py-3.5">
        <h2 className="text-xs font-semibold text-[#141519]">Published content · Lifetime totals ({videos.length})</h2>
        {hasYoutube && <p className="mt-1 text-[11px] text-[#666E7D]">YouTube uploads include all dates. Other platforms follow the selected period.</p>}
      </div>

      {videos.length === 0 ? (
        <div className="p-8 text-center text-xs text-[#666E7D]">
          No uploads available.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#141519]/[0.08] bg-[#FAF8F3]/70 text-[11px] font-medium text-[#666E7D]">
                <th className="py-2.5 pl-5 pr-4 font-medium">Video</th>
                <th className="w-28 px-3 py-2.5 font-medium">Visibility</th>
                <th className="w-32 px-3 py-2.5 font-medium">Date</th>
                <th className="w-20 px-3 py-2.5 text-right font-medium">Views</th>
                <th className="w-20 px-3 py-2.5 text-right font-medium">Likes</th>
                <th className="w-24 py-2.5 pl-3 pr-5 text-right font-medium">Comments</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#141519]/[0.07]">
              {videos.map((v) => {
                const durationLabel = formatDurationBadge(v.duration_seconds);
                const vis = (v.visibility || "").toLowerCase();
                const visLabel =
                  vis === "private"
                    ? "Private"
                    : vis === "unlisted"
                    ? "Unlisted"
                    : vis === "public" || v.platform === "instagram"
                    ? "Public"
                    : "—";
                const dateSub = vis === "private" ? "Uploaded" : "Published";

                return (
                  <tr key={v.platform + v.id} className="group transition hover:bg-[#FAF8F3]">
                    <td className="py-3 pl-5 pr-4 align-top">
                      <div className="flex items-start gap-3.5 min-w-0">
                        <div className="relative h-14 w-24 shrink-0 overflow-hidden rounded-md border border-[#141519]/10 bg-[#EDE8DD]">
                          {v.thumbnail_url ? (
                            <img
                              loading="lazy"
                              src={v.thumbnail_url}
                              alt={v.title}
                              className="h-full w-full object-cover"
                            />
                          ) : null}
                          {durationLabel && (
                            <span className="absolute bottom-1 right-1 rounded bg-black/80 px-1 py-0.5 text-[10px] font-medium leading-none tabular-nums text-white">
                              {durationLabel}
                            </span>
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            {v.platform === "youtube" ? (
                              <YoutubeIcon className="h-3.5 w-3.5 shrink-0 text-red-500" />
                            ) : (
                              <InstagramIcon className="h-3.5 w-3.5 shrink-0 text-pink-400" />
                            )}
                            {v.url ? (
                              <a
                                href={v.url}
                                target="_blank"
                                rel="noreferrer"
                                className="truncate text-[13px] font-semibold text-[#141519] hover:text-[#2546D8] hover:underline"
                              >
                                {v.title}
                              </a>
                            ) : (
                              <p className="truncate text-[13px] font-semibold text-[#141519]">{v.title}</p>
                            )}
                            {v.url && (
                              <a
                                href={v.url}
                                target="_blank"
                                rel="noreferrer"
                                aria-label={`Open ${v.title}`}
                                className="rounded p-1 text-[#666E7D] opacity-0 transition hover:bg-[#141519]/[0.06] hover:text-[#141519] group-hover:opacity-100 focus:opacity-100"
                              >
                                <ExternalLink size={12} />
                              </a>
                            )}
                          </div>
                          {v.description && (
                            <p className="mt-1 line-clamp-2 text-[11px] leading-snug text-[#666E7D]">
                              {v.description}
                            </p>
                          )}
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-3.5 align-top text-xs text-[#141519]">
                      <span className="inline-flex items-center gap-1.5">
                        {vis === "private" ? (
                          <Lock size={13} className="text-[#666E7D]" />
                        ) : vis === "unlisted" ? (
                          <Link2 size={13} className="text-[#666E7D]" />
                        ) : visLabel === "Public" ? (
                          <Globe size={13} className="text-emerald-600" />
                        ) : null}
                        <span>{visLabel}</span>
                      </span>
                    </td>

                    <td className="px-3 py-3.5 align-top">
                      <div className="text-xs font-medium tabular-nums text-[#141519]">
                        {formatStudioDate(v.published_at)}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[#666E7D]">{dateSub}</div>
                    </td>

                    <td className="px-3 py-3.5 text-right align-top text-xs font-medium tabular-nums text-[#141519]">
                      {formatNumber(v.platform === "instagram" ? null : v.views)}
                    </td>

                    <td className="px-3 py-3.5 text-right align-top text-xs font-medium tabular-nums text-[#141519]">
                      {formatNumber(v.likes)}
                    </td>

                    <td className="py-3.5 pl-3 pr-5 text-right align-top text-xs font-medium tabular-nums text-[#141519]">
                      {formatNumber(v.comments)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {next && (
        <div className="border-t border-[#141519]/10 p-3 text-center text-xs">
          {failed && <p role="alert">Could not load older uploads. Please try again.</p>}
          <button type="button" disabled={busy} onClick={loadMore} className="p-2 font-semibold text-[#2546D8] disabled:opacity-50">
            {busy ? "Loading…" : "Load older YouTube uploads"}
          </button>
        </div>
      )}
    </div>
  );
}
