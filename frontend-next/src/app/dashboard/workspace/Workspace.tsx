"use client";

import { apiPath } from "@/lib/apiBase";
import { formatElapsed } from "@/app/edit/studio/Wave";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Captions,
  CircleHelp,
  Clapperboard,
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
  clipSourceUrl,
} from "@/lib/youtube";
import { stageRecording } from "@/lib/editor-flight";
import { fetchCredits } from "@/lib/api";
import {
  BASE_CREDITS_PER_CLIP,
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
  title?: string; thumbnail?: string | null; total: number | null; ready: number;
  step: string; progress: number; elapsed: number; remaining: number | null;
  stopped: boolean; finished: boolean; actions: { label: string; at: number }[];
};

function timing(job: Activity) {
  if (job.finished) return "Rendering is complete. Press play on the phone to watch your clip.";
  if (job.stopped) return job.step;
  const estimate = job.remaining && job.remaining > 0
    ? `About ${Math.ceil(job.remaining / 60)} min left, based on the latest estimate.`
    : "I don’t have a reliable finish time yet.";
  return `${formatElapsed(job.elapsed)} elapsed. ${estimate} ${job.step}`;
}

function ActivityPanel({ job }: { job: Activity }) {
  return <div className={s.activity}>
    <div className={s.request}>
      {job.thumbnail && <Image unoptimized width={48} height={62} src={job.thumbnail.startsWith("/source-thumbnail/") ? apiPath(job.thumbnail) : job.thumbnail} alt=""/>}
      <div><small>{job.title || "Source video"}</small>
      <strong>{job.total ? `Make ${job.total} ${job.total === 1 ? "clip" : "clips"} from this video` : "Make clips from this video"}</strong></div>
    </div>
    <div className={s.report}>
      <div className={s.reportHead}>
        <strong>{job.finished ? "Clips ready" : job.stopped ? "Processing stopped" : "Working on your video"}</strong>
        {job.total && <span>{job.ready} / {job.total} ready</span>}
      </div>
      {!job.stopped && <progress max={100} value={job.progress} aria-label="Job progress"/>}
      {job.actions.map(({label, at}, i) => <div className={s.action} key={i}>
        <time>{formatElapsed(at)}</time>
        <span>{/render|export/i.test(label) ? "Render" : /audio|transcri/i.test(label) ? "Audio" : /select|moment|clip/i.test(label) ? "Cut" : "Video"}</span>
        {label}
      </div>)}
      {(job.finished || job.stopped || job.actions.at(-1)?.label !== job.step) && <p>{job.step}</p>}
      {job.finished && <Link href="/dashboard?tab=projects">Open VOD Vault →</Link>}
    </div>
  </div>;
}

export default function WorkspacePage({ stage, activity }: { stage: ReactNode; activity: Activity | null }) {
  const workspace = useWorkspaceDraft();
  const access = useDashboardEditAccess();
  const { user } = useAuth();
  const draft = stage ? null : workspace?.draft;
  if (!user || !workspace)
    return (
      <div className="grid min-h-dvh place-items-center bg-black">
        <Riv size={64} />
      </div>
    );
  return (
    <Workspace
      key={stage ? "clip" : draft?.mode ?? "empty"}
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
    { question: string; answer: string }[]
  >([]);
  const [settings, setSettings] = useState(false);
  const [retry, setRetry] = useState(0);
  const [offline, setOffline] = useState(false);
  const [initialBrief] = useState(
    draft && draft.mode !== "clip" ? draft.brief : "",
  );
  const notes = useRef<string[]>([]);
  const log = useRef<HTMLDivElement>(null);
  const clip = draft?.mode === "clip" ? draft : null;
  const mode = stage ? "clip" : draft?.mode;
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
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages]);
  const intro = !draft
    ? "Paste a YouTube link here to make clips, or head back to the dashboard to choose another project."
    : clip
      ? "Your video is linked. Choose how many clips you want, then review the time range and captions in Clip settings."
      : mode === "faceless"
        ? "Let’s turn your idea into a short documentary. Tell me what it’s about, or add details to your story below."
        : "What should stand out in your video? Tell me how you want it to feel. I’ll keep your notes together for the editor.";
  function send(value: string) {
    const question = value.trim();
    if (!question) return;
    setInput("");
    const q = question.toLowerCase();
    let answer = "";
    const url = clipSourceUrl(question);
    if (stage) {
      answer = activity && /time|long|left|eta|ready|finish|when|progress|how much/.test(q)
        ? timing(activity)
        : activity?.finished
        ? "Play your video in the phone. Use the arrows to switch clips, or select the title for more options."
        : /cancel|stop/.test(q)
        ? "Use Cancel generation below the preview and review the confirmation. Sending a message here won’t stop a job."
        : /caption|setting|change/.test(q)
          ? "Open Clip settings below the preview to see which changes are still available. Chat messages don’t change your video."
          : "Open your VOD Vault to find finished clips. To start another video, go back to the dashboard.";
    } else if ((!draft || clip) && url) {
      if (!clip)
        return update({
          mode: "clip",
          url,
          count: 1,
          pricing: {
            balance: null,
            rate: BASE_CREDITS_PER_CLIP,
            polish: POLISH_CREDITS_PER_CLIP,
          },
        });
      update({ ...clip, url });
      answer = "I’ve replaced the video. Your clip count is unchanged.";
    } else if (!draft)
      answer = "Send one YouTube link on its own, without any extra words.";
    else if (
      /^(how (many credits\b|much\b)|credits?\??$|cost\??$|price\??$)/.test(q)
    )
      answer = clip
        ? "Your selection costs " +
          clip.count * clip.pricing.rate +
          " credits before optional extras. Check the total in Clip settings before you confirm."
        : "Check the estimate in the editor before starting. Opening the editor doesn’t spend credits.";
    else if (/what happens next|how do i start|help me start/.test(q))
      answer = clip
        ? "Open Clip settings, pick a section of the video and choose your captions. Nothing starts until you confirm."
        : mode === "faceless"
          ? "Start with one sentence about a person or event. In the editor you can choose the look and narration."
          : "Open the editor to review your recording and editing notes before starting.";
    else if (draft.mode === "clip") {
      if (/caption|subtitle/.test(q))
        answer =
          "Open Clip settings and pick a caption style. Short lines with strong contrast are easiest to read on a phone.";
      else if (/range|section|moment|time|minute/.test(q))
        answer =
          "In Clip settings, move the start and end points to the section you want to use.";
      else
        answer =
          "I can explain captions, timing or credits. To change the clip count, use the + and − buttons. Chat notes won’t change your clips.";
    } else if (q === "give me an example")
      answer =
        mode === "faceless"
          ? "Try “How a single missing painting made the Mona Lisa famous.” Start with the mystery, then reveal what happened."
          : "Try “Keep the pauses before the punchlines, cut the long silences and use simple captions.”";
    else if (q === "undo last note") {
      const previous = notes.current.pop();
      if (previous !== undefined) update({ ...draft, brief: previous });
      answer =
        previous === undefined
          ? "There are no new notes to undo."
          : "I removed the last note.";
    } else {
      notes.current.push(draft.brief);
      update({
        ...draft,
        brief: [draft.brief, question].filter(Boolean).join("\n\n"),
      });
      answer =
        "Added to your notes. You can keep going or open the editor to review.";
    }
    setMessages((previous) => [...previous, { question, answer }]);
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
            <section className={s.processing} aria-label="Clip generation">{stage}</section>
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
          <section className={s.chat} aria-label="Chat with Riv">
            <div className={s.identity}>
              <Riv size={38} />
              <h1>Riv</h1>
              <span>Video assistant</span>
            </div>
            <div className={s.thread} ref={log} role="log" aria-live="polite">
              {draft && (
                <div className={s.mine}>
                  {draft.mode === "clip"
                    ? "Make clips from this video"
                    : initialBrief ||
                      draft.file?.name ||
                      draft.url ||
                      labels[draft.mode]}
                </div>
              )}
              {draft &&
                draft.mode !== "clip" &&
                draft.brief &&
                draft.brief !== initialBrief && (
                  <details className={s.notes}>
                    <summary>Project notes</summary>
                    {draft.brief}
                  </details>
                )}
              {activity ? <ActivityPanel job={activity}/> : <div className={s.reply}>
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
              {messages.map(({ question, answer }, i) => (
                <div className={s.turn} key={i}>
                  <div className={s.mine}>{question}</div>
                  <div className={s.reply}>
                    <Riv />
                    <p>{answer}</p>
                  </div>
                </div>
              ))}
            </div>
            <div className={s.bottom}>
              {draft && (
                <div className={s.options}>
                  <button onClick={() => send("What happens next?")}>
                    <CircleHelp size={14} />
                    What happens next?
                  </button>
                  {clip ? (
                    <button onClick={() => send("How do I add captions?")}>
                      <Captions size={15} />
                      Caption tips
                    </button>
                  ) : (
                    <button onClick={() => send("Give me an example")}>
                      Give me an example
                    </button>
                  )}
                  {!clip &&
                    draft.mode !== "clip" &&
                    draft.brief !== initialBrief && (
                      <button onClick={() => send("Undo last note")}>
                        Undo last note
                      </button>
                    )}
                </div>
              )}
              <form
                className={s.compose}
                onSubmit={(e) => {
                  e.preventDefault();
                  send(input);
                }}
              >
                <textarea
                  aria-label="Message Riv"
                  rows={2}
                  maxLength={2000}
                  value={input}
                  placeholder={
                    stage ? "Ask Riv about your clips…" : !draft
                      ? "Paste a YouTube link…"
                      : clip
                        ? "Ask Riv about your clips…"
                        : "Add a note for your video…"
                  }
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      send(input);
                    }
                  }}
                />
                <button aria-label="Send message" disabled={!input.trim()}>
                  <ArrowUp size={19} />
                </button>
              </form>
              <small>
                {stage ? "Chat is for guidance only." : clip
                  ? "Chat is for guidance only. Clip settings control your video."
                  : "Drafts stay in this tab until you refresh."}
              </small>
            </div>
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
