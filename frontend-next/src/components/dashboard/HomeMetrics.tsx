import { pickGreeting } from "./greetings";
import { useEffect, useId, useState } from "react";
import { ArrowUpRight, Film, Camera, SquarePlay, Folder, Plus } from "lucide-react";
import { analyticsDisplay } from "@/lib/analyticsDisplay";
import type { CalendarCache } from "@/lib/calendarCache";
import type { ConnectedAccount, AnalyticsResponse, AnalyticsVideoItem } from "@/lib/socials";
import type { StudioTab } from "./studioNavigation";
import { PixelPlatform } from "./PixelPlatform";
import AnalyseView from "./AnalyseView";
import SocialAccountsView, { PlatformMark } from "./SocialAccountsView";
import PostFan from "./PostFan";
import styles from "@/app/dashboard/dashboard.module.css";

const drawings = {
  eye: { file:"eye", width:600, height:600, viewBox:"135 178 330 240" },
  watch: { file:"watch", width:736, height:1308, viewBox:"18 90 700 980" },
  television: { file:"tv", width:736, height:736, viewBox:"134 161 514 440" },
  keys: { file:"keys", width:766, height:722, viewBox:"0 0 766 722" },
};

function MetricArt({name}:{name:keyof typeof drawings}) {
  const id = useId();
  const {file,width,height,viewBox} = drawings[name];
  return <i className={`${styles.rise} ${styles[name]}`} aria-hidden="true">
    <svg viewBox={viewBox} focusable="false">
      <defs>
        {/* Convert dark strokes to alpha before tinting. Paper and pixels outside
            the source stay fully transparent even at fractional display scales. */}
        <filter id={id} colorInterpolationFilters="sRGB">
          <feColorMatrix type="matrix" values="0 0 0 0 0
                                               0 0 0 0 0
                                               0 0 0 0 0
                                               -.3 -1.1 -.1 1.25 0" result="ink"/>
          <feFlood floodColor="currentColor"/>
          <feComposite in2="ink" operator="in"/>
        </filter>
      </defs>
      <image width={width} height={height} href={`/metric-art/${file}.png`} filter={`url(#${id})`}/>
    </svg>
    {name==="watch" && <><i className={styles.minuteHand}/><i className={styles.hourHand}/></>}
  </i>;
}

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const filters = ["all", "youtube", "instagram"] as const;
type Filter = typeof filters[number];
type Snapshot = {
  views: number | null;
  label: string;
  retention?: number | null;
  posts: AnalyticsVideoItem[];
  count: number;
  series: {label:string; value:number}[];
  recent?: AnalyticsVideoItem[];
  accounts: {name: string; followers: string}[];
};

function snapshot(data: AnalyticsResponse, platform: Filter): Snapshot {
  const display = analyticsDisplay(data, 7, platform);
  return {
    views: display.value,
    label: display.useUploads ? "Upload views · lifetime" : display.reach ? "Daily reach · sum" : "Reported views",
    retention: data.summary?.avg_retention_pct,
    posts: [...display.listed].sort((a,b) => Date.parse(b.published_at || "") - Date.parse(a.published_at || "")),
    count: display.videos.length,
    series: display.items,
    recent: [...display.videos].sort((a,b) => Date.parse(b.published_at!) - Date.parse(a.published_at!)),
    accounts: data.accounts.filter(a => platform === "all" || a.platform === platform)
      .map(a => ({name: a.platform, followers: a.followers})),
  };
}

function ViewTrace({series}:{series:Snapshot["series"]}) {
  const id = useId();
  const [hover,setHover] = useState<number | null>(null);
  const peak = Math.max(1,...series.map(item => item.value));
  const points = series.map(({value},i) => ({
    x: series.length === 1 ? 90 : 5 + 170*i/(series.length-1),
    y: 42 - 35*value/peak,
  }));
  const line = points.map(({x,y},i) => {
    if (!i) return `M${x} ${y}`;
    const prev = points[i-1];
    const mid = (prev.x+x)/2;
    return `C${mid} ${prev.y} ${mid} ${y} ${x} ${y}`;
  }).join(" ");
  const active = hover != null && series[hover] ? hover : series.length-1;
  const point = points[active];
  if (!point) return null;
  return <span className={styles.trace} aria-hidden="true" onPointerLeave={()=>setHover(null)}
    onPointerMove={event=>{
      const rect = event.currentTarget.getBoundingClientRect();
      const x = (event.clientX-rect.left)*180/rect.width;
      setHover(Math.round(Math.max(0,Math.min(1,(x-5)/170))*(points.length-1)));
    }}>
    {hover != null && <em>{series[active].label} · {compact.format(series[active].value)}</em>}
    <svg viewBox="0 0 180 50" preserveAspectRatio="none">
      <defs><linearGradient id={id} x2="0" y2="1">
        <stop stopColor="currentColor" stopOpacity=".34"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/>
      </linearGradient></defs>
      <path d={line+" L175 50 H5 Z"} fill={`url(#${id})`}/>
      <path d={line} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
    </svg>
    <i style={{left:point.x/180*100+"%",top:point.y*2+"%"}}/>
  </span>;
}

export function Greeting({ name }: { name?: string }) {
  const [greeting, setGreeting] = useState("Welcome");
  useEffect(() => {
    const timer = setTimeout(() => {
      const key = "relativ:last-greeting";
      let previous = null;
      try { previous = sessionStorage.getItem(key); } catch { /* Private browsing */ }
      const next = pickGreeting(new Date().getHours(), previous);
      setGreeting(next);
      try { sessionStorage.setItem(key, next); } catch { /* Storage is optional */ }
    }, 0);
    return () => clearTimeout(timer);
  }, []);
  return <div className={styles.greeting}>
    <h1>{greeting.replace(/\?$/, "")}, {name?.trim().split(/\s+/)[0] || "Creator"}{greeting.endsWith("?") && "?"}</h1>
    <p>Paste a link, upload footage or pick an editing mode.</p>
  </div>;
}

function useReport(cache: CalendarCache | undefined, filter: Filter | null, accountKey: string | undefined,
  samples?: Record<Filter, Snapshot>) {
  const key = filter + ":" + accountKey;
  const [report,setReport] = useState<{key:string; data?:Snapshot; failed:boolean}>();
  useEffect(() => {
    if (!cache || !filter) return;
    let live = true;
    const refresh = () => {
      if (document.hidden) return;
      void cache.analytics.refresh(7,filter).then(result => {
        if (live) setReport({key,data:snapshot(result,filter),failed:false});
      }).catch(() => {
        if (live) setReport(prev=>({key,data:prev?.key===key ? prev.data : undefined,failed:true}));
      });
    };
    refresh();
    document.addEventListener("visibilitychange",refresh);
    return () => { live=false; document.removeEventListener("visibilitychange",refresh); };
  },[cache,filter,key]);
  return report?.key === key ? report : {data:filter ? samples?.[filter] : undefined,failed:false};
}

export function scrollHome(id: string) {
  const node = document.getElementById(id);
  node?.focus({preventScroll:true});
  node?.scrollIntoView({block:"start", behavior:window.matchMedia("(prefers-reduced-motion:reduce)").matches ? "instant" : "smooth"});
}

export default function HomeMetrics({ cache, samples, open, folders, onFolder }: {
  folders: {id:string; title:string; clips:unknown[]}[];
  onFolder: (id:string) => void;
  cache?: CalendarCache;
  samples?: Record<Filter, Snapshot>;
  open: (tab: StudioTab) => void;
}) {
  const [platform, setPlatform] = useState<Filter>("all");
  const [expanded,setExpanded] = useState(false);
  const [connected,setConnected] = useState<ConnectedAccount[] | undefined>(cache?.accounts.read()?.accounts);
  const [demo,setDemo] = useState(samples?.all.accounts ?? []);
  const accounts = samples ? demo : connected?.map(a=>({name:a.platform, followers:a.followers}));
  const accountKey = connected?.map(a=>a.id).join(",");
  const all = useReport(cache, "all", accountKey, samples);
  const filtered = useReport(cache, platform === "all" ? null : platform, accountKey, samples);
  const {data,failed} = platform === "all" ? all : filtered;
  function detail() {
    setExpanded(true);
    requestAnimationFrame(()=>scrollHome("home-report"));
  }
  const covers = (data?.recent ?? data?.posts ?? []).slice(0,4);
  const videos = all.data?.posts;
  const views = videos?.flatMap(post => post.platform === "youtube" && post.views != null ? [post.views] : []) ?? [];
  const peak = Math.max(1, ...views);
  return <section className={styles.overview} aria-label="Workspace overview">
    <section id="analyse" tabIndex={-1} aria-label="Analytics">
    <div className={styles.filterBar}>
      <h2>Analytics <small>Last 7 days</small></h2>
      <div role="group" aria-label="Platform">
        {filters.map(f => <button key={f} aria-pressed={platform === f} onClick={() => setPlatform(f)}>
          {f === "all" ? "All" : f === "youtube" ? <><SquarePlay size={14}/>YouTube</> : <><Camera size={13}/>Instagram</>}
        </button>)}
      </div>
    </div>
    {failed && <p role="status">Couldn’t refresh analytics.</p>}
    <div key={platform} className={styles.metrics}>
      <button onClick={detail}>
        <span>{data?.label ?? "Views"}</span>
        <strong>{data?.views == null ? "—" : compact.format(data.views)}</strong>
        <MetricArt name="eye"/>
        {data && <ViewTrace series={data.series}/>}
      </button>
      <button onClick={detail}>
        <span>Avg. retention</span>
        <strong>{data?.retention == null ? "—" : data.retention.toFixed(1) + "%"}</strong>
        <MetricArt name="watch"/>
        {data?.retention != null && <span className={styles.ruler} aria-hidden="true">
          <i style={{width: Math.min(100,Math.max(0,data.retention))+"%"}}/>
        </span>}
      </button>
      <div className={styles.postCard}>
        <button onClick={detail}>
          <MetricArt name="television"/>
          <span>New posts</span><strong>{data?.count ?? "—"}</strong>
        </button>
        <PostFan key={JSON.stringify(covers.map(p=>[p.platform,p.id]))} posts={covers} open={detail}/>
      </div>
      <button className={styles.connections} onClick={() => scrollHome("socials")}>
        <MetricArt name="keys"/>
        <span>Connections <b>{accounts?.length ?? "—"}</b></span>
        {accounts?.slice(0,3).map((account,i) => <small key={i}>
          <PixelPlatform name={account.name}/>{account.name}<b>{account.followers || "—"}</b>
        </small>)}
        {accounts && accounts.length > 0 && accounts.length < 3 &&
          <small className={styles.unavailable}><PixelPlatform name="Twitch"/>Twitch<b>Unavailable</b></small>}
        {!accounts?.length && <small className={styles.addAccount}><Plus size={27}/>Connect account</small>}
      </button>
    </div>
    <button className={styles.sectionLink} aria-expanded={expanded} aria-controls="home-report"
      onClick={()=>expanded ? setExpanded(false) : detail()}>{expanded ? "Hide report" : "View full report"}</button>
    <div id="home-report" tabIndex={-1} className={styles.report} hidden={!expanded}>
      {expanded && (cache ? <div className={styles.embedded}>
        <AnalyseView key={platform+(accountKey ?? "")} initialPlatform={platform} cache={cache} onConnectAccount={()=>scrollHome("socials")}/>
      </div> : <><h2>{data?.label} · Last 7 days</h2>
        {data?.series.map(point=><div className={styles.sampleAccount} key={point.label}>{point.label}
          <span className={styles.viewBar} style={{width:"60%"}}><span style={{width:100*point.value/Math.max(1,...data.series.map(p=>p.value))+"%"}}/></span>
          <small>{point.value.toLocaleString("en")}</small></div>)}</>)}
    </div>
    </section>
    <div className={styles.latest}><h2>Recent videos</h2><span>Lifetime views</span></div>
    {videos?.slice(0,5).map(post => {
      const content = <>
        <i style={post.thumbnail_url ? {backgroundImage: 'url(' + JSON.stringify(post.thumbnail_url) + ')'} : {}}>{!post.thumbnail_url && <Film size={15}/>}</i>
        <div><b>{post.title}</b><small>{post.platform} {post.published_at && " · " + new Date(post.published_at).toLocaleDateString()}</small></div>
        {post.platform === "youtube" && post.views != null && views.length > 1 &&
          <span className={styles.viewBar} aria-hidden="true"><span style={{width: (post.views / peak * 100) + "%"}}/></span>}
        <strong>{post.platform === "youtube" && post.views != null ? compact.format(post.views) : "—"}</strong><ArrowUpRight size={14}/>
      </>;
      return post.url?.startsWith("https://") ? <a className={styles.post} key={post.platform+post.id} href={post.url} target="_blank" rel="noreferrer">{content}</a>
        : <button className={styles.post} key={post.platform+post.id} onClick={detail}>{content}</button>;
    })}
    {!videos?.length && <button className={styles.post} onClick={() => scrollHome("socials")}>{videos ? "No recent posts. Manage connections" : all.failed ? "Manage connections" : "Loading posts…"}</button>}
    <section className={styles.projects}>
      <div className={styles.latest}><h2>Recent projects</h2>
        <button onClick={()=>open("projects")}>Show more <ArrowUpRight size={14}/></button>
      </div>
      {folders.slice(0,3).map(f=><button key={f.id} onClick={()=>onFolder(f.id)}>
        <Folder size={16}/><span>{f.title}</span><small>{f.clips.length} {f.clips.length===1?"clip":"clips"}</small>
      </button>)}
      {!folders.length && <p>Your next project will appear here.</p>}
    </section>
    <section className={styles.socialSection} id="socials" aria-label="Social accounts" tabIndex={-1}>
      {cache ? <div className={styles.embedded}>
        <SocialAccountsView cache={cache} onAccountsChange={setConnected} onOpenCalendar={()=>open("calendar")}/>
      </div> : <>
        <h2>Social accounts</h2>
        {["YouTube","Instagram","TikTok","LinkedIn","Facebook"].map(name=>{
          const linked = demo.some(a=>a.name===name);
          return <div key={name} className={styles.sampleAccount}>{["YouTube","Instagram"].includes(name) ? <PixelPlatform name={name}/> :
              <i className={styles.network}><PlatformMark platform={name.toLowerCase()}/></i>}{name}
            <button aria-label={(linked?"Disconnect ":"Connect ")+name} onClick={()=>setDemo(prev=>linked ?
              prev.filter(a=>a.name!==name) : [...prev,samples?.all.accounts.find(a=>a.name===name) ?? {name,followers:"—"}])}>
              {linked?"Disconnect":"+ Connect"}
            </button>
          </div>;
        })}
      </>}
      <div className={styles.sampleAccount}><PixelPlatform name="Twitch"/>Twitch<small>Unavailable</small></div>
    </section>
  </section>;
}
