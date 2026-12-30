"use client";

import { useDashboardEditAccess } from "./EditAccess";
import ThemeToggle from "@/components/ThemeToggle";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  Folder, Search, Video, Zap, HelpCircle, Key, ChevronDown, ChevronsLeft, ChevronsRight, BookOpen, LogOut, UserRound, Wand2,
} from "lucide-react";
import { MediaGrid, type HomeLibrary } from "./HomeMedia";
import ReferralDialog from "./ReferralDialog";
import { getAccountPlan } from "@/lib/account-plan";
import { useAuth } from "@/lib/AuthContext";
import styles from "@/app/dashboard/dashboard.module.css";
import BrandLogo from "@/components/BrandLogo";

import { CREATE, PUBLISH, type StudioTab } from "./studioNavigation";

export type { StudioTab } from "./studioNavigation";

const widthKey = "relativ.studio.sidebarWidth";
const minimumWidth = 218;

function SidebarGrip() {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<{pointer:number; start:number; width:number} | null>(null);

  function resize(width:number | null, save=false) {
    const grip = ref.current;
    const rail = grip?.parentElement;
    if (!grip || !rail) return;
    const max = Math.max(minimumWidth,Math.min(420,window.innerWidth-742));
    const next = width == null ? null : Math.round(Math.max(minimumWidth,Math.min(max,width)));
    if (next == null) rail.style.removeProperty("--rail-width");
    else rail.style.setProperty("--rail-width", next+"px");
    grip.setAttribute("aria-valuemax",String(max));
    grip.setAttribute("aria-valuenow",String(next ?? rail.offsetWidth));
    if (save) {
      try {
        if (next == null) localStorage.removeItem(widthKey);
        else localStorage.setItem(widthKey,String(next));
      } catch { /* Resizing still works when browser storage is disabled. */ }
    }
  }

  useEffect(()=>{
    function restore() {
      let width=0;
      try { width=Number(localStorage.getItem(widthKey)); } catch { /* Use the responsive default. */ }
      resize(Number.isFinite(width) && width>0 ? width : null);
    }
    restore();
    window.addEventListener("resize",restore);
    return ()=>window.removeEventListener("resize",restore);
  },[]);

  return <div ref={ref} role="separator" aria-label="Resize sidebar" aria-orientation="vertical"
    aria-controls="studio-desktop-navigation" aria-valuemin={minimumWidth} aria-valuemax={420}
    aria-valuenow={244} tabIndex={0} className={styles.grip} title="Drag to resize · Double-click to reset"
    onDoubleClick={()=>resize(null,true)}
    onKeyDown={event=>{
      const width=event.currentTarget.parentElement!.offsetWidth;
      const step=event.shiftKey ? 32 : 8;
      switch(event.key) {
        case "ArrowLeft": resize(width-step,true); break;
        case "ArrowRight": resize(width+step,true); break;
        case "Home": resize(minimumWidth,true); break;
        case "End": resize(420,true); break;
        case "Enter": resize(null,true); break;
        default: return;
      }
      event.preventDefault();
    }}
    onPointerDown={event=>{
      if (!event.isPrimary || event.button!==0) return;
      const grip=event.currentTarget;
      grip.setPointerCapture(event.pointerId);
      drag.current={pointer:event.pointerId,start:event.clientX,width:grip.parentElement!.offsetWidth};
    }}
    onPointerMove={event=>{
      const state=drag.current;
      if (state?.pointer===event.pointerId) resize(state.width+event.clientX-state.start);
    }}
    onLostPointerCapture={event=>{
      if (drag.current?.pointer!==event.pointerId) return;
      drag.current=null;
      resize(event.currentTarget.parentElement!.offsetWidth,true);
    }}/>;
}

interface StudioSidebarProps {
  dark?: boolean;
  library?: HomeLibrary;
  attach?: (file: File) => void;
  folders?: {id: string; title: string; sourceThumbnailUrl?: string; clips: unknown[]}[];
  onFolder?: (id: string) => void;
  activeTab: StudioTab;
  onSelectTab: (tab: StudioTab) => void;
}

export default function StudioSidebar({ library, attach, folders = [], onFolder, activeTab, dark = activeTab === "home", onSelectTab }: StudioSidebarProps) {
  const canEdit = useDashboardEditAccess();
  const { user, loading, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const ToggleIcon = collapsed ? ChevronsRight : ChevronsLeft;
  const name = user?.name || "Creator";
  const plan = user?.profile_pending ? null : getAccountPlan(user?.plan_tier);
  const [inviting, setInviting] = useState(false);
  const initial = name.charAt(0).toUpperCase();

  const [vaultOpen, setVaultOpen] = useState(true);
  const destinations = [...CREATE, ...PUBLISH];

  return (
    <>
    <aside data-collapsed={collapsed} className={`${styles.rail} sticky top-0 z-30 hidden h-screen shrink-0 select-none flex-col border-r border-[#141519]/[0.09] bg-[#FAF8F3]/95 backdrop-blur-xl lg:flex`}>
      <div className={`flex h-16 shrink-0 items-center px-4 ${collapsed ? "justify-center" : "justify-between"}`}>
        {!collapsed && (
          <button
            type="button"
            onClick={() => onSelectTab("home")}
            aria-label="RelatiV Studio home"
            className="cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] rounded-md"
          >
            <BrandLogo onDark={dark} iconWidth={30} wordmarkClassName="font-display text-base font-bold tracking-tight text-[#141519]" />
          </button>
        )}
        {!collapsed && <ThemeToggle className={styles.appearanceButton}/>}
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

      <nav id="studio-desktop-navigation" aria-label="Studio navigation" className={styles.navigation}>
        {activeTab === "home" && <div className={styles.actions}>
          <button className={styles.newVideo} type="button" title="New video" aria-label="New video"
            onClick={() => { const input = document.getElementById("home-source") as HTMLInputElement | null; input?.focus(); input?.select(); }}>
            <Video size={17}/>{!collapsed && <>New video <span aria-hidden>+</span></>}
          </button>
          {!collapsed && <button type="button" title="Search VOD Vault" aria-label="Search VOD Vault"
            onClick={() => onSelectTab("projects")}><Search size={17}/></button>}
        </div>}
        {destinations.map(({id,label,icon:Icon}) => <div key={id}>
          <div className={styles.navRow}>
            <button type="button" data-studio={id} aria-current={id===activeTab ? "page" : undefined}
              title={collapsed ? label : undefined} onClick={()=>onSelectTab(id)}>
              <Icon size={17}/><span className={collapsed ? "sr-only" : undefined}>{label}</span>
            </button>
            {id==="projects" && !collapsed && <button type="button" aria-expanded={vaultOpen}
              aria-controls="vault-folders" aria-label="Recent projects" onClick={()=>setVaultOpen(v=>!v)}>
              <ChevronDown size={15}/>
            </button>}
          </div>
          {id==="projects" && !collapsed && <div id="vault-folders" hidden={!vaultOpen} className={styles.quick}>
            {folders.slice(0,4).map(f=><button type="button" key={f.id} onClick={()=>onFolder?.(f.id)}>
              <Folder size={13}/><span className="truncate">{f.title}</span><small>{f.clips.length}</small>
            </button>)}
            {!folders.length && <small>No projects yet</small>}
          </div>}
        </div>)}
        <div className={styles.navRow}>
          <Link href="/edit" title="Edit Studio">
            <Wand2 size={17}/><span className={collapsed ? "sr-only" : undefined}>Edit Studio</span>
            {!collapsed && <small>{canEdit ? "Beta" : "Very soon"}</small>}
          </Link>
        </div>
        {!collapsed && activeTab==="home" && canEdit && library && attach && <MediaGrid sidebar library={library} select={attach}/>}
      </nav>
      {!collapsed && <SidebarGrip/>}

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
          <div className={`absolute z-10 space-y-1 rounded-2xl border border-white/15 bg-linear-to-b from-[#191919] to-[#101010] p-2 text-neutral-100 shadow-[0_16px_42px_#0009,inset_0_1px_#ffffff0d] ${collapsed ? "bottom-0 left-full ml-3 w-52" : "inset-x-0 bottom-full mb-2"}`}>
            {[
              { Icon: UserRound, label: "Profile", href: "/account" },
              { Icon: Key, label: "API access", href: "/api-access" },
              { Icon: BookOpen, label: "Learning center", href: "/learning-center" },
              { Icon: HelpCircle, label: "Help center", href: "/help-center" },
            ].map(({ Icon, label, href }) => (
              <Link
                key={label}
                href={href + "?from=dashboard"}
                className="flex h-10 w-full items-center gap-2.5 rounded-lg px-3 text-sm font-medium group/item hover:bg-white/10 hover:text-white focus-visible:bg-white/10 transition-colors"
              >
                <Icon size={16} aria-hidden="true" className="text-neutral-400 group-hover/item:text-white" />
                <span>{label}</span>
                <ChevronDown size={14} aria-hidden="true" className="ml-auto -rotate-90 text-neutral-500 group-hover/item:text-white" />
              </Link>
            ))}
            <hr className="mx-2 border-white/10" />
            <button
              type="button"
              onClick={() => void logout()}
              className="flex h-10 w-full cursor-pointer items-center gap-2.5 rounded-lg px-3 text-left text-sm font-medium text-rose-300 transition-colors hover:bg-rose-400/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-600"
            >
              <LogOut size={14} aria-hidden="true" />
              <span>Log out</span>
            </button>
          </div>
        </details>
      </div>
    </aside>
    <nav className="fixed inset-x-3 bottom-3 z-40 flex h-14 items-center justify-around rounded-xl border border-[#141519]/12 bg-white/95 px-2 shadow-[0_12px_32px_rgba(20,21,25,0.12)] backdrop-blur-xl lg:hidden">
      {destinations.map(({ id, label, icon: Icon, comingSoon }) => (
        <button
          key={id}
          type="button"
          disabled={comingSoon}
          aria-disabled={comingSoon ? "true" : undefined}
          title={comingSoon ? `${label} is coming soon` : undefined}
          onClick={() => {
            if (!comingSoon) onSelectTab(id);
          }}
          data-studio={id} aria-current={activeTab === id ? "page" : undefined}
          className={`flex min-w-0 flex-col items-center gap-0.5 text-[11px] font-semibold ${comingSoon ? "cursor-not-allowed text-[#666E7D] opacity-60" : activeTab === id ? "text-[#2546D8]" : "text-[#525A69] hover:text-[#141519]"}`}
        >
          <Icon size={16} />
          <span>{id === "assets" ? "Assets" : label}</span>
          {comingSoon && <span className="text-[8.5px] font-bold leading-none text-[#666E7D]">Coming soon</span>}
        </button>
      ))}
      <ThemeToggle className={styles.appearanceButton}/>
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
