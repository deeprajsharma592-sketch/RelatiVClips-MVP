"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Zap, HelpCircle, Key, ChevronDown, ChevronsLeft, ChevronsRight, BookOpen, LogOut, UserRound, Wand2,
} from "lucide-react";
import ReferralDialog from "./ReferralDialog";
import { getAccountPlan } from "@/lib/account-plan";
import { useAuth } from "@/lib/AuthContext";
import BrandLogo from "@/components/BrandLogo";

import { CREATE, PUBLISH, type NavItem, type StudioTab } from "./studioNavigation";

export type { StudioTab } from "./studioNavigation";

interface StudioSidebarProps {
  activeTab: StudioTab;
  onSelectTab: (tab: StudioTab) => void;
}

export default function StudioSidebar({ activeTab, onSelectTab }: StudioSidebarProps) {
  const { user, loading, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const ToggleIcon = collapsed ? ChevronsRight : ChevronsLeft;
  const name = user?.name || "Creator";
  const plan = user?.profile_pending ? null : getAccountPlan(user?.plan_tier);
  const [inviting, setInviting] = useState(false);
  const initial = name.charAt(0).toUpperCase();

  const group = (label: string, items: NavItem[]) => (
    <section className="space-y-1">
      <p className={collapsed ? "sr-only" : "px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted"}>{label}</p>
      {items.map(({ id, label: itemLabel, icon: Icon, comingSoon }) => {
        const selected = !comingSoon && activeTab === id;
        return (
          <button
            key={id}
            type="button"
            disabled={comingSoon}
            aria-disabled={comingSoon ? "true" : undefined}
            onClick={() => {
              if (!comingSoon) onSelectTab(id);
            }}
            title={comingSoon ? `${itemLabel} is coming soon` : collapsed ? itemLabel : undefined}
            aria-current={selected ? "page" : undefined}
            className={`group flex h-9 w-full items-center rounded-lg font-semibold ${collapsed ? "justify-center text-[14px]" : "justify-between gap-1.5 px-2.5"} ${comingSoon ? "cursor-not-allowed text-[#525A69] opacity-60 text-[13px]" : "cursor-pointer text-[14px]"} transition-colors ${selected ? "bg-(image:--dashboard-primary) text-white shadow-[0_6px_16px_rgba(37,70,216,0.22)]" : comingSoon ? "" : "text-[#323741] hover:bg-[#141519]/[0.05] hover:text-[#141519]"}`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Icon size={15} className={`shrink-0 ${selected ? "text-white" : comingSoon ? "text-[#666E7D]" : "text-[#666E7D] group-hover:text-[#141519]"}`} />
              <span className={collapsed ? "sr-only" : "truncate"}>{itemLabel}</span>
            </span>
            {comingSoon && !collapsed && (
              <span className="shrink-0 whitespace-nowrap rounded-full bg-[#EDE8DD] px-1.5 py-0.5 text-[9.5px] font-bold text-[#666E7D]">
                Coming soon
              </span>
            )}
          </button>
        );
      })}
    </section>
  );

  return (
    <>
    <aside className={`sticky top-0 z-30 hidden h-screen shrink-0 select-none flex-col border-r border-[#141519]/[0.09] bg-[#FAF8F3]/95 backdrop-blur-xl lg:flex ${collapsed ? "w-16" : "w-[244px]"}`}>
      <div className={`flex h-16 shrink-0 items-center px-4 ${collapsed ? "justify-center" : "justify-between"}`}>
        {!collapsed && (
          <button
            type="button"
            onClick={() => onSelectTab("home")}
            aria-label="RelatiV Studio home"
            className="cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] rounded-md"
          >
            <BrandLogo iconWidth={30} wordmarkClassName="font-display text-base font-bold tracking-tight text-[#141519]" />
          </button>
        )}
        <button
          type="button"
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          aria-expanded={!collapsed}
          aria-controls="studio-desktop-navigation"
          onClick={() => setCollapsed(value => !value)}
          className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg border border-[#141519]/10 bg-white text-[#4B5260] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-[#141519]/20 hover:text-[#141519] focus-visible:outline-2 focus-visible:outline-[#2546D8]"
        >
          <ToggleIcon size={15} aria-hidden="true" />
        </button>
      </div>

      <nav id="studio-desktop-navigation" aria-label="Studio navigation" className="flex-1 space-y-6 overflow-y-auto px-3 py-2">
        {group("Create", CREATE)}
        <section className="space-y-1">
          <p className={collapsed ? "sr-only" : "px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted"}>Edit</p>
          <Link
            href="/edit"
            title={collapsed ? "Edit Studio" : "Drop a clip and say how you want it cut"}
            className={`group flex h-9 w-full items-center rounded-lg font-semibold text-[14px] text-[#323741] transition-colors hover:bg-[#141519]/[0.05] hover:text-[#141519] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] ${collapsed ? "justify-center" : "justify-between gap-1.5 px-2.5"}`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Wand2 size={15} className="shrink-0 text-[#666E7D] group-hover:text-[#2546D8]" aria-hidden="true" />
              <span className={collapsed ? "sr-only" : "truncate"}>Edit Studio</span>
            </span>
            {!collapsed && (
              <span className="shrink-0 rounded-full bg-[#EDE8DD] px-1.5 py-0.5 text-[9.5px] font-bold text-[#666E7D]">
                Beta
              </span>
            )}
          </Link>
        </section>
        {group("Publish", PUBLISH)}
      </nav>

      <div className="shrink-0 border-t border-[#141519]/[0.08] p-3">
        {!loading && user && (
          <button
            type="button"
            aria-haspopup="dialog"
            onClick={() => setInviting(true)}
            title={collapsed ? "Get Free Credits" : undefined}
            className={`mb-2 flex h-9 w-full cursor-pointer items-center gap-2 rounded-lg text-xs font-medium text-text-secondary transition-colors hover:bg-accent-soft hover:text-accent ${collapsed ? "justify-center" : "px-3"}`}
          >
            <Zap size={14} aria-hidden="true" />
            <span className={collapsed ? "sr-only" : undefined}>Get Free Credits</span>
          </button>
        )}
        <details className="group/profile relative">
          <summary aria-label={collapsed ? `${name} profile menu` : undefined} className={`flex cursor-pointer list-none items-center gap-2.5 rounded-xl border border-[#141519]/10 bg-white px-2.5 py-2 text-left shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-[#141519]/20 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] [&::-webkit-details-marker]:hidden ${collapsed ? "justify-center !px-0" : ""}`}>
            <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-full bg-[#141519] text-sm font-bold text-[#FAF8F3]">{initial}</span>
            <span className={collapsed ? "sr-only" : "min-w-0 flex-1"}>
              <span className="block truncate text-sm font-semibold text-[#141519]">{name}</span>
              {plan && !plan.isFree && <span className="block truncate text-xs text-[#666E7D]">{plan.name}</span>}
            </span>
            {!collapsed && <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-[#666E7D] rotate-180 transition-transform group-open/profile:rotate-0" />}
          </summary>
          <div className={`absolute z-10 space-y-0.5 rounded-xl border border-[#141519]/12 bg-white p-1.5 shadow-[0_14px_38px_rgba(20,21,25,0.14)] ${collapsed ? "bottom-0 left-full ml-3 w-52" : "inset-x-0 bottom-full mb-2"}`}>
            {[
              { Icon: UserRound, label: "Profile", href: "/account" },
              { Icon: Key, label: "API access", href: "/api-access" },
              { Icon: BookOpen, label: "Learning center", href: "/learning-center" },
              { Icon: HelpCircle, label: "Help center", href: "/help-center" },
            ].map(({ Icon, label, href }) => (
              <Link
                key={label}
                href={href}
                className="flex h-8 w-full items-center gap-2.5 rounded-lg px-3 text-sm font-medium text-[#4B5260] hover:bg-[#F6F3EC] hover:text-[#141519] transition-colors"
              >
                <Icon size={14} className="text-[#666E7D]" /><span className="text-[#141519]">{label}</span>
              </Link>
            ))}
            <button
              type="button"
              onClick={() => void logout()}
              className="flex h-8 w-full cursor-pointer items-center gap-2.5 rounded-lg px-3 text-left text-sm font-medium text-rose-700 transition-colors hover:bg-rose-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-600"
            >
              <LogOut size={14} aria-hidden="true" />
              <span>Log out</span>
            </button>
          </div>
        </details>
      </div>
    </aside>
    <nav className="fixed inset-x-3 bottom-3 z-40 flex h-14 items-center justify-around rounded-xl border border-[#141519]/12 bg-white/95 px-2 shadow-[0_12px_32px_rgba(20,21,25,0.12)] backdrop-blur-xl lg:hidden">
      {[...CREATE.slice(0, 2), ...PUBLISH.slice(0, 2)].map(({ id, label, icon: Icon, comingSoon }) => (
        <button
          key={id}
          type="button"
          disabled={comingSoon}
          aria-disabled={comingSoon ? "true" : undefined}
          title={comingSoon ? `${label} is coming soon` : undefined}
          onClick={() => {
            if (!comingSoon) onSelectTab(id);
          }}
          className={`flex min-w-16 flex-col items-center gap-0.5 text-[11px] font-semibold ${comingSoon ? "cursor-not-allowed text-[#666E7D] opacity-60" : activeTab === id ? "text-[#2546D8]" : "text-[#525A69] hover:text-[#141519]"}`}
        >
          <Icon size={16} />
          <span>{label.replace("My ", "")}</span>
          {comingSoon && <span className="text-[8.5px] font-bold leading-none text-[#666E7D]">Coming soon</span>}
        </button>
      ))}
      {user && (
        <button type="button" aria-label="Get Free Credits" aria-haspopup="dialog" onClick={() => setInviting(true)}
          className="flex flex-col items-center gap-1 text-[11px] font-semibold text-[#2546D8]">
          <Zap size={16} /> Invite
        </button>
      )}
    </nav>
    {inviting && user && <ReferralDialog key={user.id} onClose={() => setInviting(false)} />}
    </>
  );
}
