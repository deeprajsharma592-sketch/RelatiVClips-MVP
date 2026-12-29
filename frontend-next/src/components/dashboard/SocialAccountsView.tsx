"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Calendar,
  CheckCircle2,
  Clock3,
  KeyRound,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import {
  ConnectedAccount,
  SocialPlatform,
  connectSocialAccount,
  disconnectSocialAccount,
  fetchSocialAccounts,
  refreshSocialAccount,
  startSocialOAuth,
  updateSocialAccount,
} from "@/lib/socials";
import { SOCIAL_AUTO_REFRESH_MS, type CalendarCache } from "@/lib/calendarCache";

export function YoutubeIcon({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
    </svg>
  );
}

export function TiktokIcon({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.24 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z" />
    </svg>
  );
}

export function InstagramIcon({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zm0-2.163c-3.259 0-3.667.014-4.947.072-4.358.2-6.78 2.618-6.98 6.98-.059 1.281-.073 1.689-.073 4.948 0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98 1.281.058 1.689.072 4.948.072 3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98-1.281-.059-1.69-.073-4.949-.073zm0 5.838c-3.403 0-6.162 2.759-6.162 6.162s2.759 6.163 6.162 6.163 6.162-2.759 6.162-6.163c0-3.403-2.759-6.162-6.162-6.162zm0 10.162c-2.209 0-4-1.79-4-4 0-2.209 1.791-4 4-4s4 1.791 4 4c0 2.21-1.791 4-4 4zm6.406-11.845c-.796 0-1.441.645-1.441 1.44s.645 1.44 1.441 1.44c.795 0 1.439-.645 1.439-1.44s-.644-1.44-1.439-1.44z" />
    </svg>
  );
}

type PlatformCard = {
  id: string;
  label: string;
  subtitle: string;
  accentClass: string;
  status: "live" | "soon";
  soonCopy?: string;
};

const CONNECT_COPY: Record<
  string,
  {
    title: string;
    subtitle: string;
    hint: string;
    channelLabel: string;
    channelPlaceholder: string;
    channelRequired: boolean;
    docsUrl: string;
    docsLabel: string;
    secondaryDocsUrl?: string;
    secondaryDocsLabel?: string;
  }
> = {
  instagram: {
    title: "Connect Instagram",
    subtitle: "Reels publishing — early access",
    hint:
      "Meta OAuth is coming soon. For now, open Graph API Explorer with your app, add instagram_basic, " +
      "instagram_content_publish, pages_show_list and pages_read_engagement, and generate a token for a " +
      "Facebook account that manages your Instagram Creator/Business account. Then extend it to a 60-day " +
      "token in Access Token Debugger. The Instagram account must be linked to a Facebook Page.",
    channelLabel: "Instagram Business Account ID (optional, auto-detected)",
    channelPlaceholder: "178414...",
    channelRequired: false,
    docsUrl: "https://developers.facebook.com/tools/explorer/",
    docsLabel: "Meta Graph API Explorer",
    secondaryDocsUrl: "https://developers.facebook.com/tools/debug/accesstoken/",
    secondaryDocsLabel: "Extend token to 60 days",
  },
  tiktok: {
    title: "Connect TikTok",
    subtitle: "TikTok Content Posting API",
    hint: "Use an access token with user.info.basic and video.publish. The TikTok app must have Content Posting API approval.",
    channelLabel: "TikTok open_id (optional, auto-detected)",
    channelPlaceholder: "open_id...",
    channelRequired: false,
    docsUrl: "https://developers.tiktok.com/doc/content-posting-api-get-started/",
    docsLabel: "TikTok Content Posting API docs",
  },
  linkedin: {
    title: "Connect LinkedIn",
    subtitle: "LinkedIn video API",
    hint: "Use an access token with w_member_social. The member URN is auto-detected from the token.",
    channelLabel: "Person URN (optional, auto-detected)",
    channelPlaceholder: "urn:li:person:...",
    channelRequired: false,
    docsUrl: "https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api",
    docsLabel: "LinkedIn Videos API docs",
  },
  facebook: {
    title: "Connect Facebook",
    subtitle: "Facebook Page Reels API",
    hint: "Use a Page access token with pages_manage_posts and pages_read_engagement.",
    channelLabel: "Facebook Page ID",
    channelPlaceholder: "1234567890",
    channelRequired: true,
    docsUrl: "https://developers.facebook.com/docs/video-api/guides/reels-publishing/",
    docsLabel: "Facebook Reels publishing docs",
  },
};

const PLATFORMS: PlatformCard[] = [
  {
    id: "youtube",
    label: "YouTube",
    subtitle: "Shorts publishing & analytics",
    accentClass: "bg-red-600 text-white",
    status: "live",
  },
  {
    id: "instagram",
    label: "Instagram",
    subtitle: "Reels publishing — token connect",
    accentClass: "bg-gradient-to-tr from-amber-500 via-pink-500 to-purple-600 text-white",
    status: "live",
  },
  {
    id: "tiktok",
    label: "TikTok",
    subtitle: "Short-form video publishing",
    accentClass: "bg-[#0B0C0E] text-[#F2EFE9] ring-1 ring-[#F2EFE9]/15",
    status: "live",
  },
  {
    id: "linkedin",
    label: "LinkedIn",
    subtitle: "B2B video posts",
    accentClass: "bg-[#0A66C2] text-white",
    status: "live",
  },
  {
    id: "x",
    label: "X",
    subtitle: "Posts, threads & audience insights",
    accentClass: "bg-[#0B0C0E] text-[#F2EFE9] ring-1 ring-[#F2EFE9]/15",
    status: "soon",
    soonCopy: "X publishing is planned after OAuth review.",
  },
  {
    id: "facebook",
    label: "Facebook",
    subtitle: "Page Reels publishing",
    accentClass: "bg-[#1877F2] text-white",
    status: "live",
  },
  {
    id: "threads",
    label: "Threads",
    subtitle: "Threads video posts & insights",
    accentClass: "bg-[#0B0C0E] text-[#F2EFE9] ring-1 ring-[#F2EFE9]/15",
    status: "soon",
    soonCopy: "Threads publishing is on the roadmap.",
  },
  {
    id: "pinterest",
    label: "Pinterest",
    subtitle: "Video Pins & analytics",
    accentClass: "bg-[#E60023] text-white",
    status: "soon",
    soonCopy: "Pinterest video Pins are planned.",
  },
  {
    id: "bluesky",
    label: "Bluesky",
    subtitle: "Short posts & custom feeds",
    accentClass: "bg-[#0285FF] text-white",
    status: "soon",
    soonCopy: "Bluesky publishing is planned.",
  },
];

export function PlatformMark({
  platform,
  compact = false,
}: {
  platform: string;
  compact?: boolean;
}) {
  const iconClass = compact ? "w-3.5 h-3.5" : "w-5 h-5";
  if (platform === "youtube") return <YoutubeIcon className={iconClass} />;
  if (platform === "instagram") return <InstagramIcon className={iconClass} />;
  if (platform === "tiktok") return <TiktokIcon className={iconClass} />;
  const mark: Record<string, string> = {
    linkedin: "in",
    x: "X",
    facebook: "f",
    threads: "@",
    pinterest: "P",
    bluesky: "B",
  };
  return (
    <span className={`${compact ? "text-[10px]" : "text-[15px]"} font-black leading-none tracking-tight`}>
      {mark[platform] ?? "•"}
    </span>
  );
}

function connectionErrorMessage(reason: string) {
  switch (reason) {
    case "access_denied":
      return "You declined access. Connect again when you’re ready.";
    case "missing_permissions":
      return "Approve all requested YouTube permissions to connect your channel.";
    case "missing_refresh_token":
      return "Google didn’t grant ongoing access. Reconnect YouTube and approve access when prompted.";
    case "invalid_state":
    case "state_mismatch":
    case "missing_code":
      return "The connection link expired or was incomplete. Start again from Social accounts.";
    case "token_exchange_failed":
      return "RelatiV couldn’t finish authorization with the provider. Reconnect once. If it fails again, contact support.";
    case "channel_lookup_failed":
      return "RelatiV couldn’t retrieve the channel. Check that your selected account has a channel and permission to manage it.";
    case "account_save_failed":
      return "RelatiV couldn’t save the connection. Please try again later.";
    default:
      return "The connection could not be completed. Try connecting again.";
  }
}

export default function SocialAccountsView({
  cache,
  onOpenCalendar,
}: {
  cache?: CalendarCache;
  onOpenCalendar?: () => void;
}) {
  const searchParams = useSearchParams();
  const oauthError = searchParams.get("oauth_error");
  const initialAccounts = cache?.accounts.read();
  const [accounts, setAccounts] = useState<ConnectedAccount[]>(initialAccounts?.accounts ?? []);
  const [oauthAvailable, setOauthAvailable] = useState<{
    youtube: boolean;
    instagram: boolean;
    tiktok: boolean;
    linkedin: boolean;
    facebook: boolean;
  }>({
    youtube: Boolean(initialAccounts?.oauth_available.youtube),
    instagram: Boolean(initialAccounts?.oauth_available.instagram),
    tiktok: Boolean(initialAccounts?.oauth_available.tiktok),
    linkedin: Boolean(initialAccounts?.oauth_available.linkedin),
    facebook: Boolean(initialAccounts?.oauth_available.facebook),
  });
  const [loading, setLoading] = useState(!initialAccounts);
  const [hasLoaded, setHasLoaded] = useState(Boolean(initialAccounts));
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [modalPlatform, setModalPlatform] = useState<SocialPlatform | null>(null);
  const [channelIdInput, setChannelIdInput] = useState("");
  const [accessTokenInput, setAccessTokenInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const [reload, setReload] = useState(0);
  useEffect(() => {
    let current = true;
    const req = cache ? cache.accounts.refresh() : fetchSocialAccounts();
    req
      .then((res) => {
        if (!current) return;
        setAccounts(res.accounts);
        setOauthAvailable({
          youtube: Boolean(res.oauth_available.youtube),
          instagram: Boolean(res.oauth_available.instagram),
          tiktok: Boolean(res.oauth_available.tiktok),
          linkedin: Boolean(res.oauth_available.linkedin),
          facebook: Boolean(res.oauth_available.facebook),
        });
        setHasLoaded(true);
        setError(null);
      })
      .catch((err) => {
        if (current) setError(err instanceof Error ? err.message : "Failed to load social accounts.");
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => { current = false; };
  }, [cache, reload]);

  // Fixed-interval background refresh (every 60s while visible; retry in 5s after a transient outage).
  useEffect(() => {
    const delay = error && !hasLoaded ? 5000 : SOCIAL_AUTO_REFRESH_MS;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        setReload((value) => value + 1);
      }
    }, delay);
    return () => window.clearInterval(timer);
  }, [error, hasLoaded]);

  const connect = (platform: SocialPlatform, existing?: ConnectedAccount) => {
    if (platform === "youtube") {
      setError(null);
      void handleOAuth("youtube");
      return;
    }
    setModalPlatform(platform);
    setChannelIdInput(existing?.platform_account_id || existing?.handle || "");
    setAccessTokenInput("");
    setModalError(null);
  };

  const handleOAuth = async (platform: SocialPlatform) => {
    setModalError(null);
    setSubmitting(true);
    try {
      const { auth_url } = await startSocialOAuth(platform);
      window.location.assign(auth_url);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not start OAuth flow.";
      if (platform === "instagram" && modalPlatform) setModalError(message);
      else setError(message);
      setSubmitting(false);
    }
  };

  const handleConnectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!modalPlatform) return;
    const copy = CONNECT_COPY[modalPlatform];
    if (!accessTokenInput.trim()) {
      setModalError("Enter an access token to verify this account.");
      return;
    }
    if (copy?.channelRequired && !channelIdInput.trim()) {
      setModalError("Enter the Facebook Page ID for this account.");
      return;
    }
    setModalError(null);
    setSubmitting(true);
    try {
      await connectSocialAccount({
        platform: modalPlatform,
        channel_id: channelIdInput.trim() || undefined,
        access_token: accessTokenInput.trim(),
      });
      setModalPlatform(null);
      cache?.analytics.clear();
      setReload((value) => value + 1);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Connection failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleAutoPublish = async (acc: ConnectedAccount) => {
    setBusyId(acc.id);
    try {
      const res = await updateSocialAccount(acc.id, { auto_publish: !acc.auto_publish });
      setAccounts((prev) => prev.map((a) => (a.id === acc.id ? res.account : a)));
      cache?.updateAccounts((prev) => prev.map((a) => (a.id === acc.id ? res.account : a)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update account.");
    } finally {
      setBusyId(null);
    }
  };

  const handleRefresh = async (acc: ConnectedAccount) => {
    setBusyId(acc.id);
    try {
      const res = await refreshSocialAccount(acc.id);
      setAccounts((prev) => prev.map((a) => (a.id === acc.id ? res.account : a)));
      cache?.updateAccounts((prev) => prev.map((a) => (a.id === acc.id ? res.account : a)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not refresh account.");
    } finally {
      setBusyId(null);
    }
  };

  const handleDisconnect = async (acc: ConnectedAccount) => {
    setBusyId(acc.id);
    try {
      await disconnectSocialAccount(acc.id);
      setAccounts((prev) => prev.filter((a) => a.id !== acc.id));
      cache?.updateAccounts((prev) => prev.filter((a) => a.id !== acc.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not disconnect account.");
    } finally {
      setBusyId(null);
    }
  };

  const byPlatform = new Map(accounts.map((a) => [a.platform, a]));
  const modalCopy = modalPlatform ? CONNECT_COPY[modalPlatform] : null;
  const modalCard = modalPlatform
    ? PLATFORMS.find((platform) => platform.id === modalPlatform)
    : undefined;

  return (
    <div className="mx-auto max-w-4xl space-y-6 pb-16">
      {/* Clean Header */}
      <div className="flex flex-col gap-3 border-b border-[#F2EFE9]/[0.08] pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#F2EFE9]">
            Social accounts
          </h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-[#F2EFE9]/62">
            Connect your accounts to schedule posts and track performance.
          </p>
        </div>
        {onOpenCalendar && (
          <button
            type="button"
            onClick={onOpenCalendar}
            className="inline-flex h-9 items-center gap-2 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3.5 text-xs font-medium text-[#F2EFE9] transition hover:border-[#F2EFE9]/22 hover:bg-[#242833] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <Calendar size={14} />
            <span>Open calendar</span>
          </button>
        )}
      </div>

      {oauthError && (
        <p role="alert" className="rounded-lg border border-rose-500/25 bg-rose-500/15 px-4 py-2.5 text-xs font-medium text-rose-300">
          {connectionErrorMessage(oauthError)}
        </p>
      )}
      {error && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/25 bg-rose-500/15 px-4 py-2.5 text-xs font-medium text-rose-300">
          <span>{error}{!hasLoaded ? " — Reconnecting automatically…" : ""}</span>
          <button
            type="button"
            onClick={() => { setError(null); setLoading(!hasLoaded); setReload((v) => v + 1); }}
            className="shrink-0 rounded-md border border-rose-500/30 bg-[#15171C] px-2.5 py-1 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/20 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            Retry now
          </button>
        </div>
      )}

      {/* Platform Connection Cards */}
      {loading || (!hasLoaded && Boolean(error)) ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-48 animate-pulse motion-reduce:animate-none rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C]"
            />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {PLATFORMS.map((plat) => {
            const platform = plat.id as SocialPlatform;
            const acc = byPlatform.get(platform);
            const unavailable = plat.id === "youtube" && !oauthAvailable.youtube;
            const isBusy = acc ? busyId === acc.id : false;
            const isSoon = plat.status === "soon";

            return (
              <div
                key={plat.id}
                className="flex flex-col justify-between rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] p-5 shadow-[0_2px_10px_rgba(0,0,0,0.28)] transition hover:border-[#F2EFE9]/16"
              >
                {/* Top row */}
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    {acc?.avatar_url ? (
                      <img
                        src={acc.avatar_url}
                        alt={acc.name}
                        className="h-10 w-10 rounded-lg object-cover border border-[#F2EFE9]/12 shrink-0"
                      />
                    ) : (
                      <div
                        className={`flex h-10 w-10 items-center justify-center rounded-lg shrink-0 ${plat.accentClass}`}
                      >
                        <PlatformMark platform={plat.id} />
                      </div>
                    )}

                    <div className="min-w-0">
                      <h2 className="truncate text-sm font-semibold text-[#F2EFE9]">
                        {acc ? acc.name : plat.label}
                      </h2>
                      <p className="truncate text-xs text-[#F2EFE9]/60">
                        {acc ? acc.handle : plat.subtitle}
                      </p>
                    </div>
                  </div>

                  {isSoon ? (
                    <span className="rounded-full border border-[#E8A849]/30 bg-[#E8A849]/15 px-2.5 py-0.5 text-[11px] font-medium text-[#E8A849] shrink-0">
                      Coming soon
                    </span>
                  ) : acc ? (
                    <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/25 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 shrink-0">
                      <CheckCircle2 size={11} />
                      Connected
                    </span>
                  ) : (
                    <span className="rounded-full border border-[#F2EFE9]/10 bg-[#1D2028] px-2.5 py-0.5 text-[11px] font-medium text-[#F2EFE9]/55 shrink-0">
                      {unavailable ? "Unavailable" : "Not linked"}
                    </span>
                  )}
                </div>

                {/* Middle metadata */}
                <div className="my-4 rounded-lg border border-[#F2EFE9]/[0.07] bg-[#0E0F12]/70 px-3.5 py-2.5 text-xs">
                  {acc ? (
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[#F2EFE9]/55">Audience</span>
                      <span className="font-semibold text-[#F2EFE9] tabular-nums">{acc.followers}</span>
                    </div>
                  ) : isSoon ? (
                    <p className="text-[#F2EFE9]/62 leading-relaxed">
                      {plat.soonCopy}
                    </p>
                  ) : (
                    <p className="text-[#F2EFE9]/62 leading-relaxed">
                      {plat.id === "youtube"
                        ? unavailable
                          ? "YouTube connections are currently unavailable for this account."
                          : "Choose your channel in Google and approve access. RelatiV will sync your channel automatically."
                        : CONNECT_COPY[plat.id]?.hint ??
                          "Connect this platform to enable scheduling and publishing."}
                    </p>
                  )}
                  {acc && (
                    <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-[#F2EFE9]/55">Capabilities</span>
                      <span className="text-[#F2EFE9]/75">
                        {acc.can_publish
                          ? acc.platform === "youtube"
                            ? "Publish clips + Analytics"
                            : acc.platform === "instagram"
                              ? "Publish + Schedule + Analytics"
                              : "Publish + Schedule"
                          : "Analytics & Schedule"}
                      </span>
                    </div>
                  )}
                </div>

                {/* Bottom actions */}
                {acc ? (
                  <div className="flex items-center justify-between border-t border-[#F2EFE9]/[0.08] pt-3">
                    {acc.platform === "youtube" ? (
                      <span className="text-[11px] text-[#F2EFE9]/60">
                        Each YouTube upload is confirmed separately.
                      </span>
                    ) : (
                      <label className="flex items-center gap-2 cursor-pointer select-none">
                        <input
                          type="checkbox"
                          checked={acc.auto_publish}
                          disabled={isBusy}
                          onChange={() => handleToggleAutoPublish(acc)}
                          className="sr-only peer"
                        />
                        <div className="relative h-4 w-7 rounded-full bg-[#2B303C] after:absolute after:top-[2px] after:left-[2px] after:h-3 after:w-3 after:rounded-full after:bg-[#F2EFE9] after:transition-all peer-checked:bg-emerald-500 peer-checked:after:translate-x-full peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[#4D74FF]" />
                        <span className="text-xs text-[#F2EFE9]/70">Auto-post scheduled clips</span>
                      </label>
                    )}

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => connect(platform, acc)}
                        disabled={isBusy || submitting || unavailable}
                        className="rounded-md px-2 py-1 text-[11px] text-[#F2EFE9]/55 hover:bg-[#1D2028] hover:text-[#F2EFE9] transition cursor-pointer disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                        title={unavailable ? "YouTube reconnection unavailable" : plat.id === "youtube" ? "Reconnect YouTube" : "Update API credentials"}
                      >
                        <KeyRound size={13} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRefresh(acc)}
                        disabled={isBusy}
                        className="rounded-md px-2 py-1 text-[11px] text-[#F2EFE9]/55 hover:bg-[#1D2028] hover:text-[#F2EFE9] transition cursor-pointer disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                        title="Refresh channel stats"
                      >
                        <RefreshCw size={13} className={isBusy ? "animate-spin motion-reduce:animate-none" : ""} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDisconnect(acc)}
                        disabled={isBusy}
                        className="rounded-md px-2 py-1 text-[11px] text-[#F2EFE9]/55 hover:bg-rose-500/15 hover:text-rose-300 transition cursor-pointer disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                        title="Disconnect account"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                ) : isSoon ? (
                  <button
                    type="button"
                    disabled
                    className="flex h-9 w-full items-center justify-center gap-2 rounded-md border border-[#F2EFE9]/[0.08] bg-[#1D2028]/60 text-xs font-semibold text-[#F2EFE9]/35 cursor-not-allowed"
                  >
                    <Clock3 size={14} />
                    <span>Coming soon</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={submitting || unavailable}
                    onClick={() => connect(platform)}
                    className="flex h-9 w-full items-center justify-center gap-2 rounded-md bg-[#4D74FF] text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    <Plus size={14} />
                    <span>{unavailable ? "YouTube unavailable" : "Connect " + plat.label}</span>
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      <p className="text-[11px] leading-relaxed text-[#F2EFE9]/50">
        Instagram is in token-connect early access while Meta App Review is
        pending. Platforms marked Coming soon don’t accept credentials yet.
      </p>

      {/* Connect / API Credentials Modal */}
      {modalPlatform && modalCopy && modalCard && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080B]/80 p-4 backdrop-blur-md"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !submitting) setModalPlatform(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="connect-social-modal-title"
            className="w-full max-w-md rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-6 text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.65)]"
          >
            <div className="flex items-center justify-between border-b border-[#F2EFE9]/[0.08] pb-4">
              <div className="flex items-center gap-2.5">
                <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${modalCard.accentClass}`}>
                  <PlatformMark platform={modalPlatform} />
                </div>
                <div>
                  <h3 id="connect-social-modal-title" className="text-sm font-semibold text-[#F2EFE9]">{modalCopy.title}</h3>
                  <p className="text-[11px] text-[#F2EFE9]/60">{modalCopy.subtitle}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setModalPlatform(null)}
                aria-label="Close"
                className="rounded-md p-1.5 text-[#F2EFE9]/60 hover:bg-[#1D2028] hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <X size={16} />
              </button>
            </div>

            <div className="mt-4 space-y-4">
              {modalPlatform === "instagram" && (
                <>
                  {oauthAvailable.instagram ? (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleOAuth("instagram")}
                      className="flex h-10 w-full items-center justify-center gap-2 rounded-md bg-[#4D74FF] text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] transition cursor-pointer disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                    >
                      <Link2 size={14} />
                      <span>Continue with Meta</span>
                    </button>
                  ) : (
                    <div className="rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-3 py-2.5 text-[11px] leading-relaxed text-[#F2EFE9]/70">
                      <p className="font-semibold text-[#F2EFE9]">Meta OAuth — coming soon</p>
                      <p>We are waiting on Meta App Review. Until then, connect with a token below.</p>
                    </div>
                  )}
                  <div className="relative flex items-center py-1">
                    <div className="flex-grow border-t border-[#F2EFE9]/[0.08]" />
                    <span className="mx-3 text-[10px] font-medium text-[#F2EFE9]/50">
                      {oauthAvailable.instagram ? "or enter API credentials" : "Connect with a token"}
                    </span>
                    <div className="flex-grow border-t border-[#F2EFE9]/[0.08]" />
                  </div>
                </>
              )}

              <form onSubmit={handleConnectSubmit} className="space-y-3" autoComplete="off">
                <div className="rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-3 py-2.5 text-[11px] leading-relaxed text-[#F2EFE9]/70 space-y-1">
                  <p className="font-semibold text-[#F2EFE9]">Where to get this token:</p>
                  <p>{modalCopy.hint}</p>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5">
                    <a
                      href={modalCopy.docsUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-block text-[#8BA6FF] underline decoration-[#8BA6FF]/40 hover:text-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
                    >
                      {modalCopy.docsLabel}
                    </a>
                    {modalCopy.secondaryDocsUrl && (
                      <a
                        href={modalCopy.secondaryDocsUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-block text-[#8BA6FF] underline decoration-[#8BA6FF]/40 hover:text-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
                      >
                        {modalCopy.secondaryDocsLabel}
                      </a>
                    )}
                  </div>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    Access token
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    required
                    value={accessTokenInput}
                    onChange={(e) => setAccessTokenInput(e.target.value)}
                    placeholder="Paste access token"
                    className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none font-mono"
                  />
                  {modalPlatform === "instagram" && (
                    <p className="mt-1 text-[10px] leading-relaxed text-[#E8A849]">
                      Short-lived tokens stop publishing after about an hour. Use the extended 60-day token for scheduled posts.
                    </p>
                  )}
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#F2EFE9]/70">
                    {modalCopy.channelLabel}
                  </label>
                  <input
                    type="text"
                    required={modalCopy.channelRequired}
                    value={channelIdInput}
                    onChange={(e) => setChannelIdInput(e.target.value)}
                    placeholder={modalCopy.channelPlaceholder}
                    className="h-9 w-full rounded-md border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 text-xs text-[#F2EFE9] placeholder-[#F2EFE9]/35 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none font-mono"
                  />
                </div>

                {modalError && (
                  <p className="rounded-md border border-rose-500/25 bg-rose-500/15 px-3 py-2 text-[11px] font-medium text-rose-300">
                    {modalError}
                  </p>
                )}

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setModalPlatform(null)}
                    className="h-9 rounded-md border border-[#F2EFE9]/12 bg-[#1D2028] px-3.5 text-xs font-medium text-[#F2EFE9]/80 hover:border-[#F2EFE9]/22 hover:text-[#F2EFE9] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="inline-flex h-9 items-center gap-2 rounded-md bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] hover:bg-[#3D64F0] disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  >
                    {submitting && <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />}
                    <span>Save &amp; Verify</span>
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
