"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CalendarDays,
  ExternalLink,
  Filter,
  KeyRound,
  Link2,
  Loader2,
  MoveUpRight,
  RefreshCw,
  X,
} from "lucide-react";
import {
  AnalyticsResponse,
  configureYouTubeAnalytics,
  fetchSocialAnalytics,
} from "@/lib/socials";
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

export default function AnalyseView({
  onConnectAccount,
}: {
  onConnectAccount?: () => void;
}) {
  const [days, setDays] = useState<7 | 28 | 90>(7);
  const [platform, setPlatform] = useState<"all" | "youtube" | "instagram">("all");
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // YouTube Analytics API entry modal
  const [isYtModalOpen, setIsYtModalOpen] = useState(false);
  const [ytModalTab, setYtModalTab] = useState<"option1" | "option2">("option1");
  const [ytApiKey, setYtApiKey] = useState("");
  const [ytChannelId, setYtChannelId] = useState("");
  const [ytOAuthToken, setYtOAuthToken] = useState("");
  const [savingYt, setSavingYt] = useState(false);
  const [ytError, setYtError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSocialAnalytics(days, platform);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }, [days, platform]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleSaveYouTubeApi = async (e: React.FormEvent) => {
    e.preventDefault();
    setYtError(null);
    setSavingYt(true);
    try {
      await configureYouTubeAnalytics({
        api_key: ytApiKey.trim() || undefined,
        channel_id: ytChannelId.trim() || undefined,
        access_token: ytOAuthToken.trim() || undefined,
      });
      setIsYtModalOpen(false);
      setYtApiKey("");
      setYtOAuthToken("");
      await loadAnalytics();
    } catch (err) {
      setYtError(err instanceof Error ? err.message : "Could not verify YouTube API credentials.");
    } finally {
      setSavingYt(false);
    }
  };

  const cycleDays = () => {
    setDays((prev) => (prev === 7 ? 28 : prev === 28 ? 90 : 7));
  };

  const cyclePlatform = () => {
    setPlatform((prev) =>
      prev === "all" ? "youtube" : prev === "youtube" ? "instagram" : "all"
    );
  };

  const summary = data?.summary;
  const chartItems =
    data?.daily && data.daily.length > 0
      ? data.daily.map((d) => ({ label: d.date.slice(5), value: d.views }))
      : (data?.videos || []).slice(0, 10).map((v) => ({
          label: v.title.slice(0, 14),
          value: v.views,
        }));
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
            Live metrics pulled directly from your YouTube &amp; Instagram APIs. No sample numbers.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setIsYtModalOpen(true)}
            className="flex h-9 items-center gap-2 rounded-md border border-[#141519]/12 bg-white px-3 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:bg-[#FAF8F3] cursor-pointer"
          >
            <KeyRound size={13} className="text-[#B45309]" />
            <span>YouTube Analytics API</span>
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
            onClick={loadAnalytics}
            disabled={loading}
            className="grid h-9 w-9 place-items-center rounded-md border border-[#141519]/12 bg-white text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:text-[#141519] cursor-pointer"
            title="Refresh analytics"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-600/25 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      {/* Not Connected Empty State */}
      {!loading && (!data || !data.connected) ? (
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
              Enter your YouTube Analytics API key or link your YouTube &amp; Instagram accounts to view real views, watch time, and video performance.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => setIsYtModalOpen(true)}
                className="flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] cursor-pointer"
              >
                <KeyRound size={13} />
                <span>Enter YouTube API</span>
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
          {data?.notes && data.notes.length > 0 && (
            <div className="rounded-lg border border-[#141519]/10 bg-[#FAF8F3] px-4 py-2.5 text-[11px] text-[#4B5260]">
              {data.notes[0]}
            </div>
          )}

          {/* KPI Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">Views ({days}d)</p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : formatNumber(summary?.views)}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">
                {summary?.watch_time_minutes != null ? "Watch time" : "Total likes"}
              </p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading
                  ? "—"
                  : summary?.watch_time_minutes != null
                  ? formatWatchTime(summary.watch_time_minutes)
                  : formatNumber(summary?.likes)}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">
                {summary?.avg_retention_pct != null ? "Avg retention" : "Subscribers"}
              </p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading
                  ? "—"
                  : summary?.avg_retention_pct != null
                  ? `${summary.avg_retention_pct}%`
                  : formatNumber(summary?.subscribers)}
              </p>
            </div>
            <div className="rounded-xl border border-[#141519]/10 bg-white p-4 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
              <p className="text-[11px] font-medium text-[#666E7D]">Published videos</p>
              <p className="mt-2 text-2xl font-semibold text-[#141519]">
                {loading ? "—" : formatNumber(summary?.published_count)}
              </p>
            </div>
          </div>

          {/* Chart */}
          <div className="rounded-xl border border-[#141519]/10 bg-white p-5 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-xs font-semibold text-[#141519]">
                {data?.daily && data.daily.length > 0
                  ? `Daily views (last ${days} days)`
                  : "Recent video views"}
              </h2>
              <span className="text-[11px] font-medium text-[#666E7D]">
                {chartItems.length} data points
              </span>
            </div>

            {chartItems.length === 0 ? (
              <div className="flex h-40 items-center justify-center text-xs text-[#666E7D]">
                No view data returned for this period yet.
              </div>
            ) : (
              <div className="flex h-44 items-end gap-2 pt-4">
                {chartItems.map((item, idx) => {
                  const heightPct = Math.max(6, Math.round((item.value / maxChartVal) * 100));
                  return (
                    <div
                      key={`${item.label}-${idx}`}
                      className="flex flex-1 flex-col items-center gap-1.5 min-w-0"
                    >
                      <span className="text-[10px] text-[#666E7D] truncate">
                        {formatNumber(item.value)}
                      </span>
                      <div className="flex w-full flex-1 items-end justify-center">
                        <div
                          className="w-full max-w-[36px] rounded-t bg-[#2546D8]/75 hover:bg-[#2546D8] transition"
                          style={{ height: `${heightPct}%` }}
                          title={`${item.label}: ${item.value.toLocaleString()} views`}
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

          {/* Video Breakdown Table */}
          <div className="overflow-hidden rounded-xl border border-[#141519]/10 bg-white shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
            <div className="border-b border-[#141519]/[0.08] px-5 py-3.5">
              <h2 className="text-xs font-semibold text-[#141519]">Recent published content</h2>
            </div>

            {!data?.videos || data.videos.length === 0 ? (
              <div className="p-8 text-center text-xs text-[#666E7D]">
                No videos found on connected accounts.
              </div>
            ) : (
              <div className="divide-y divide-[#141519]/[0.07]">
                {data.videos.map((v) => (
                  <div
                    key={v.id}
                    className="flex items-center justify-between gap-4 px-5 py-3 transition hover:bg-[#FAF8F3]"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      {v.thumbnail_url ? (
                        <img
                          src={v.thumbnail_url}
                          alt={v.title}
                          className="h-10 w-16 rounded object-cover border border-[#141519]/10 shrink-0"
                        />
                      ) : (
                        <div className="h-10 w-16 rounded bg-[#EDE8DD] shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          {v.platform === "youtube" ? (
                            <YoutubeIcon className="w-3.5 h-3.5 text-red-500 shrink-0" />
                          ) : (
                            <InstagramIcon className="w-3.5 h-3.5 text-pink-400 shrink-0" />
                          )}
                          <p className="truncate text-xs font-semibold text-[#141519]">{v.title}</p>
                        </div>
                        <p className="mt-0.5 text-[11px] font-medium text-[#666E7D]">
                          {v.published_at
                            ? new Date(v.published_at).toLocaleDateString()
                            : "Published"}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-5 shrink-0 text-right text-xs">
                      <div>
                        <div className="font-medium text-[#141519]">{formatNumber(v.views)}</div>
                        <div className="text-[10px] text-[#666E7D]">Views</div>
                      </div>
                      <div className="hidden sm:block">
                        <div className="font-medium text-[#141519]">{formatNumber(v.likes)}</div>
                        <div className="text-[10px] text-[#666E7D]">Likes</div>
                      </div>
                      <div className="hidden sm:block">
                        <div className="font-medium text-[#141519]">{formatNumber(v.comments)}</div>
                        <div className="text-[10px] text-[#666E7D]">Comments</div>
                      </div>
                      {v.url && (
                        <a
                          href={v.url}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded p-1.5 text-[#666E7D] hover:bg-[#141519]/[0.06] hover:text-[#141519]"
                        >
                          <ExternalLink size={13} />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* YouTube Analytics API Modal */}
      {isYtModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-xl border border-[#141519]/12 bg-white p-6 shadow-[0_24px_64px_rgba(20,21,25,0.22)]">
            <div className="flex items-center justify-between border-b border-[#141519]/10 pb-3.5">
              <div className="flex items-center gap-2">
                <YoutubeIcon className="w-4 h-4 text-red-500" />
                <h3 className="text-sm font-semibold text-[#141519]">YouTube Analytics API</h3>
              </div>
              <button
                type="button"
                onClick={() => setIsYtModalOpen(false)}
                className="rounded-md p-1 text-[#666E7D] hover:text-[#141519] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            {/* Option Tabs */}
            <div className="mt-4 grid grid-cols-2 gap-1 rounded-lg border border-[#141519]/10 bg-[#F3EFE6] p-1">
              <button
                type="button"
                onClick={() => {
                  setYtModalTab("option1");
                  setYtError(null);
                }}
                className={`rounded-md py-1.5 text-xs font-medium transition cursor-pointer ${
                  ytModalTab === "option1"
                    ? "bg-white text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.08)]"
                    : "text-[#666E7D] hover:text-[#141519]"
                }`}
              >
                Option 1: API Key (Stats)
              </button>
              <button
                type="button"
                onClick={() => {
                  setYtModalTab("option2");
                  setYtError(null);
                }}
                className={`rounded-md py-1.5 text-xs font-medium transition cursor-pointer ${
                  ytModalTab === "option2"
                    ? "bg-white text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.08)]"
                    : "text-[#666E7D] hover:text-[#141519]"
                }`}
              >
                Option 2: OAuth (Retention)
              </button>
            </div>

            <form onSubmit={handleSaveYouTubeApi} className="mt-4 space-y-3.5" autoComplete="off">
              {ytModalTab === "option1" ? (
                <>
                  <div className="rounded-lg border border-[#141519]/10 bg-[#FAF8F3] px-3 py-2.5 text-[11px] leading-relaxed text-[#4B5260] space-y-1">
                    <p className="font-semibold text-[#141519]">Option 1 — Quick YouTube Channel Stats:</p>
                    <ul className="list-disc pl-4 space-y-1 text-[#4B5260]">
                      <li>
                        <span className="font-medium text-[#141519]">API Key:</span> In{" "}
                        <a
                          href="https://console.cloud.google.com/apis/credentials"
                          target="_blank"
                          rel="noreferrer"
                          className="underline decoration-[#141519]/30 hover:text-[#2546D8]"
                        >
                          Google Cloud Credentials
                        </a>
                        , click <strong>Show key</strong> next to your API key (starts with <code className="text-[#141519]">AIzaSy...</code>) and copy it.
                      </li>
                      <li>
                        <span className="font-medium text-[#141519]">Channel ID / @Handle:</span> Your YouTube channel ID (e.g. <code className="text-[#141519]">UCfitaW1RjKzcXd6Y_MT_72Q</code>) or <code className="text-[#141519]">@handle</code>.
                      </li>
                    </ul>
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                      YouTube API Key
                    </label>
                    <input
                      type="password"
                      value={ytApiKey}
                      onChange={(e) => setYtApiKey(e.target.value)}
                      placeholder="AIzaSy..."
                      required
                      className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none font-mono"
                    />
                    <p className="mt-1 text-[10px] text-[#666E7D]">
                      Ensure you copy the full key string starting with AIzaSy... from Google Cloud.
                    </p>
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                      Channel ID or @Handle
                    </label>
                    <input
                      type="text"
                      value={ytChannelId}
                      onChange={(e) => setYtChannelId(e.target.value)}
                      placeholder="UCfitaW1RjKzcXd6Y_MT_72Q or @yourchannel"
                      required
                      className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                    />
                  </div>
                </>
              ) : (
                <>
                  <div className="rounded-lg border border-[#141519]/10 bg-[#FAF8F3] px-3 py-2.5 text-[11px] leading-relaxed text-[#4B5260] space-y-1">
                    <p className="font-semibold text-[#141519]">Option 2 — Deep Analytics &amp; Retention (OAuth):</p>
                    <ul className="list-disc pl-4 space-y-1 text-[#4B5260]">
                      <li>
                        Open{" "}
                        <a
                          href="https://developers.google.com/oauthplayground/"
                          target="_blank"
                          rel="noreferrer"
                          className="underline decoration-[#141519]/30 hover:text-[#2546D8]"
                        >
                          OAuth 2.0 Playground
                        </a>.
                      </li>
                      <li>
                        In Step 1, select <code className="text-[#141519]">yt-analytics.readonly</code> &amp; <code className="text-[#141519]">youtube.readonly</code>.
                      </li>
                      <li>
                        Click <strong>Authorize APIs</strong>, sign in with your channel, and in Step 2 click <strong>Exchange authorization code for tokens</strong>.
                      </li>
                    </ul>
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                      Channel ID or @Handle
                    </label>
                    <input
                      type="text"
                      value={ytChannelId}
                      onChange={(e) => setYtChannelId(e.target.value)}
                      placeholder="UC... or @yourchannel"
                      className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-[#4B5260]">
                      OAuth Access Token
                    </label>
                    <input
                      type="password"
                      value={ytOAuthToken}
                      onChange={(e) => setYtOAuthToken(e.target.value)}
                      placeholder="ya29...."
                      required
                      className="h-9 w-full rounded-md border border-[#141519]/12 bg-white px-3 text-xs text-[#141519] placeholder-[#8A919E] focus:border-[#2546D8] focus:ring-2 focus:ring-[#2546D8]/15 focus:outline-none font-mono"
                    />
                  </div>
                </>
              )}

              {ytError && (
                <p className="rounded-md border border-rose-600/25 bg-rose-50 px-3 py-2 text-[11px] font-medium text-rose-800">
                  {ytError}
                </p>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsYtModalOpen(false)}
                  className="h-9 rounded-md border border-[#141519]/12 px-3.5 text-xs font-medium text-[#4B5260] hover:bg-[#FAF8F3] hover:text-[#141519] cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingYt}
                  className="inline-flex h-9 items-center gap-2 rounded-md bg-[#141519] px-4 text-xs font-semibold text-[#FAF8F3] hover:bg-[#2546D8] disabled:opacity-50 cursor-pointer"
                >
                  {savingYt && <Loader2 size={13} className="animate-spin" />}
                  <span>Connect &amp; Load Analytics</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
