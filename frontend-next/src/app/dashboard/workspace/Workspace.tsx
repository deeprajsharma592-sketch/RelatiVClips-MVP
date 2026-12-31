"use client";

import ClipThumbnail from "@/components/dashboard/ClipThumbnail";
import { cleanClipTitle } from "@/lib/clipPostCopy";
import type { Clip } from "@/types";
import { formatElapsed } from "@/app/edit/studio/Wave";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Check,
  Clapperboard,
  Download,
  FileVideo2,
  FolderOpen,
  Lightbulb,
  NotebookPen,
  Undo2,
  Film,
  RectangleVertical,
  Scissors,
  Video,
} from "lucide-react";
import {
  useWorkspaceDraft,
  type WorkspaceDraft,
} from "@/components/dashboard/WorkspaceDraft";
import { useDashboardEditAccess } from "@/components/dashboard/EditAccess";
import {
  ClipCounter,
  affordableClips,
} from "@/components/dashboard/ClipControls";
import PreGenConfigModal from "@/components/dashboard/PreGenConfigModal";
import { clipLaunchUrl } from "@/lib/clip-launch";
import {
  getYouTubeThumbnail,
  getYouTubeThumbnailFallback,
} from "@/lib/youtube";
import { stageRecording } from "@/lib/editor-flight";
import { fetchCredits } from "@/lib/api";
import {
  POLISH_CREDITS_PER_CLIP,
} from "@/lib/creator-pricing";
import { useAuth } from "@/lib/AuthContext";
import StudioSidebar from "@/components/dashboard/StudioSidebar";
import dashboard from "../dashboard.module.css";
import s from "./workspace.module.css";

function Riv({ size = 34 }: { size?: number }) {
  return (
    <Image
      unoptimized
      src="/brand/relativ-mark.svg"
      alt=""
      width={size}
      height={size}
    />
  );
}

function Preview({ draft }: { draft: WorkspaceDraft | null }) {
  const file = draft?.mode === "talking-head" ? draft.file : undefined;
  const video = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!file || !video.current) return;
    const url = URL.createObjectURL(file);
    video.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const [fallback, setFallback] = useState(false);
  const poster = fallback
    ? getYouTubeThumbnailFallback(draft?.url)
    : getYouTubeThumbnail(draft?.url);
  return (
    <section className={s.stage} aria-label="Vertical preview">
      <div className={s.frame}>
        {file && !failed ? (
          <video
            ref={video}
            controls
            playsInline
            preload="metadata"
            onError={() => setFailed(true)}
          />
        ) : poster && !failed ? (
          <Image
            fill
            unoptimized
            src={poster}
            alt="YouTube source thumbnail"
            onError={() => (fallback ? setFailed(true) : setFallback(true))}
          />
        ) : (
          <div className={s.empty}>
            <div className={s.frames}>
              <Film size={30} strokeWidth={1.3} />
            </div>
            <strong>
              {failed ? "Preview unavailable" : "Your video goes here"}
            </strong>
            <span>
              {draft?.mode === "faceless"
                ? "Start with a story idea."
                : draft
                  ? "Your source is attached."
                  : "Add a video to get started."}
            </span>
          </div>
        )}
      </div>
      <span className={s.caption}>
        <RectangleVertical size={14} />
        9:16 ·{" "}
        {poster
          ? "Source thumbnail"
          : file
            ? "Original video"
            : "Vertical preview"}
      </span>
    </section>
  );
}

const labels = {
  clip: "Clip a video",
  "talking-head": "Edit talking head",
  faceless: "Faceless documentary",
};

type Activity = {
  clips?: Clip[];
  selectClip?: (index: number) => void;
  downloadClip?: (clip: Clip) => void;
  selectedClipIndex?: number;
  title?: string; thumbnail?: string | null; total: number | null; ready: number;
  step: string; progress: number; elapsed: number; remaining: number | null;
  stopped: boolean; finished: boolean; actions: { label: string; at: number }[];
};

function timing(job: Activity) {
  if (job.finished) return "Rendering is complete.";
  if (job.stopped) return job.step;
  const estimate = job.remaining && job.remaining > 0
    ? `About ${Math.ceil(job.remaining / 60)} min left, based on the latest estimate.`
    : "I don’t have a reliable finish time yet.";
  return `${formatElapsed(job.elapsed)} elapsed. ${estimate}`;
}

function ClipResult({ job, clip, index }: { job: Activity; clip: Clip; index: number }) {
  const title = cleanClipTitle(clip, index);
  const duration = clip.duration_s || (clip.end - clip.start);
  const current = job.selectedClipIndex === index;
  return (
    <article className={s.media} aria-label={title}>
      <button type="button" className={s.previewClip} disabled={!job.selectClip}
        aria-label={`Show clip ${index + 1} in player`} aria-pressed={current}
        onClick={() => job.selectClip?.(index)}>
        <Film size={28} aria-hidden />
        <ClipThumbnail clip={clip} className={s.poster} />
        {duration > 0 && Number.isFinite(duration) && <time>{formatElapsed(duration)}</time>}
        <span><RectangleVertical size={12} />{current ? "In player" : "Show in player"}</span>
      </button>
      <div className={s.mediaMeta}>
        <div>
          <strong>{title}</strong>
          <small>Clip {index + 1}{clip.file_size_mb > 0 && ` · ${Number(clip.file_size_mb.toFixed(1))} MB`}</small>
        </div>
        {job.downloadClip && <button type="button" aria-label={`Download ${title}`}
          onClick={() => job.downloadClip?.(clip)}><Download size={16}/> Save</button>}
      </div>
    </article>
  );
}

function ActivityPanel({ job, faceless }: { job: Activity; faceless: boolean }) {
  const completed = job.finished && !job.stopped;
  return <div className={s.activity}>
    <div className={s.request}>
      {job.thumbnail && <ClipThumbnail clip={null} sourceUrl={job.thumbnail} className={s.sourceThumb}/>}
      <div><small>{job.title || "Source video"}</small>
      <strong>{faceless ? "Make a documentary" : job.total ? `Make ${job.total} ${job.total === 1 ? "clip" : "clips"} from this video` : "Make clips from this video"}</strong></div>
    </div>
    <div className={s.report} data-complete={completed}>
      <div className={s.reportHead}>
        <strong>{completed && <Check size={16} aria-hidden/>}{completed ? faceless ? "Video ready" : job.ready === 1 ? "Clip ready" : "Clips ready" : job.stopped ? "Processing stopped" : "Working on your video"}</strong>
        {!!job.total && <span>{job.ready} / {job.total} ready</span>}
      </div>
      {!job.stopped && !completed && <progress max={100} value={job.progress} aria-label="Job progress"/>}
      {!completed && !job.stopped && <p>{timing(job)}</p>}
      {!completed && job.actions.map(({label, at}, i) => <div className={s.action} key={i}>
        <time>{formatElapsed(at)}</time>
        <span>{/render|export/i.test(label) ? "Render" : /audio|transcri/i.test(label) ? "Audio" : /select|moment|clip/i.test(label) ? "Cut" : "Video"}</span>
        {label}
      </div>)}
      {(job.stopped || (!completed && job.actions.at(-1)?.label !== job.step) ||
        (completed && job.ready !== job.total)) && <p>{job.step}</p>}
    </div>
    {job.clips?.map((clip, index) => <ClipResult key={clip.clip_id || index} clip={clip} index={index} job={job}/>)}
    {completed && <Link className={s.vault} href="/dashboard?tab=projects"><FolderOpen size={16}/>Open VOD Vault <ArrowRight size={14}/></Link>}
  </div>;
}

export default function WorkspacePage({ stage, activity, facelessId }: { facelessId?: string | null; stage: ReactNode; activity: Activity | null }) {
  const workspace = useWorkspaceDraft();
  const access = useDashboardEditAccess();
  const { user } = useAuth();
  const saved = workspace?.draft;
  const draft = facelessId ? (saved?.mode === "faceless" && saved.taskId === facelessId
    ? saved : { mode: "faceless" as const, brief: "", taskId: facelessId })
    : stage ? null : saved;
  if (!user || !workspace)
    return (
      <div className="grid min-h-dvh place-items-center bg-black">
        <Riv size={64} />
      </div>
    );
  return (
    <Workspace
      key={facelessId || (stage ? "clip" : draft?.mode ?? "empty")}
      activity={activity}
      stage={stage}
      draft={draft && (draft.mode === "clip" || access) ? draft : null}
      update={workspace.setDraft}
    />
  );
}

function Workspace({
  activity,
  stage,
  draft,
  update,
}: {
  activity: Activity | null;
  stage: ReactNode;
  draft: WorkspaceDraft | null;
  update: (d: WorkspaceDraft | null) => void;
}) {
  const router = useRouter();
  const [split, setSplit] = useState(60);
  const resize = (value: number) => setSplit(Math.max(38, Math.min(72, Math.round(value))));
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<
    { question: string; answer: string; canApply: boolean }[]
  >([]);
  const [pending, setPending] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const [settings, setSettings] = useState(false);
  const [retry, setRetry] = useState(0);
  const [offline, setOffline] = useState(false);
  const [initialBrief] = useState(
    draft && draft.mode !== "clip" ? draft.brief : "",
  );
  const notes = useRef<string[]>([]);
  const log = useRef<HTMLDivElement>(null);
  const clip = draft?.mode === "clip" ? draft : null;
  const mode = draft?.mode ?? (stage ? "clip" : undefined);
  const Icon =
    mode === "faceless"
      ? Clapperboard
      : mode === "talking-head"
        ? Video
        : Scissors;
  const limit = clip ? affordableClips(clip.pricing) : 0;
  const needsRates = clip?.pricing.balance === null;
  useEffect(() => {
    if (!clip || !needsRates) return;
    let active = true;
    fetchCredits()
      .then((c) => {
        if (!active) return;
        const pricing = {
          balance: c.balance,
          rate: c.credits_per_clip,
          polish: c.edit_polish_credits ?? POLISH_CREDITS_PER_CLIP,
        };
        update({
          ...clip,
          pricing,
          count: Math.max(1, Math.min(clip.count, affordableClips(pricing))),
        });
      })
      .catch(() => {
        if (active) setOffline(true);
      });
    return () => {
      active = false;
    };
  }, [clip, needsRates, retry, update]);
  useEffect(() => {
    if (log.current && (messages.length || pending)) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, pending]);
  const edit = draft && draft.mode !== "clip" && (!stage || draft.mode === "faceless") ? draft : null;
  const intro = !draft
    ? "Choose a video or editing project on the dashboard to get started."
    : clip
      ? "Choose how many clips you want, then review the time range and captions in Clip settings."
      : mode === "faceless"
        ? "What should viewers be curious about? I can suggest a story structure, visuals or a narration style."
        : "How should this edit feel? I can suggest cuts, pacing and caption styles for your recording.";

  function addNote(text: string) {
    if (!edit || !text.trim()) return;
    notes.current.push(edit.brief);
    update({ ...edit, brief: [edit.brief, text.trim()].filter(Boolean).join("\n\n") });
  }

  async function send(value: string) {
    const question = value.trim();
    if (!edit || !question || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(question);
    setInput("");
    try {
      const response = await fetch("/api/edit/riv", {
        method: "POST", headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          mode: edit.mode, message: question, brief: edit.brief.slice(-1600),
          recent: messages.filter(m => m.canApply).slice(-2)
            .map(m => (m.question + "\n" + m.answer).slice(0, 1200)),
        }),
      });
      const { answer, canApply } = await response.json();
      if (typeof answer !== "string") throw new Error();
      if (!controller.signal.aborted) {
        setMessages(prev => [...prev, { question, answer, canApply: response.ok && canApply === true }]);
        if (!response.ok) setInput(current => current || question);
      }
    } catch {
      if (!controller.signal.aborted) {
        setMessages(prev => [...prev, { question, answer: "I couldn’t connect. Try again or add your own note.", canApply: false }]);
        setInput(current => current || question);
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending("");
    }
  }
  function proceed() {
    if (!draft) return;
    if (draft.mode === "clip") {
      setSettings(true);
      return;
    }
    const id = stageRecording(draft.file, draft.brief, {
      url: draft.url,
      assets: draft.assets,
      reference: draft.reference,
    });
    router.push("/edit/" + draft.mode + "?recording=" + id);
  }
  return (
    <div
      className={dashboard.studio + " flex h-dvh bg-black"}
      data-theme="black"
    >
      <StudioSidebar
        dark
        activeTab="workspace"
        onSelectTab={(tab) =>
          router.push(tab === "home" ? "/dashboard" : "/dashboard?tab=" + tab)
        }
      />
      <div className={s.shell}>
        <div className={s.bar}>
          <Link href="/dashboard">
            <ArrowLeft size={16} /> Dashboard
          </Link>
          <span>
            <Icon size={16} />
            {mode ? labels[mode] : "Workspace"}
          </span>
          {draft && (
            <button className={s.primary} onClick={proceed}>
              {clip ? "Clip settings" : "Open editor"}
              <ArrowRight size={16} />
            </button>
          )}
        </div>
        <div className={s.layout} style={{ "--preview": split + "%" } as React.CSSProperties} data-processing={stage ? "true" : undefined}>
          {stage ? (
            <section className={s.processing} aria-label={mode === "faceless" ? "Faceless generation" : "Clip generation"}>{stage}</section>
          ) : <Preview key={draft?.url} draft={draft} />}
          <div role="separator" aria-label="Resize preview and Riv" aria-orientation="vertical"
            aria-valuenow={split} aria-valuemin={38} aria-valuemax={72} tabIndex={0} className={s.divider}
            onPointerDown={e => e.currentTarget.setPointerCapture(e.pointerId)}
            onPointerMove={e => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
              const bounds = e.currentTarget.parentElement!.getBoundingClientRect();
              resize(100 * (e.clientX - bounds.left) / bounds.width);
            }}
            onDoubleClick={() => resize(60)}
            onKeyDown={e => {
              const values: Record<string, number> = { ArrowLeft: split - 2, ArrowRight: split + 2, Home: 38, End: 72 };
              if (e.key in values) { e.preventDefault(); resize(values[e.key]); }
            }}/>
          <section className={s.chat} aria-label={edit ? "Chat with Riv" : "Riv updates"}>
            <div className={s.identity}>
              <Riv size={30} />
              <h1>Riv</h1>
              <span>{edit ? labels[edit.mode] : "Updates only"}</span>
            </div>
            <div className={s.thread} ref={log} role="log" aria-live="polite">
              {draft && <div className={s.request}>
                {draft.url && <ClipThumbnail clip={null} sourceUrl={getYouTubeThumbnail(draft.url) || undefined} className={s.sourceThumb}/>}
                {edit?.file && <FileVideo2 size={24} aria-hidden/>}
                <div>
                  {edit?.file && <small>{edit.file.name}{edit.file.size > 0 && ` · ${(edit.file.size / 1048576).toFixed(1)} MB`}</small>}
                  <strong>{clip ? "Make clips from this video" : initialBrief || labels[draft.mode]}</strong>
                </div>
              </div>}
              {draft &&
                draft.mode !== "clip" &&
                draft.brief &&
                draft.brief !== initialBrief && (
                  <details className={s.notes}>
                    <summary>Project notes</summary>
                    {draft.brief}
                  </details>
                )}
              {activity ? <ActivityPanel job={activity} faceless={mode === "faceless"}/> : <div className={s.reply}>
                <Riv />
                <p>{intro}</p>
              </div>}
              {clip && (
                <div className={s.counter + " " + dashboard.attachments}>
                  <ClipCounter
                    pricing={clip.pricing}
                    count={clip.count}
                    change={(count) => update({ ...clip, count })}
                    disabled={!limit}
                  />
                  {needsRates && offline && (
                    <button onClick={() => setRetry((x) => x + 1)}>
                      Retry balance check
                    </button>
                  )}
                </div>
              )}
              {messages.map(({ question, answer, canApply }, i) => (
                <div className={s.turn} key={i}>
                  <div className={s.mine}>{question}</div>
                  <div className={s.reply}>
                    <Riv />
                    <div><p>{answer}</p>
                      {canApply && edit && <button className={s.apply} disabled={edit.brief.includes(answer)}
                        onClick={() => addNote(answer)}>
                        {edit.brief.includes(answer) ? "Added to brief" : "Add to brief"}
                      </button>}
                    </div>
                  </div>
                </div>
              ))}
              {pending && <div className={s.turn}><div className={s.mine}>{pending}</div>
                <div className={s.reply}><Riv /><p>Choosing suggestions…</p></div></div>}
            </div>
            {edit && <div className={s.bottom}>
              <form className={s.compose} onSubmit={e => { e.preventDefault(); void send(input); }}>
                <textarea aria-label="Message Riv" rows={2} maxLength={800} value={input}
                  placeholder="Ask Riv about your edit…"
                  onChange={e => setInput(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      void send(input);
                    }
                  }}/>
                <div className={s.tools}>
                  <div className={s.options}>
                    {input.trim() ? (
                      <button type="button" onClick={() => { addNote(input); setInput(""); }}>
                        <NotebookPen size={14} /> Save as note
                      </button>
                    ) : (
                      <button type="button" disabled={!!pending} onClick={() => send("How should I open this video?")}>
                        <Lightbulb size={14} /> Suggest an opening
                      </button>
                    )}
                    {edit.brief !== initialBrief && <button type="button" title="Undo last note" aria-label="Undo last note" onClick={() => {
                      const previous = notes.current.pop();
                      if (previous !== undefined) update({ ...edit, brief: previous });
                    }}><Undo2 size={15}/><span>Undo last note</span></button>}
                  </div>
                  <button className={s.send} aria-label="Send message" disabled={!!pending || !input.trim()}>
                    <ArrowUp size={19} />
                  </button>
                </div>
              </form>
              <small>Riv uses your brief and recent messages. Only notes you add go to the editor.</small>
            </div>}
          </section>
        </div>
      </div>
      {clip && settings && (
        <PreGenConfigModal
          isOpen
          pricing={clip.pricing}
          count={clip.count}
          changeCount={(count) => update({ ...clip, count })}
          videoUrl={clip.url}
          initialFolder={clip.folder}
          onClose={() => setSettings(false)}
          onRemove={() => update(null)}
          onConfirm={(config) => {
            setSettings(false);
            router.push(clipLaunchUrl(clip.url, config));
          }}
        />
      )}
    </div>
  );
}
