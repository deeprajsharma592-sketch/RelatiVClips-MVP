"use client";

import Link from "next/link";
import styles from "./Christmas.module.css";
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

export function ChristmasReward() {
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
      className="relative mx-auto mb-4 sm:mb-6 flex max-w-6xl flex-col overflow-hidden rounded-2xl bg-[#103F35] text-[#FFF8E9] md:flex-row"
    >
      <div className="relative flex flex-1 items-center gap-5 px-4 py-4 sm:px-6 sm:py-5">
        <div
          aria-hidden
          className="absolute inset-y-0 left-7 w-12 border-x-4 border-double border-[#FFCC98] bg-[#B92839] max-sm:left-3 max-sm:w-6 max-sm:border-x-2"
        />
        <Gift
          aria-hidden
          className="absolute left-[15px] size-[18px] sm:relative sm:left-auto sm:ml-2 sm:size-8 shrink-0"
        />
        <div className="relative pl-8 sm:pl-2">
          <p className="hidden sm:flex items-center gap-2 text-sm font-medium text-[#FFDBA0]">
            <Snowflake size={16} aria-hidden /> A Christmas gift for your next
            cut
          </p>
          <h2 className="sm:mt-1 font-display text-xl text-balance font-semibold leading-tight tracking-tight sm:text-3xl">
            {christmas.percent}% off your {period}
          </h2>
          <p className="mt-1 text-[13px] sm:text-sm">
            {creatorPlans.creator_pro.monthly
              ? "On all monthly plans."
              : `Go and Max renew monthly. Pro Studio gets ${christmas.percent}% off once.`}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 sm:flex-col border-t-2 border-dashed border-[#103F35]/40 bg-[#FFF3DB] px-3 py-2.5 sm:px-6 sm:py-4 text-[#103F35] md:border-t-0 md:border-l-2">
        <button
          type="button"
          onClick={copy}
          aria-label={`Copy discount code ${christmas.code}`}
          className="flex min-h-11 items-center gap-2 rounded-lg border border-[#B92839]/40 bg-white px-3 font-mono text-base sm:text-lg font-bold text-[#A21C30] hover:bg-red-50 focus-visible:outline-2 focus-visible:outline-offset-4"
        >
          <span className="select-all">{christmas.code}</span>
          {status === "Copied" ? <Check size={18} /> : <Copy size={18} />}
        </button>
        <p role="status" className="text-xs font-medium min-[360px]:max-w-28 sm:mt-1 sm:max-w-none">
          {status || "Code prefilled at checkout"}
        </p>
      </div>
    </aside>
  );
}

function Holly() {
  return (
    <svg aria-hidden="true" viewBox="0 0 44 32" className="h-7 w-9 shrink-0">
      <path
        fill="#185344"
        d="M24 22Q18 16 20 8Q12 11 4 3Q7 11 1 16Q10 15 13 23Q18 20 24 22Z"
      />
      <path
        fill="#307453"
        d="M23 23Q24 17 20 13Q29 11 30 3Q34 9 43 6Q37 13 41 18Q31 17 29 25Z"
      />
      <path
        d="M9 10L23 22L36 11"
        fill="none"
        stroke="#a8c388"
        strokeWidth="1.3"
      />
      <g fill="#c12435">
        <circle cx="18" cy="21" r="5" />
        <circle cx="28" cy="20" r="5" />
      </g>
      <circle cx="24" cy="26" r="5" fill="#ee493b" />
      <path
        d="M16 19h1m9 -1h1m-5 6h1"
        stroke="#fff9da"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ChristmasSaleLink() {
  if (!useChristmasSale()) return null;
  return (
    <Link
      href="/plans#creator-plans"
      className="group mb-5 inline-flex min-h-11 items-center gap-1.5 whitespace-nowrap sm:gap-2 rounded-full border border-[#185344]/20 bg-[#fffcf4] px-3 text-xs font-semibold text-[#103F35] shadow-sm hover:border-[#185344]/60 focus-visible:outline-2 focus-visible:outline-offset-4 sm:mb-7 sm:px-4 sm:text-sm"
    >
      <Holly />
      Christmas sale is live
      <span className="border-l border-[#185344]/20 pl-2 text-[#ad2031]">
        {christmas.percent}% off
      </span>
      <ArrowRight
        size={15}
        aria-hidden
        className="max-[360px]:hidden motion-safe:transition-transform group-hover:translate-x-0.5"
      />
    </Link>
  );
}

export function PricingHeading() {
  const sale = useChristmasSale();
  return (
    <div className={sale ? styles.heading : undefined}>
      {sale && (
        <p className="mb-4 flex items-center justify-center gap-1.5 text-sm sm:text-base font-semibold text-[#a21c30]">
          <Holly /> Christmas sale
        </p>
      )}
      <h1 className="font-display text-4xl font-bold leading-[1.08] tracking-tight sm:text-6xl lg:text-[64px]">
        {sale ? (
          <>
            Save {christmas.percent}% on
            <br />
            <span className="text-[#103F35]">your next clips.</span>
          </>
        ) : (
          <>
            Choose your clips.
            <br />
            100, 300 or 1,000.
          </>
        )}
      </h1>
    </div>
  );
}
