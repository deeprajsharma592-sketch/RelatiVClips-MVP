"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { Bell, ChevronDown, ExternalLink, History, Loader2, Zap } from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import { getAccountPlan } from "@/lib/account-plan";
import { fetchCredits, type CreditSummary } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import { creditBalanceView, formatCreditBalance, scopedToAccount } from "@/lib/authSession";


import type { ClipPricing } from "./ClipControls";
import { BASE_CREDITS_PER_CLIP, POLISH_CREDITS_PER_CLIP } from "@/lib/creator-pricing";

interface StudioHeaderProps { onPricing?: (pricing:ClipPricing)=>void; dark?: boolean; onOpenUpgrade: () => void }

const updates = [
  {
    title: "Auto Headlines just got a glow up with new styles",
    description: "Turn on Auto Headline and every clip opens with a stronger line, in whatever style you pick.",
    href: "/dashboard?tab=brand-kit",
  },
  {
    title: "Bring in your audio from a file or a link",
    description: "Open Audio and click Upload to bring in a track, however you have it.",
    href: "/dashboard?tab=assets",
  },
  {
    title: "Now publish to Pinterest, Threads, and Bluesky",
    description: "Connect your Pinterest, Threads, or Bluesky account and publish directly from RelatiV.",
    href: "/dashboard?tab=socials",
  },
  {
    title: "Generate animated video assets in one prompt",
    description: "Create B-Rolls, intro/outros, or any motion assets you want in Motion Studio.",
    href: "/changelog",
  },
];

const CREDIT_KIND_LABELS: Record<string, string> = {
  generation_reservation: "Clip generation",
  remake_reservation: "Remake",
  failed_job_refund: "Failed job refund",
  job_settlement: "Unused credits refunded",
  starter_grant: "Welcome credits",
  plan_credit_grant: "Plan credits",
  polar_subscription_credit_grant: "Subscription credits",
  polar_subscription_credit_removal: "Subscription credits expired",
};

function creditKindLabel(kind: string, amount: number): string {
  if (kind === "job_settlement" && amount <= 0) return "Job settlement";
  return (
    CREDIT_KIND_LABELS[kind] ??
    kind.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase())
  );
}

function creditKindDetail(kind: string, details?: Record<string, unknown> | null): string {
  const info = details || {};
  const clips = Number(
    kind === "job_settlement" || kind === "failed_job_refund"
      ? info.output_clips
      : info.requested_clips,
  );
  if (Number.isFinite(clips) && clips > 0) {
    return `${clips} clip${clips === 1 ? "" : "s"}`;
  }
  if (kind === "failed_job_refund") return "Full refund";
  return "";
}

function formatCreditDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function StudioHeader({ dark, onOpenUpgrade, onPricing }: StudioHeaderProps) {
  const { user, loading } = useAuth();
  const isAdmin = !loading && !user?.profile_pending && Boolean(user?.is_admin);
  const isFree = !isAdmin && !loading && !user?.profile_pending && getAccountPlan(user?.plan_tier)?.isFree;
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const userStateKey = user
    ? `${user.id}:${user.credit_balance}:${Boolean(user.profile_pending)}:${Boolean(user.balance_offline)}`
    : "anon";
  const [creditOverride, setCreditOverride] = useState<{ key: string; balance: number } | null>(null);
  const panelId = useId();
  const panelRef = useRef<HTMLElement>(null);
  const bellRef = useRef<HTMLButtonElement>(null);

  const [creditsOpen, setCreditsOpen] = useState(false);
  // Credit data is tagged with the account that produced it, so a reload into a
  // different sign-in can never show the previous account's history.
  const [historyByAccount, setHistoryByAccount] = useState<{ userId: string; summary: CreditSummary } | null>(null);
  const [historyErrorByAccount, setHistoryErrorByAccount] = useState<{ userId: string; message: string } | null>(null);
  const creditsPanelId = useId();
  const creditsButtonRef = useRef<HTMLButtonElement>(null);
  const creditsPanelRef = useRef<HTMLElement>(null);
  const creditFetchInFlight = useRef(false);
  const lastSummaryBalance = useRef<number | null>(null);

  const activeUserId = user?.id ?? null;
  const creditHistory = scopedToAccount(historyByAccount, activeUserId)?.summary ?? null;
  const historyError = scopedToAccount(historyErrorByAccount, activeUserId)?.message ?? null;

  const applyCreditSummary = useCallback((userId: string, summary: CreditSummary) => {
    lastSummaryBalance.current = summary.balance;
    setHistoryByAccount({ userId, summary });
    setHistoryErrorByAccount(null);
  }, []);

  const loadCreditSummary = useCallback(async () => {
    const account = activeUserId;
    if (!account || creditFetchInFlight.current) return;
    creditFetchInFlight.current = true;
    try {
      applyCreditSummary(account, await fetchCredits());
    } catch (err) {
      setHistoryErrorByAccount({
        userId: account,
        message: err instanceof Error ? err.message : "Could not load credit history.",
      });
    } finally {
      creditFetchInFlight.current = false;
    }
  }, [activeUserId, applyCreditSummary]);

  useEffect(() => {
    const onCreditsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ balance?: unknown }>).detail;
      if (typeof detail?.balance === "number" && Number.isFinite(detail.balance)) {
        setCreditOverride({ key: userStateKey, balance: detail.balance });
        if (lastSummaryBalance.current !== null && detail.balance !== lastSummaryBalance.current) {
          void loadCreditSummary();
        }
      }
    };
    window.addEventListener("relativ:credits-updated", onCreditsUpdated);
    return () => window.removeEventListener("relativ:credits-updated", onCreditsUpdated);
  }, [userStateKey, loadCreditSummary]);

  useEffect(() => {
    // Refetch as soon as an account is known — including before /auth/me
    // resolves, so a reload shows the real balance instead of a placeholder —
    // and again whenever the signed-in account changes.
    if (loading || !activeUserId) return;
    let active = true;
    fetchCredits()
      .then((summary) => {
        if (active) applyCreditSummary(activeUserId, summary);
      })
      .catch((err) => {
        if (active) {
          setHistoryErrorByAccount({
            userId: activeUserId,
            message: err instanceof Error ? err.message : "Could not load credit history.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [loading, activeUserId, applyCreditSummary]);

  const activeOverride = creditOverride && creditOverride.key === userStateKey ? creditOverride.balance : null;
  const balanceView = creditBalanceView({
    authLoading: loading,
    userId: activeUserId,
    creditBalance: user?.credit_balance,
    creditsPending: user?.credits_pending ?? user?.profile_pending,
    balanceOffline: user?.balance_offline,
    override: activeOverride,
    historyBalance: creditHistory?.balance ?? null,
  });
  // `…` while this account's credits are still syncing, `—` when unavailable.
  const displayedBalance = formatCreditBalance(balanceView);
  const hasVerifiedBalance = balanceView.balance !== null;
  const isOffline = balanceView.offline;
  const usedCredits = typeof creditHistory?.used === "number" ? creditHistory.used : null;
  const clipRate = creditHistory?.credits_per_clip ?? BASE_CREDITS_PER_CLIP;
  const polishRate = creditHistory?.edit_polish_credits ?? POLISH_CREDITS_PER_CLIP;
  useEffect(() => {
    onPricing?.({rate:clipRate, polish:polishRate, balance:balanceView.offline ? null : balanceView.balance});
  }, [onPricing,clipRate,polishRate,balanceView.balance,balanceView.offline]);
  const remakeRate = creditHistory?.remake_fee ?? 400;

  useEffect(() => {
    if (!notificationsOpen) return;
    const dismissOutside = (event: PointerEvent) => {
      const target = event.target;
      if (target instanceof Node && !panelRef.current?.contains(target) && !bellRef.current?.contains(target)) {
        setNotificationsOpen(false);
      }
    };
    const dismissOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setNotificationsOpen(false);
        bellRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", dismissOutside);
    document.addEventListener("keydown", dismissOnEscape);
    return () => {
      document.removeEventListener("pointerdown", dismissOutside);
      document.removeEventListener("keydown", dismissOnEscape);
    };
  }, [notificationsOpen]);

  useEffect(() => {
    if (!creditsOpen) return;
    const dismissOutside = (event: PointerEvent) => {
      const target = event.target;
      if (
        target instanceof Node &&
        !creditsPanelRef.current?.contains(target) &&
        !creditsButtonRef.current?.contains(target)
      ) {
        setCreditsOpen(false);
      }
    };
    const dismissOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setCreditsOpen(false);
        creditsButtonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", dismissOutside);
    document.addEventListener("keydown", dismissOnEscape);
    return () => {
      document.removeEventListener("pointerdown", dismissOutside);
      document.removeEventListener("keydown", dismissOnEscape);
    };
  }, [creditsOpen]);

  return (
    <header className="sticky top-0 z-20 border-b border-[#141519]/[0.08] bg-[#F6F3EC]/85 backdrop-blur-xl">
      <div className="flex min-h-14 items-center gap-3 px-4 py-2 lg:px-7">
        <div className="flex items-center gap-3 lg:hidden"><BrandLogo onDark={dark} iconWidth={28} wordmarkClassName="font-display text-sm font-bold tracking-tight text-[#141519]" /></div>
        {isFree && <div className="hidden min-w-0 flex-1 items-center justify-center gap-3 px-2 text-center sm:flex lg:gap-5">
          <span className="min-w-0 text-sm font-medium leading-snug text-[#323741] lg:text-base">Export without watermarks and keep every clip on-brand.</span>
          <button
            type="button"
            onClick={onOpenUpgrade}
            className="shrink-0 cursor-pointer rounded-full bg-[#141519] px-4 py-1.5 text-xs font-semibold text-[#FAF8F3] transition hover:bg-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] sm:text-sm"
          >
            View plans
          </button>
        </div>}
        <div className="relative ml-auto flex shrink-0 items-center gap-2 sm:pl-4">
          <button
            ref={bellRef}
            type="button"
            aria-label="Notifications"
            aria-expanded={notificationsOpen}
            aria-controls={panelId}
            onClick={() => setNotificationsOpen((open) => !open)}
            className="grid size-9 cursor-pointer place-items-center rounded-lg text-[#4B5260] transition hover:bg-[#141519]/[0.06] hover:text-[#141519] focus-visible:outline-2 focus-visible:outline-[#2546D8] aria-expanded:bg-[#141519]/[0.08] aria-expanded:text-[#141519]"
          >
            <Bell size={17} aria-hidden="true" />
          </button>
          <section
            ref={panelRef}
            id={panelId}
            aria-label="What's new"
            hidden={!notificationsOpen}
            className="absolute right-0 top-full z-30 mt-2 max-h-[min(50dvh,22rem)] w-[min(22rem,calc(100vw-1.5rem))] overflow-y-auto overscroll-contain rounded-xl border border-[#141519]/12 bg-white p-3.5 text-left shadow-[0_16px_40px_rgba(20,21,25,0.12)]"
          >
            <div className="divide-y divide-[#141519]/[0.08]">
              {updates.map((update) => (
                <Link
                  key={update.title}
                  href={update.href}
                  onClick={() => setNotificationsOpen(false)}
                  className="-mx-2 grid grid-cols-[minmax(0,1fr)_auto] items-start gap-2 rounded-lg px-2 py-2.5 transition-colors first:pt-2 last:pb-2 hover:bg-[#F6F3EC]/80"
                >
                  <div>
                    <h2 className="text-sm font-semibold leading-snug text-[#141519]">{update.title}</h2>
                    <p className="mt-1 text-xs leading-relaxed text-[#4B5260]">{update.description}</p>
                  </div>
                  <ExternalLink size={14} aria-hidden="true" className="mt-1 text-[#666E7D]" />
                </Link>
              ))}
            </div>
          </section>
          <div>
            <button
              ref={creditsButtonRef}
              type="button"
              aria-expanded={creditsOpen}
              aria-controls={creditsPanelId}
              aria-label={
                balanceView.pending
                  ? "Credits, loading"
                  : balanceView.balance !== null
                  ? `Credits: ${displayedBalance} available${usedCredits ? `, ${usedCredits.toLocaleString()} used` : ""}${isOffline ? ", offline" : ""}`
                  : "Credits"
              }
              onClick={() => {
                const next = !creditsOpen;
                setCreditsOpen(next);
                if (next) void loadCreditSummary();
              }}
              className="flex h-8 cursor-pointer items-center gap-1.5 rounded-full border border-white/15 bg-neutral-900 px-3 text-xs font-semibold text-white transition hover:bg-neutral-800 aria-expanded:border-white/40 focus-visible:outline-2"
              title={
                isOffline
                  ? hasVerifiedBalance
                    ? "Backend temporarily unreachable — showing last verified balance"
                    : "Backend temporarily unreachable — credit balance unavailable"
                  : undefined
              }
            >
              <Zap size={13} className="fill-[#F59E0B] text-[#D97706]" aria-hidden="true" />
              <span className="tabular-nums">
                {displayedBalance}
              </span>
              {usedCredits !== null && usedCredits > 0 && (
                <span className="hidden items-center gap-1 md:inline-flex">
                  <span aria-hidden="true" className="text-[#C9C2B4]">·</span>
                  <span className="font-medium tabular-nums text-neutral-400">
                    {usedCredits.toLocaleString()} used
                  </span>
                </span>
              )}
              {isOffline && (
                <span
                  aria-hidden="true"
                  title="Backend unreachable — showing last verified balance"
                  className="h-1.5 w-1.5 rounded-full bg-amber-500"
                />
              )}
              <ChevronDown
                size={12}
                aria-hidden="true"
                className={`text-[#8A919E] transition-transform ${creditsOpen ? "rotate-180" : ""}`}
              />
            </button>

            <section
              ref={creditsPanelRef}
              id={creditsPanelId}
              aria-label="Credit history"
              hidden={!creditsOpen}
              className="absolute right-0 top-full z-30 mt-2 w-[min(23rem,calc(100vw-2.5rem))] max-h-[calc(100dvh-5rem)] overflow-y-auto overscroll-contain rounded-[20px] border border-white/15 bg-linear-to-b from-[#1c1c1c] to-[#0d0d0d] to-56 text-left text-white shadow-[0_20px_64px_#000a,inset_0_1px_#ffffff0d]"
            >
              <div className="border-b border-white/10 p-5">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-neutral-100"><Zap size={17} aria-hidden="true" className="fill-amber-300 text-amber-300" /> Credits</h2>
                  <button
                    type="button"
                    onClick={() => {
                      setCreditsOpen(false);
                      onOpenUpgrade();
                    }}
                    className="cursor-pointer rounded-full bg-white px-3 py-1.5 text-xs font-semibold text-black hover:bg-neutral-200"
                  >
                    Get more credits
                  </button>
                </div>
                <div className="my-5 grid grid-cols-2 divide-x divide-white/10">
                  <div className="even:pl-5">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-neutral-400">Available</p>
                    <p className="mt-1 text-3xl tracking-tight font-semibold tabular-nums text-neutral-100">
                      {displayedBalance}
                    </p>
                  </div>
                  <div className="even:pl-5">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-neutral-400">Used</p>
                    <p className="mt-1 text-3xl tracking-tight font-semibold tabular-nums text-neutral-100">
                      {usedCredits !== null ? usedCredits.toLocaleString() : "—"}
                    </p>
                  </div>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/[0.035] p-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-neutral-400">Usage rates</p>
                  <dl className="mt-2 space-y-1.5 text-xs leading-snug">
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-neutral-300">Clip generation</dt>
                      <dd className="font-semibold tabular-nums text-neutral-100">
                        {clipRate.toLocaleString()} / clip
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-neutral-300">AI polish</dt>
                      <dd className="font-semibold tabular-nums text-neutral-100">
                        +{polishRate.toLocaleString()} / clip
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-neutral-300">Remake</dt>
                      <dd className="font-semibold tabular-nums text-neutral-100">
                        {remakeRate.toLocaleString()} + clip cost
                      </dd>
                    </div>
                  </dl>
                </div>
                {isOffline && (
                  <p role="status" className="mt-2 text-[11px] font-medium text-amber-300">
                    Backend unreachable — showing the last verified balance.
                  </p>
                )}
              </div>
              <div className="max-h-[min(52dvh,22rem)] overflow-y-auto overscroll-contain px-5 py-4">
                <div className="flex items-center gap-1.5">
                  <History size={12} className="text-neutral-400" aria-hidden="true" />
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-neutral-400">Credit history</h3>
                </div>
                {historyError && (
                  <div role="alert" className="mt-2 flex items-start justify-between gap-2 rounded-md border border-rose-600/25 bg-rose-950 px-2.5 py-2 text-[11px] font-medium text-rose-200">
                    <span>{historyError}</span>
                    <button
                      type="button"
                      onClick={() => void loadCreditSummary()}
                      className="shrink-0 cursor-pointer font-semibold underline underline-offset-2 hover:text-white"
                    >
                      Retry
                    </button>
                  </div>
                )}
                {!creditHistory && !historyError ? (
                  <p className="mt-2 flex items-center gap-2 text-xs text-neutral-400">
                    <Loader2 size={12} className="animate-spin" aria-hidden="true" /> Loading history…
                  </p>
                ) : creditHistory && creditHistory.transactions.length === 0 ? (
                  <p className="mt-2 text-xs text-neutral-400">No credit activity yet.</p>
                ) : creditHistory ? (
                  <ul className="mt-1 divide-y divide-white/10">
                    {creditHistory.transactions.map((entry) => {
                      const detail = creditKindDetail(entry.kind, entry.details);
                      const date = formatCreditDate(entry.created_at);
                      return (
                        <li key={entry.id} className="flex items-start justify-between gap-3 py-3">
                          <div className="min-w-0">
                            <p className="truncate text-xs font-medium leading-snug text-neutral-100">
                              {creditKindLabel(entry.kind, entry.amount)}
                            </p>
                            <p className="mt-0.5 text-[11px] leading-snug text-neutral-400">
                              {[date, detail, `Balance ${entry.balance_after.toLocaleString()}`]
                                .filter(Boolean)
                                .join(" · ")}
                            </p>
                          </div>
                          <span
                            className={`shrink-0 text-xs font-semibold tabular-nums ${
                              entry.amount < 0 ? "text-neutral-100" : "text-emerald-300"
                            }`}
                          >
                            {entry.amount > 0 ? "+" : ""}
                            {entry.amount.toLocaleString()}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </div>
            </section>
          </div>
        </div>
      </div>
    </header>
  );
}
