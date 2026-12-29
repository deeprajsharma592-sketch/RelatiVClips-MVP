"use client";

/**
 * DashboardShell — wraps a sidebar + main content area.
 * Used by /clippers/dashboard and /brands/dashboard.
 *
 * Dark Creative Studio palette (#0E0F12 canvas, #111318 rail, #15171C deck,
 * #F2EFE9 bone-white ink, #4D74FF electric studio cobalt).
 *
 * Props:
 *  - role: "clipper" | "brand"   → swaps sidebar items + workspace label
 *  - user: { name, handle, initials? }
 *  - active: string             → the active sidebar item key
 *  - onSelect: (key) => void    → nav handler (mocked, doesn't change route)
 *  - children: main content
 */

import { motion, useReducedMotion } from "framer-motion";
import Link from "next/link";
import type { ReactNode } from "react";
import BrandLogo from "@/components/BrandLogo";

export type SidebarKey =
  | "overview"
  | "clips"
  | "earnings"
  | "campaigns"
  | "queue"
  | "billing"
  | "analytics"
  | "payouts"
  | "resources"
  | "settings";

export type SidebarItem = {
  key: SidebarKey;
  label: string;
  icon: string; // emoji or short symbol
  badge?: string | number; // e.g. "3" pending
};

const CLIPPER_NAV: SidebarItem[] = [
  { key: "overview", label: "Overview", icon: "◉" },
  { key: "clips", label: "My Clips", icon: "▶" },
  { key: "earnings", label: "Earnings", icon: "$" },
  { key: "campaigns", label: "Open Campaigns", icon: "◇", badge: 3 },
  { key: "payouts", label: "Payouts", icon: "↑" },
  { key: "resources", label: "Resources", icon: "?" },
  { key: "settings", label: "Settings", icon: "⚙" },
];

const BRAND_NAV: SidebarItem[] = [
  { key: "overview", label: "Overview", icon: "◉" },
  { key: "campaigns", label: "Campaigns", icon: "▤", badge: 3 },
  { key: "queue", label: "Clips Queue", icon: "▶", badge: 12 },
  { key: "analytics", label: "Analytics", icon: "↗" },
  { key: "billing", label: "Billing", icon: "$" },
  { key: "settings", label: "Settings", icon: "⚙" },
];

export interface DashboardShellProps {
  role: "clipper" | "brand";
  user: { name: string; handle: string; initials?: string };
  active: SidebarKey;
  onSelect: (k: SidebarKey) => void;
  pageTitle: string;
  pageSubtitle?: string;
  children: ReactNode;
}

export default function DashboardShell({
  role,
  user,
  active,
  onSelect,
  pageTitle,
  pageSubtitle,
  children,
}: DashboardShellProps) {
  const prefersReducedMotion = useReducedMotion();
  const nav = role === "clipper" ? CLIPPER_NAV : BRAND_NAV;
  const isClipper = role === "clipper";
  const workspaceLabel = isClipper ? "Clipper network" : "Brand workspace";

  return (
    <div className="relative min-h-screen bg-[#0E0F12] px-4 pt-24 pb-16 text-[#F2EFE9] md:px-6">
      {/* Restrained studio key-light */}
      <div className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
        <div
          className="absolute -top-44 right-[-6rem] h-[520px] w-[520px] rounded-full blur-3xl"
          style={{ background: "radial-gradient(circle, rgba(77, 116, 255, 0.08) 0%, transparent 70%)" }}
        />
        <div
          className="absolute top-1/3 -left-24 h-[380px] w-[380px] rounded-full blur-3xl"
          style={{ background: "radial-gradient(circle, rgba(232, 168, 73, 0.03) 0%, transparent 70%)" }}
        />
      </div>

      <div className="relative mx-auto grid max-w-7xl grid-cols-1 gap-5 lg:grid-cols-[244px_1fr]">
        {/* Sidebar */}
        <aside className="self-start rounded-2xl border border-[#F2EFE9]/[0.08] bg-[#111318]/95 p-4 shadow-[0_18px_48px_rgba(0,0,0,0.45)] backdrop-blur-xl lg:sticky lg:top-24">
          {/* Studio mark */}
          <div className="mb-4 flex items-center justify-between border-b border-[#F2EFE9]/[0.08] pb-3.5">
            <Link
              href="/dashboard"
              className="rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            >
              <BrandLogo onDark iconWidth={24} />
            </Link>
          </div>

          {/* User block */}
          <div className="mb-4 flex items-center gap-3 border-b border-[#F2EFE9]/[0.08] pb-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-[#4D74FF]/40 bg-[#1D2028] font-display text-sm font-bold text-[#F2EFE9]">
              {user.initials || user.name.slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-[#F2EFE9]">
                {user.name}
              </div>
              <div className="truncate font-mono text-[11px] text-[#F2EFE9]/52">
                {user.handle}
              </div>
            </div>
          </div>

          {/* Role label */}
          <div className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F2EFE9]/42">
            {workspaceLabel}
          </div>

          {/* Nav items */}
          <nav aria-label="Workspace navigation" className="space-y-0.5">
            {nav.map((item) => {
              const isActive = active === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => onSelect(item.key)}
                  className={`relative flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                    isActive
                      ? "bg-[#1D2028] text-[#F2EFE9] shadow-[0_1px_0_rgba(242,239,233,0.06)_inset]"
                      : "text-[#F2EFE9]/68 hover:bg-[#F2EFE9]/[0.05] hover:text-[#F2EFE9]"
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-3">
                    <span
                      aria-hidden="true"
                      className={`w-5 shrink-0 text-center text-sm ${
                        isActive ? "text-[#4D74FF]" : "text-[#F2EFE9]/48"
                      }`}
                    >
                      {item.icon}
                    </span>
                    <span className="truncate">{item.label}</span>
                  </span>
                  {item.badge != null && (
                    <span className="shrink-0 rounded-full border border-[#4D74FF]/25 bg-[#4D74FF]/[0.14] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[#9DB6FF]">
                      {item.badge}
                    </span>
                  )}
                  {isActive && (
                    prefersReducedMotion ? (
                      <span
                        aria-hidden="true"
                        className="absolute top-1/2 left-0 h-5 w-0.5 -translate-y-1/2 rounded-r bg-[#4D74FF]"
                      />
                    ) : (
                      <motion.span
                        layoutId="sidebar-active"
                        aria-hidden="true"
                        className="absolute top-1/2 left-0 h-5 w-0.5 -translate-y-1/2 rounded-r bg-[#4D74FF] shadow-[0_0_10px_rgba(77,116,255,0.6)]"
                      />
                    )
                  )}
                </button>
              );
            })}
          </nav>

          {/* Back to public site */}
          <div className="mt-4 space-y-2 border-t border-[#F2EFE9]/[0.08] pt-4">
            <Link
              href={isClipper ? "/clippers/apply" : "/brands"}
              className="block w-full rounded-lg py-1.5 text-center font-mono text-[11px] text-[#F2EFE9]/55 transition-colors hover:bg-[#F2EFE9]/[0.05] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            >
              ← Back to public site
            </Link>
            <div className="pt-1 text-center font-mono text-[9.5px] tabular-nums text-[#F2EFE9]/36">
              <span>v2.0.0</span>
            </div>
          </div>
        </aside>

        {/* Main content */}
        <main className="min-w-0">
          <div className="mb-7">
            <p className="mb-1.5 text-xs font-medium text-[#F2EFE9]/55">
              {workspaceLabel}
            </p>
            <h1 className="font-display text-3xl font-semibold tracking-tight text-[#F2EFE9] md:text-4xl">
              {pageTitle}
            </h1>
            {pageSubtitle && (
              <p className="mt-2 text-[15px] leading-relaxed text-[#F2EFE9]/62">
                {pageSubtitle}
              </p>
            )}
          </div>
          {children}
        </main>
      </div>
    </div>
  );
}
