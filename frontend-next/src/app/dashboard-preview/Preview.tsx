"use client";

import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Folder, Search } from "lucide-react";
import { useRef, useState } from "react";
import PreviewEditor, { type PreviewDraft } from "./PreviewEditor";
import StudioSidebar from "@/components/dashboard/StudioSidebar";
import { useHomeMedia } from "@/components/dashboard/HomeMedia";
import StudioHero, { type StudioHeroHandle } from "@/components/dashboard/StudioHero";
import HomeMetrics, { Greeting, scrollHome } from "@/components/dashboard/HomeMetrics";
import styles from "../dashboard/dashboard.module.css";

const titles = ["Desk setup tour","Why I quit my job","Build in public","Podcast · Ep. 12","Launch teaser","Coffee break"];
const folders = ["QGIY1frbVik","CVh_dWt0KW0","moRYAnvYBYw","4IOAbfXuv9s","AhP7zqoNbe8","bASwlpgUBR8"].map((key,i) => ({
  id: String(i), taskId:key, status:"ready" as const, title: titles[i], sourceThumbnailUrl: "/demo/"+key+"/source.jpg", clips: Array(12-i)
}));
const posts = folders.map((f,i) => ({
  id: f.id, title: f.title, thumbnail_url: f.sourceThumbnailUrl, platform: i%2 ? "instagram" as const : "youtube" as const,
  views: [5340,0,8600,0,3200,0][i], likes: 140, comments: 11
}));
const accounts = [{name:"YouTube",followers:"8.7K"},{name:"Instagram",followers:"5.2K"}];
function week(values:number[]) {
  return values.map((value,i) => ({label:["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][i],value}));
}
const samples = {
  all: {label:"Reported views", views:46200, series:week([2300,5600,4100,9200,6300,7300,11400]), retention:36, count:6, posts, accounts},
  youtube: {label:"Reported views", views:46200, series:week([2300,5600,4100,9200,6300,7300,11400]), retention:36, count:3, posts:posts.filter(p=>p.platform==="youtube"), accounts:accounts.slice(0,1)},
  instagram: {label:"Daily reach · sum", views:18900, series:week([3200,2100,3700,1400,2800,2300,3400]), count:3, posts:posts.filter(p=>p.platform==="instagram"), accounts:accounts.slice(1)}
};

export default function Preview() {
  const vault = useSearchParams().get("tab")==="projects";
  const [query,setQuery] = useState("");
  const visible = folders.filter(f=>f.title.toLowerCase().includes(query.trim().toLowerCase()));
  function navigate(vaultPage:boolean) {
    window.history.pushState(null, "", vaultPage ? "?tab=projects" : "/dashboard-preview");
    window.scrollTo(0,0);
  }
  const [draft,setDraft] = useState<PreviewDraft|null>(null);
  const library = useHomeMedia(undefined, true);
  const hero = useRef<StudioHeroHandle>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [title,setTitle] = useState("");
  function show(label: string) { setTitle(label); dialog.current?.showModal(); }
  function folder(id: string) { show(titles[Number(id)]); }
  return <div className={styles.typography}>
    {draft && <PreviewEditor draft={draft} exit={() => setDraft(null)}/>}
    <div hidden={!!draft} style={draft ? {display:"none"} : undefined} data-theme="black" data-tab={vault?"projects":"home"} className={`${styles.studio} flex min-h-screen font-sans`}>
      <StudioSidebar dark library={library} attach={file => hero.current?.attach(file)} activeTab={vault?"projects":"home"} folders={folders} onFolder={folder} onSelectTab={tab => {
        if (tab === "home") {
          if (vault) navigate(false);
          else document.getElementById("home-source")?.focus();
        } else if (tab === "projects") navigate(true);
        else if (tab === "socials" || tab === "analyse") scrollHome(tab);
        else show(tab === "assets" ? "Asset library" : tab);
      }} />
      <div className="flex-1 flex flex-col min-w-0 bg-[var(--canvas)]">
        <main className="w-full px-5 pb-24 sm:px-8 pt-12 lg:pt-20">
          {vault && <section className={styles.vaultPreview}>
            <Link href="/dashboard-preview"><ArrowLeft size={15}/>Home</Link>
            <h1>VOD Vault</h1>
            <label><Search size={16}/><input type="search" placeholder="Search projects" aria-label="Search projects"
              value={query} onChange={event=>setQuery(event.target.value)}/></label>
            <div>{visible.map(f=><button key={f.id} onClick={()=>folder(f.id)}>
              <i style={{backgroundImage:'url('+f.sourceThumbnailUrl+')'}}/>
              <span><Folder size={15}/>{f.title}</span><small>{f.clips.length} clips</small>
            </button>)}</div>
            {!visible.length && <p>No matching projects</p>}
          </section>}
          <div hidden={vault} className="mx-auto max-w-[820px] space-y-5">
            <Greeting name="Deepraj"/>
            <StudioHero ref={hero} library={library} folders={folders} onOpenFolder={folder} previewAction={show} previewEditor={(file,brief,mode) => setDraft({file,brief,mode})}/>
            <HomeMetrics samples={samples} folders={folders} onFolder={folder} open={tab=>tab==="projects" ? navigate(true) : show(tab)}/>
            <p className="text-center text-xs text-zinc-400">Interactive preview · Sample data</p>
          </div>
        </main>
      </div>
      <dialog ref={dialog} className="m-auto rounded-2xl bg-[var(--surface)] text-white border border-white/10 p-6 backdrop:bg-black/60">
        <h2 className="text-xl font-semibold capitalize">{title}</h2>
        <p className="my-4 text-sm text-zinc-400">Open the signed-in dashboard to use this feature.</p>
        <button className="cursor-pointer text-[var(--accent)]" onClick={() => dialog.current?.close()}>Back to preview</button>
      </dialog>
    </div>
  </div>;
}
