"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Bell, ExternalLink, Zap } from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import { getAccountPlan } from "@/lib/account-plan";
import { useAuth } from "@/lib/AuthContext";


interface StudioHeaderProps { onOpenUpgrade: () => void }

const updates = [
  {
    title: "Auto Headlines just got a glow up with new styles",
    description: "Turn on Auto Headline and every clip opens with a stronger line, in whatever style you pick.",
  },
  {
    title: "Bring in your audio from a file or a link",
    description: "Open Audio and click Upload to bring in a track, however you have it.",
  },
  {
    title: "Now publish to Pinterest, Threads, and Bluesky",
    description: "Connect your Pinterest, Threads, or Bluesky account and publish directly from RelatiV.",
  },
  {
    title: "Generate animated video assets in one prompt",
    description: "Create B-Rolls, intro/outros, or any motion assets you want in Motion Studio.",
  },
];

export default function StudioHeader({ onOpenUpgrade }: StudioHeaderProps) {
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

  useEffect(() => {
    const onCreditsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ balance?: unknown }>).detail;
      if (typeof detail?.balance === "number" && Number.isFinite(detail.balance)) {
        setCreditOverride({ key: userStateKey, balance: detail.balance });
      }
    };
    window.addEventListener("relativ:credits-updated", onCreditsUpdated);
    return () => window.removeEventListener("relativ:credits-updated", onCreditsUpdated);
  }, [userStateKey]);

  const activeOverride = creditOverride && creditOverride.key === userStateKey ? creditOverride.balance : null;
  const hasVerifiedBalance = Boolean(user && (!user.profile_pending || activeOverride !== null));
  const displayedBalance = activeOverride !== null ? activeOverride : user?.credit_balance;
  const isOffline = Boolean(user?.balance_offline && activeOverride === null);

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

  return (
    <header className="sticky top-0 z-20 border-b border-[#141519]/[0.08] bg-[#F6F3EC]/85 backdrop-blur-xl">
      <div className="flex min-h-14 items-center gap-3 px-4 py-2 lg:px-7">
        <div className="flex items-center gap-3 lg:hidden"><BrandLogo iconWidth={28} wordmarkClassName="font-display text-sm font-bold tracking-tight text-[#141519]" /></div>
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
                <article key={update.title} className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-2 py-2.5 first:pt-0 last:pb-0">
                  <div>
                    <h2 className="text-sm font-semibold leading-snug text-[#141519]">{update.title}</h2>
                    <p className="mt-1 text-xs leading-relaxed text-[#4B5260]">{update.description}</p>
                  </div>
                  <ExternalLink size={14} aria-hidden="true" className="mt-1 text-[#666E7D]" />
                </article>
              ))}
            </div>
          </section>
          <span
            className="flex h-8 items-center gap-1.5 rounded-full border border-[#141519]/10 bg-white px-3 text-xs font-semibold text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)]"
            title={
              isOffline
                ? hasVerifiedBalance
                  ? "Backend temporarily unreachable — showing last verified balance"
                  : "Backend temporarily unreachable — credit balance unavailable"
                : undefined
            }
          >
            <Zap size={13} className="fill-[#F59E0B] text-[#D97706]" />
            <span className="tabular-nums">
              {isAdmin ? "∞ Unlimited" : hasVerifiedBalance && typeof displayedBalance === "number"
                ? displayedBalance.toLocaleString()
                : "—"}
            </span>
            {isOffline && (
              <span
                role="status"
                className="rounded-full border border-amber-600/30 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800"
              >
                Offline
              </span>
            )}
          </span>
          {isFree && <button onClick={onOpenUpgrade} className="h-8 cursor-pointer rounded-full border border-[#141519]/12 bg-white px-3 text-xs font-semibold text-[#141519] transition hover:border-[#2546D8]/40 hover:bg-[#F5F7FF]">Add credits</button>}
        </div>
      </div>
    </header>
  );
}
