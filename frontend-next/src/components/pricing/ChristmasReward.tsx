"use client";

import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { ArrowRight, Check, Copy, Gift, Snowflake } from "lucide-react";
import {
  christmas,
  christmasActive,
  creatorPlans,
} from "@/lib/creator-pricing";

function subscribe(update: () => void) {
  const timer = window.setInterval(update, 60_000);
  window.addEventListener("focus", update);
  return () => {
    window.clearInterval(timer);
    window.removeEventListener("focus", update);
  };
}

export function useChristmasSale() {
  return useSyncExternalStore(subscribe, christmasActive, () => false);
}

export function ChristmasReward({ home = false }: { home?: boolean }) {
  const [status, setStatus] = useState("");
  const period =
    christmas.months === 1 ? "first month" : `first ${christmas.months} months`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(christmas.code);
      setStatus("Copied");
    } catch {
      setStatus("Select the code to copy it");
    }
  }

  return (
    <aside
      aria-label="Christmas sale"
      className="relative mx-auto mb-6 flex max-w-6xl flex-col overflow-hidden rounded-2xl bg-[#103F35] text-[#FFF8E9] md:flex-row"
    >
      <div className="relative flex flex-1 items-center gap-5 px-6 py-5">
        <div
          aria-hidden
          className="absolute inset-y-0 left-7 hidden w-12 border-x-4 border-double border-[#FFCC98] bg-[#B92839] sm:block"
        />
        <Gift
          aria-hidden
          className="relative ml-2 hidden size-8 shrink-0 sm:block"
        />
        <div className="relative sm:pl-2">
          <p className="flex items-center gap-2 text-sm font-medium text-[#FFDBA0]">
            <Snowflake size={16} aria-hidden /> A Christmas gift for your next
            cut
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold leading-tight tracking-tight sm:text-3xl">
            {christmas.percent}% off your {period}
          </h2>
          <p className="mt-1 text-sm">
            {creatorPlans.creator_pro.monthly
              ? "On all monthly plans."
              : `On Go and Max. Save ${christmas.percent}% on a one-time Pro Studio purchase too.`}
          </p>
          {home && (
            <Link
              href="/plans#creator-plans"
              className="mt-3 inline-flex items-center gap-2 text-sm font-semibold underline underline-offset-4"
            >
              See Christmas prices <ArrowRight size={15} />
            </Link>
          )}
        </div>
      </div>
      <div className="flex flex-col items-center justify-center border-t-2 border-dashed border-[#103F35]/40 bg-[#FFF3DB] px-6 py-4 text-[#103F35] md:border-t-0 md:border-l-2">
        <button
          type="button"
          onClick={copy}
          aria-label={`Copy discount code ${christmas.code}`}
          className="flex min-h-11 items-center gap-3 rounded-lg border border-[#B92839]/40 bg-white px-4 font-mono text-lg font-bold text-[#A21C30] hover:bg-red-50 focus-visible:outline-2 focus-visible:outline-offset-4"
        >
          <span className="select-all">{christmas.code}</span>
          {status === "Copied" ? <Check size={18} /> : <Copy size={18} />}
        </button>
        <p role="status" className="mt-2 text-xs font-medium">
          {status || "Copy code · Prefilled at checkout"}
        </p>
      </div>
    </aside>
  );
}

export default function HomeChristmasReward() {
  return useChristmasSale() ? (
    <div className="mx-auto max-w-6xl px-5 py-8">
      <ChristmasReward home />
    </div>
  ) : null;
}
