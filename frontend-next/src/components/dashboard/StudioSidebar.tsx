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
  onOpenEdit?: () => void;
}

export default function StudioSidebar({ activeTab, onSelectTab, onOpenEdit }: StudioSidebarProps) {
  const { user, loading, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const ToggleIcon = collapsed ? ChevronsRight : ChevronsLeft;
  const name = user?.name || "Creator";
  const plan = user?.profile_pending ? null : getAccountPlan(user?.plan_tier);
  const [inviting, setInviting] = useState(false);
  const initial = name.charAt(0).toUpperCase();

  const group = (label: string, items: NavItem[]) => (
    <section className="space-y-1">
      <p className={collapsed ? "sr-only" : "px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F2EFE9]/42"}>{label}</p>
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
            className={`group flex h-9 w-full items-center rounded-lg font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${collapsed ? "justify-center text-[14px]" : "justify-between gap-1.5 px-2.5"} ${comingSoon ? "cursor-not-allowed text-[#F2EFE9]/42 opacity-60 text-[13px]" : "cursor-pointer text-[14px]"} transition-colors ${selected ? "bg-(image:--dashboard-primary) text-[#F2EFE9] shadow-[0_6px_20px_rgba(77,116,255,0.28)]" : comingSoon ? "" : "text-[#F2EFE9]/70 hover:bg-[#F2EFE9]/[0.05] hover:text-[#F2EFE9]"}`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Icon size={15} className={`shrink-0 ${selected ? "text-[#F2EFE9]" : comingSoon ? "text-[#F2EFE9]/40" : "text-[#F2EFE9]/52 group-hover:text-[#F2EFE9]"}`} />
              <span className={collapsed ? "sr-only" : "truncate"}>{itemLabel}</span>
            </span>
            {comingSoon && !collapsed && (
              <span className="shrink-0 whitespace-nowrap rounded-full border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-1.5 py-0.5 text-[9.5px] font-semibold text-[#F2EFE9]/55">
                Coming soon
              </span>
            )}
          </button>
        );
      })}
    </section>
  );

  const editItemClassName = `group flex h-9 w-full cursor-pointer items-center rounded-lg font-semibold text-[14px] text-[#F2EFE9]/78 transition-colors hover:bg-[#F2EFE9]/[0.05] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${collapsed ? "justify-center" : "justify-between gap-1.5 px-2.5"}`;

  return (
    <>
    <aside className={`sticky top-0 z-30 hidden h-screen shrink-0 select-none flex-col border-r border-[#F2EFE9]/[0.08] bg-[#111318]/95 backdrop-blur-xl lg:flex ${collapsed ? "w-16" : "w-[244px]"}`}>
      <div className={`flex h-16 shrink-0 items-center px-4 ${collapsed ? "justify-center" : "justify-between"}`}>
        {!collapsed && (
          <button
            type="button"
            onClick={() => onSelectTab("home")}
            aria-label="RelatiV Studio home"
            className="cursor-pointer rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <BrandLogo onDark iconWidth={30} wordmarkClassName="font-display text-base font-bold tracking-tight text-[#F2EFE9]" />
          </button>
        )}
        <button
          type="button"
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          aria-expanded={!collapsed}
          aria-controls="studio-desktop-navigation"
          onClick={() => setCollapsed(value => !value)}
          className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg border border-[#F2EFE9]/[0.1] bg-[#15171C] text-[#F2EFE9]/62 shadow-[0_1px_2px_rgba(0,0,0,0.28)] transition-colors hover:border-[#F2EFE9]/[0.18] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
        >
          <ToggleIcon size={15} aria-hidden="true" />
        </button>
      </div>

      <nav id="studio-desktop-navigation" aria-label="Studio navigation" className="flex-1 space-y-6 overflow-y-auto px-3 py-2">
        {group("Create", CREATE)}
        <section className="space-y-1">
          <p className={collapsed ? "sr-only" : "px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F2EFE9]/42"}>Edit</p>
          {onOpenEdit ? (
            <button
              type="button"
              onClick={onOpenEdit}
              aria-haspopup="dialog"
              title={collapsed ? "Edit Studio" : "Choose AI Edit or Manual Timeline"}
              className={editItemClassName}
            >
              <span className="flex min-w-0 items-center gap-2">
                <Wand2 size={15} className="shrink-0 text-[#4D74FF] group-hover:text-[#7A9BFF]" aria-hidden="true" />
                <span className={collapsed ? "sr-only" : "truncate"}>Edit Studio</span>
              </span>
              {!collapsed && (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[#F2EFE9]/[0.1] bg-[#1D2028] px-1.5 py-0.5 text-[9.5px] font-semibold tabular-nums text-[#F2EFE9]/68">
                  <span className="size-1.5 rounded-full bg-[#E8A849]" aria-hidden="true" />
                  2 modes
                </span>
              )}
            </button>
          ) : (
            <Link
              href="/edit"
              title={collapsed ? "Edit Studio" : "Drop a clip and say how you want it cut"}
              className={editItemClassName}
            >
              <span className="flex min-w-0 items-center gap-2">
                <Wand2 size={15} className="shrink-0 text-[#4D74FF] group-hover:text-[#7A9BFF]" aria-hidden="true" />
                <span className={collapsed ? "sr-only" : "truncate"}>Edit Studio</span>
              </span>
              {!collapsed && (
                <span className="shrink-0 rounded-full border border-[#F2EFE9]/[0.1] bg-[#1D2028] px-1.5 py-0.5 text-[9.5px] font-semibold text-[#F2EFE9]/62">
                  Beta
                </span>
              )}
            </Link>
          )}
        </section>
        {group("Publish", PUBLISH)}
      </nav>

      <div className="shrink-0 border-t border-[#F2EFE9]/[0.08] p-3">
        {!loading && user && (
          <button
            type="button"
            aria-haspopup="dialog"
            onClick={() => setInviting(true)}
            title={collapsed ? "Get Free Credits" : undefined}
            className={`mb-2 flex h-9 w-full cursor-pointer items-center gap-2 rounded-lg text-xs font-medium text-[#F2EFE9]/68 transition-colors hover:bg-[#4D74FF]/[0.14] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${collapsed ? "justify-center" : "px-3"}`}
          >
            <Zap size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
            <span className={collapsed ? "sr-only" : undefined}>Get Free Credits</span>
          </button>
        )}
        <details className="group/profile relative">
          <summary aria-label={collapsed ? `${name} profile menu` : undefined} className={`flex cursor-pointer list-none items-center gap-2.5 rounded-xl border border-[#F2EFE9]/[0.09] bg-[#15171C] px-2.5 py-2 text-left shadow-[0_2px_8px_rgba(0,0,0,0.28)] transition-colors hover:border-[#F2EFE9]/[0.18] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] [&::-webkit-details-marker]:hidden ${collapsed ? "justify-center !px-0" : ""}`}>
            <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-full border border-[#F2EFE9]/[0.14] bg-[#1D2028] text-sm font-bold text-[#F2EFE9]">{initial}</span>
            <span className={collapsed ? "sr-only" : "min-w-0 flex-1"}>
              <span className="block truncate text-sm font-semibold text-[#F2EFE9]">{name}</span>
              {plan && !plan.isFree && <span className="block truncate text-xs text-[#F2EFE9]/55">{plan.name}</span>}
            </span>
            {!collapsed && <ChevronDown size={16} aria-hidden="true" className="shrink-0 rotate-180 text-[#F2EFE9]/50 transition-transform motion-reduce:transition-none group-open/profile:rotate-0" />}
          </summary>
          <div className={`absolute z-10 space-y-0.5 rounded-xl border border-[#F2EFE9]/[0.12] bg-[#1D2028] p-1.5 shadow-[0_18px_48px_rgba(0,0,0,0.58)] ${collapsed ? "bottom-0 left-full ml-3 w-52" : "inset-x-0 bottom-full mb-2"}`}>
            {[
              { Icon: UserRound, label: "Profile", href: "/account" },
              { Icon: Key, label: "API access", href: "/api-access" },
              { Icon: BookOpen, label: "Learning center", href: "/learning-center" },
              { Icon: HelpCircle, label: "Help center", href: "/help-center" },
            ].map(({ Icon, label, href }) => (
              <Link
                key={label}
                href={href}
                className="flex h-8 w-full items-center gap-2.5 rounded-lg px-3 text-sm font-medium text-[#F2EFE9]/78 transition-colors hover:bg-[#F2EFE9]/[0.06] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              >
                <Icon size={14} className="text-[#F2EFE9]/52" /><span className="text-[#F2EFE9]">{label}</span>
              </Link>
            ))}
            <button
              type="button"
              onClick={() => void logout()}
              className="flex h-8 w-full cursor-pointer items-center gap-2.5 rounded-lg px-3 text-left text-sm font-medium text-rose-400 transition-colors hover:bg-rose-500/12 hover:text-rose-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-400"
            >
              <LogOut size={14} aria-hidden="true" />
              <span>Log out</span>
            </button>
          </div>
        </details>
      </div>
    </aside>
    <nav aria-label="Mobile studio navigation" className="fixed inset-x-3 bottom-3 z-40 flex h-14 items-center justify-around gap-0.5 rounded-xl border border-[#F2EFE9]/[0.12] bg-[#15171C]/95 px-1.5 shadow-[0_16px_42px_rgba(0,0,0,0.58)] backdrop-blur-xl lg:hidden">
      {CREATE.slice(0, 2).map(({ id, label, icon: Icon, comingSoon }) => (
        <button
          key={id}
          type="button"
          disabled={comingSoon}
          aria-disabled={comingSoon ? "true" : undefined}
          title={comingSoon ? `${label} is coming soon` : undefined}
          onClick={() => {
            if (!comingSoon) onSelectTab(id);
          }}
          className={`flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg py-1 text-[10.5px] font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${comingSoon ? "cursor-not-allowed text-[#F2EFE9]/40 opacity-60" : activeTab === id ? "text-[#4D74FF]" : "text-[#F2EFE9]/62 hover:text-[#F2EFE9]"}`}
        >
          <Icon size={16} />
          <span className="truncate">{label.replace("My ", "").replace("Clip ", "")}</span>
        </button>
      ))}
      {onOpenEdit ? (
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={onOpenEdit}
          className="flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg py-1 text-[10.5px] font-semibold text-[#F2EFE9]/78 transition-colors hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
        >
          <Wand2 size={16} className="text-[#4D74FF]" aria-hidden="true" />
          <span className="truncate">Edit</span>
        </button>
      ) : (
        <Link
          href="/edit"
          className="flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg py-1 text-[10.5px] font-semibold text-[#F2EFE9]/78 transition-colors hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
        >
          <Wand2 size={16} className="text-[#4D74FF]" aria-hidden="true" />
          <span className="truncate">Edit</span>
        </Link>
      )}
      {PUBLISH.slice(0, 2).map(({ id, label, icon: Icon, comingSoon }) => (
        <button
          key={id}
          type="button"
          disabled={comingSoon}
          aria-disabled={comingSoon ? "true" : undefined}
          title={comingSoon ? `${label} is coming soon` : undefined}
          onClick={() => {
            if (!comingSoon) onSelectTab(id);
          }}
          className={`flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg py-1 text-[10.5px] font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${comingSoon ? "cursor-not-allowed text-[#F2EFE9]/40 opacity-60" : activeTab === id ? "text-[#4D74FF]" : "text-[#F2EFE9]/62 hover:text-[#F2EFE9]"}`}
        >
          <Icon size={16} />
          <span className="truncate">{label.replace("My ", "")}</span>
        </button>
      ))}
      {user && (
        <button
          type="button"
          aria-label="Get Free Credits"
          aria-haspopup="dialog"
          onClick={() => setInviting(true)}
          className="flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg py-1 text-[10.5px] font-semibold text-[#7A9BFF] transition-colors hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
        >
          <Zap size={16} />
          <span className="truncate">Invite</span>
        </button>
      )}
    </nav>
    {inviting && user && <ReferralDialog key={user.id} onClose={() => setInviting(false)} />}
    </>
  );
}
