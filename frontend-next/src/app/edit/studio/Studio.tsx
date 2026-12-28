"use client";
import { useState, useRef, useEffect } from "react";
import {
  ArrowLeft,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  Download,
  Film,
  Pause,
  Play,
  Plus,
  Redo2,
  Scissors,
  Sparkles,
  Trash2,
  Undo2,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  duration,
  lengthOf,
  locate,
  paint,
  revise,
  type Shot,
  type Change,
} from "./cut";
import { local, type Draft } from "./storage";
import { directCommand, tighten } from "./cut";
import { cameraMoves, type CameraMove } from "./direction";
import { effects, type Effect } from "./motion";
import { scriptCuts } from "./faceless";
import { closeStage, loadStage, physical } from "./stage";
import { mixNarration, type Mix } from "./sound";
import FilmMaker from "./FilmMaker";
import { Feedback } from "./Feedback";
import { TastePanel } from "./TastePanel";
import { detect, inspectQuality, type Sample } from "./inspect";
import { preference, vote, type Taste } from "./taste";
import { storyboard } from "./cut";
import css from "./studio.module.css";
const clock = (t: number) =>
  Math.floor(t / 60) +
  ":" +
  String(Math.floor(t % 60)).padStart(2, "0") +
  "." +
  (Math.floor(t * 10) % 10);
const message = (err: unknown) =>
  err instanceof Error ? err.message : "Unable to complete the edit.";
export default function Studio({
  owner,
  tester = false,
  initial,
  brief = "",
  startWithPrompt = false,
  startFaceless = false,
  exit,
}: {
  owner: string;
  tester?: boolean;
  initial?: File;
  brief?: string;
  startWithPrompt?: boolean;
  startFaceless?: boolean;
  exit: () => void;
}) {
  const [projects, setProjects] = useState<Draft[]>([]);
  const [current, setCurrent] = useState<{ draft: Draft; file: File } | null>(
    null,
  );
  const [opening, setOpening] = useState(!!initial);
  const [making, setMaking] = useState(tester && startFaceless);
  const [warning, warn] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const once = useRef(false);
  useEffect(() => () => closeStage(), []);
  async function add(file: File) {
    try {
      if (file.size > 268435456) throw Error("Choose a file under 256 MiB.");
      const video = document.createElement("video");
      video.preload = "metadata";
      const url = URL.createObjectURL(file);
      try {
        await new Promise<void>((ok, no) => {
          video.onloadedmetadata = () => ok();
          video.onerror = () =>
            no(Error("Unsupported video. Try an H.264 MP4."));
          video.src = url;
        });
      } finally {
        URL.revokeObjectURL(url);
      }
      if (
        !video.videoWidth ||
        !(video.duration >= 0.1 && video.duration <= 300)
      )
        throw Error("Choose a playable video up to 5 minutes.");
      const draft: Draft = {
        id: crypto.randomUUID(),
        name: file.name,
        version: 0,
        brief: file === initial ? brief : "",
        messages: [],
        history: [
          [{ start: 0, end: video.duration, zoom: 1, muted: false, title: "" }],
        ],
      };
      await local(owner, "readwrite", (s) => {
        s.put(file, draft.id);
        return s.put(draft, "draft:" + draft.id);
      });
      setProjects((p) => [draft, ...p]);
      setCurrent({ draft, file });
      setMaking(false);
      warn("");
    } catch (err) {
      warn(message(err));
    }
  }
  async function finishFaceless(draft: Draft, file: File) {
    await local(owner, "readwrite", (s) => {
      s.put(file, draft.id);
      return s.put(draft, "draft:" + draft.id);
    });
    setProjects((p) => [draft, ...p]);
    setCurrent({ draft, file });
    setMaking(false);
    warn("");
  }
  useEffect(() => {
    if (once.current) return;
    once.current = true;
    void local<Draft[]>(owner, "readonly", (s) =>
      s.getAll(IDBKeyRange.bound("draft:", "draft;")),
    )
      .then((list) => {
        setProjects(list);
        if (initial) void add(initial).finally(() => setOpening(false));
      })
      .catch(() => {
        setOpening(false);
        warn("Enable browser storage to edit projects.");
      });
    // A recording opens once per mounted workspace.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  async function open(draft: Draft) {
    try {
      const file = await local<File>(owner, "readonly", (s) => s.get(draft.id));
      if (!file) throw Error("Recording is missing.");
      setCurrent({ draft, file });
      setMaking(false);
      warn("");
    } catch (err) {
      warn(message(err));
    }
  }
  async function forget(draft: Draft) {
    if (!confirm("Delete this local project and its edit history?")) return;
    try {
      await local(owner, "readwrite", (s) => {
        s.delete(draft.id);
        return s.delete("draft:" + draft.id);
      });
      if (current?.draft.id === draft.id) setCurrent(null);
      setProjects((p) => p.filter((d) => d.id !== draft.id));
    } catch (err) {
      warn(message(err));
    }
  }
  function save(draft: Draft) {
    setCurrent((v) => (v && v.draft.id === draft.id ? { ...v, draft } : v));
    setProjects((p) => p.map((d) => (d.id === draft.id ? draft : d)));
    void local(owner, "readwrite", (s) =>
      s.put(draft, "draft:" + draft.id),
    ).catch(() => warn("Changes could not be saved. Check device storage."));
  }
  return (
    <div className={css.shell}>
      <nav>
        <button onClick={exit}>
          <ArrowLeft /> RelatiV Edit
        </button>
        <span>Studio</span>
      </nav>
      <aside>
        <button
          disabled={opening}
          className={css.primary}
          onClick={() => picker.current?.click()}
        >
          <Plus /> Import video
        </button>
        {tester && (
          <button
            disabled={opening}
            data-active={making}
            className={css.secondary}
            onClick={() => {
              warn("");
              setMaking(true);
            }}
          >
            <Clapperboard /> Create Faceless
          </button>
        )}
        <input
          ref={picker}
          type="file"
          hidden
          accept="video/*"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void add(f);
            e.target.value = "";
          }}
        />
        <h3>On this device</h3>
        {projects.map((d) => (
          <div
            key={d.id}
            className={css.item}
            data-active={!making && current?.draft.id === d.id}
          >
            <button disabled={opening} onClick={() => open(d)}>
              <Film />
              <span>{d.name}</span>
            </button>
            <button aria-label={"Delete " + d.name} onClick={() => forget(d)}>
              <Trash2 />
            </button>
          </div>
        ))}
        {warning && <p role="alert">{warning}</p>}
      </aside>
      {opening ? (
        <main className={css.empty} role="status">
          Opening your recording…
        </main>
      ) : making ? (
        <FilmMaker
          owner={owner}
          initial={current ? "" : brief}
          back={() => setMaking(false)}
          finish={finishFaceless}
        />
      ) : current ? (
        <Editor
          tester={tester}
          autoSend={tester && startWithPrompt && current.file === initial}
          owner={owner}
          key={current.draft.id}
          {...current}
          save={save}
        />
      ) : (
        <main className={css.empty}>
          <Film size={40} />
          <h1>Start with a recording</h1>
          <p>Open a saved cut or import up to 5 minutes · 256 MiB</p>
          {!tester && (
            <p>
              Drafts stay in this browser. Export an MP4 before clearing site
              data.
            </p>
          )}
          <div className={css.emptyActions}>
            <button
              className={css.primary}
              onClick={() => picker.current?.click()}
            >
              Choose video
            </button>
            {tester && (
              <button
                className={css.secondary}
                onClick={() => {
                  warn("");
                  setMaking(true);
                }}
              >
                Create a Faceless video
              </button>
            )}
          </div>
        </main>
      )}
    </div>
  );
}
function Editor({
  tester,
  autoSend,
  owner,
  draft,
  file,
  save,
}: {
  owner: string;
  tester: boolean;
  autoSend: boolean;
  draft: Draft;
  file: File;
  save: (d: Draft) => void;
}) {
  const { history, version, messages } = draft;
  const [error, fail] = useState("");
  const [tier, setTier] = useState("go");
  const [ready, setReady] = useState(false);
  const [taste, setTaste] = useState<Taste>({ note: "", votes: {} });
  const useTaste = taste.enabled !== false;
  const projectType = draft.projectType ?? "general";
  const [audit, setAudit] = useState<{
    scene?: Shot;
    frames: Sample[];
    quality: string[];
    version: number;
  } | null>(null);
  const [share, setShare] = useState(false);
  const [resultNote, note] = useState("");
  const [pendingEffect, record] = useState<Effect | null>(null);
  useEffect(() => {
    let active = true;
    void local<Taste | undefined>(owner, "readonly", (s) => s.get("taste"))
      .then((t) => {
        if (active && t) {
          setTaste(t);
        }
      })
      .catch(() => fail("Cannot load taste preferences."))
      .finally(() => {
        if (active) setReady(true);
      });
    return () => {
      active = false;
    };
  }, [owner]);
  function updateTaste(next: Taste) {
    setTaste(next);
    void local(owner, "readwrite", (s) => s.put(next, "taste")).catch(() =>
      fail("Taste could not be saved."),
    );
  }
  const [summary, describe] = useState("");
  const [proposal, setProposal] = useState<Shot[] | null>(null);
  const [preview, toggle] = useState(false);
  const base = history[version],
    shots = proposal && preview ? proposal : base;
  const [mixed, setMixed] = useState<{
    source: Shot[];
    mix: Mix;
    audio: File;
  } | null>(null);
  const mix = draft.narration ? draft.mix : undefined;
  const audioFile =
    mix && (mix.music || mix.effects)
      ? mixed?.source === shots && mixed.mix === mix
        ? mixed.audio
        : null
      : file;
  useEffect(() => {
    if (!mix || (!mix.music && !mix.effects)) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      void mixNarration(file, shots, mix, ctrl.signal)
        .then((audio) => {
          if (!ctrl.signal.aborted) setMixed({ source: shots, mix, audio });
        })
        .catch(() => {
          if (!ctrl.signal.aborted) {
            setMixed({ source: shots, mix, audio: file });
            fail("Sound mix unavailable. Using voice only.");
          }
        });
    }, 100);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [file, mix, shots]);
  const [time, setTime] = useState(0),
    [playing, play] = useState(false);
  const [prompt, ask] = useState(autoSend ? draft.brief.trim() : ""),
    [thinking, wait] = useState(false);
  const [progress, report] = useState<number | null>(null);
  const [pendingTitle, setPendingTitle] = useState<{
    shot: Shot;
    value: string;
  } | null>(null);
  const [mediaDuration, setMediaDuration] = useState(0);
  const [audioOnly, setAudioOnly] = useState(() =>
    file.type.startsWith("audio/"),
  );
  const [stageFailed, setStageFailed] = useState(false);
  const [stageReady, setStageReady] = useState(false);
  const [thumbs, frames] = useState<string[]>([]);
  const canvas = useRef<HTMLCanvasElement>(null),
    player = useRef<HTMLVideoElement>(null);
  const controller = useRef<AbortController | null>(null);
  const feed = useRef<HTMLDivElement>(null);
  const total = duration(shots),
    { i, source, offset } = locate(shots, time),
    shot = shots[i];
  const needsStage =
    shots.some((s) => physical.includes(s.effect ?? "")) ||
    draft.skill === "Faceless" ||
    !!draft.narration;
  useEffect(() => {
    if (stageReady || stageFailed || !needsStage) return;
    let active = true;
    void loadStage()
      .then(() => {
        if (active) setStageReady(true);
      })
      .catch(() => {
        if (active) setStageFailed(true);
      });
    return () => {
      active = false;
    };
  }, [stageReady, needsStage, stageFailed]);
  const title = pendingTitle?.shot === shot ? pendingTitle.value : "";
  const samples =
    audit?.scene === shot && audit.version === version ? audit.frames : null;
  async function findCuts() {
    play(false);
    wait(true);
    fail("");
    setShare(false);
    const ctrl = (controller.current = new AbortController());
    try {
      const pieces = await detect(file, shot, ctrl.signal);
      if (ctrl.signal.aborted) return;
      if (pieces.length + base.length > 101)
        throw Error("Too many cuts. Select a shorter section.");
      if (pieces.length === 1) {
        note("No distinct visual cuts detected in scene " + (i + 1) + ".");
        return;
      }
      describe(
        "Split scene " +
          (i + 1) +
          " at " +
          (pieces.length - 1) +
          " visual changes (quarter-second precision).",
      );
      setProposal([...base.slice(0, i), ...pieces, ...base.slice(i + 1)]);
    } catch (e) {
      fail(message(e));
    } finally {
      wait(false);
    }
  }
  async function analyze() {
    play(false);
    wait(true);
    fail("");
    setShare(false);
    const ctrl = (controller.current = new AbortController());
    try {
      if (physical.includes(shot.effect ?? "")) await loadStage();
      if (ctrl.signal.aborted) return;
      const { frames, quality } = await inspectQuality(
        audioFile ?? file,
        [shot],
        ctrl.signal,
      );
      setAudit({ scene: shot, frames, quality, version });
    } catch (e) {
      fail(message(e));
    } finally {
      wait(false);
    }
  }
  const locked =
    thinking || !!proposal || progress !== null || (autoSend && !ready);
  useEffect(() => {
    if (!audioFile) return;
    const v = player.current!,
      url = URL.createObjectURL(audioFile),
      isAudioFile = file.type.startsWith("audio/");
    v.onerror = () =>
      fail(
        isAudioFile
          ? "Playback failed. Could not decode this audio."
          : "Playback failed. Try an H.264 MP4.",
      );
    v.src = url;
    const sample = document.createElement("video"),
      tile = document.createElement("canvas");
    tile.width = 96;
    tile.height = 54;
    const list: string[] = [];
    sample.muted = true;
    sample.onloadedmetadata = () => {
      if (Number.isFinite(sample.duration) && sample.duration > 0)
        setMediaDuration(sample.duration);
      if (isAudioFile || !sample.videoWidth) {
        setAudioOnly(true);
        sample.removeAttribute("src");
        return;
      }
      sample.currentTime = sample.duration / 24;
    };
    sample.onseeked = () => {
      tile.getContext("2d")!.drawImage(sample, 0, 0, 96, 54);
      list.push(tile.toDataURL("image/jpeg", 0.65));
      if (list.length < 12)
        sample.currentTime = (sample.duration * (list.length + 0.5)) / 12;
      else frames(list);
    };
    sample.src = url;
    return () => {
      v.pause();
      v.removeAttribute("src");
      sample.onloadedmetadata = null;
      sample.onseeked = null;
      sample.removeAttribute("src");
      URL.revokeObjectURL(url);
    };
  }, [file, audioFile]);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    if (!(audioOnly || file.type.startsWith("audio/")) || !(mediaDuration > 0))
      return;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const tile = document.createElement("canvas");
      tile.width = 54;
      tile.height = 96;
      const ctx = tile.getContext("2d");
      if (!ctx) return;
      const list: string[] = [];
      for (const tileShot of shots) {
        const tileTime = (tileShot.start + tileShot.end) / 2;
        ctx.fillStyle = "#070809";
        ctx.fillRect(0, 0, tile.width, tile.height);
        paint(tile, tile, tileShot, tileTime);
        list.push(tile.toDataURL("image/jpeg", 0.65));
      }
      frames(list);
    });
    return () => {
      active = false;
    };
  }, [audioOnly, file, mediaDuration, shots, total, stageReady]);
  useEffect(() => {
    if (feed.current) feed.current.scrollTop = feed.current.scrollHeight;
  }, [messages, thinking, audit]);
  useEffect(() => {
    const v = player.current!,
      c = canvas.current!;
    const w = v.videoWidth || 1080,
      h = v.videoHeight || 1920;
    if (c.width !== w) c.width = w;
    if (c.height !== h) c.height = h;
    function draw() {
      if (v.readyState >= 2) {
        if (!v.videoWidth) {
          const ctx = c.getContext("2d");
          if (ctx) {
            ctx.fillStyle = "#070809";
            ctx.fillRect(0, 0, c.width, c.height);
          }
        }
        paint(c, v, shot, v.currentTime);
      }
    }
    v.onloadeddata = () => {
      const nextW = v.videoWidth || 1080,
        nextH = v.videoHeight || 1920;
      if (c.width !== nextW) c.width = nextW;
      if (c.height !== nextH) c.height = nextH;
      if (!playing && Math.abs(v.currentTime - source) > 0.001)
        v.currentTime = source;
      draw();
    };
    v.onseeked = draw;
    v.muted = shot.muted;
    if (!playing) {
      if (Math.abs(v.currentTime - source) > 0.001) v.currentTime = source;
      draw();
    }
    return () => {
      v.onloadeddata = null;
      v.onseeked = null;
    };
  }, [shot, source, playing, stageReady, audioFile]);
  const startAt = useRef(0);
  function seek(t: number) {
    play(false);
    setShare(false);
    setTime(Math.max(0, Math.min(t, total)));
  }
  function playback() {
    if (playing) {
      play(false);
      return;
    }
    startAt.current = time >= total - 0.01 ? 0 : time;
    play(true);
  }
  useEffect(() => {
    if (!playing) return;
    const v = player.current!,
      c = canvas.current!;
    let raf = 0,
      stopped = false;
    function start(t: number) {
      const pos = locate(shots, t),
        s = shots[pos.i];
      v.currentTime = pos.source;
      v.muted = s.muted;
      void v
        .play()
        .then(() => {
          if (!stopped) raf = requestAnimationFrame(tick);
        })
        .catch(() => {
          if (!stopped) {
            play(false);
            fail("Could not play this recording.");
          }
        });
      function tick() {
        if (stopped) return;
        if (v.ended || v.currentTime >= s.end) {
          const next = pos.offset + lengthOf(s);
          if (pos.i === shots.length - 1) {
            setTime(total);
            play(false);
            return;
          }
          start(next + 0.000001);
          return;
        }
        if (!v.seeking && v.readyState >= 2) {
          if (!v.videoWidth) {
            const ctx = c.getContext("2d");
            if (ctx) {
              ctx.fillStyle = "#070809";
              ctx.fillRect(0, 0, c.width, c.height);
            }
          }
          paint(c, v, s, v.currentTime);
          setTime(pos.offset + Math.max(0, v.currentTime - s.start));
        }
        raf = requestAnimationFrame(tick);
      }
    }
    start(startAt.current);
    return () => {
      stopped = true;
      cancelAnimationFrame(raf);
      v.pause();
    };
  }, [playing, shots, total]);
  function reset() {
    play(false);
    toggle(false);
    setProposal(null);
    record(null);
    setShare(false);
    note("");
    fail("");
    setPendingTitle(null);
  }
  function commit(next: Shot[]) {
    if (useTaste && pendingEffect)
      updateTaste(vote(taste, pendingEffect, 1, projectType, "proposal"));
    reset();
    const steps = [...history.slice(0, version + 1), next].slice(-40);
    const fromScript = writing && proposal === next;
    if (fromScript) {
      setScript("");
      writeScript(false);
    }
    save({
      ...draft,
      ...(fromScript ? { skill: "Faceless" } : {}),
      history: steps,
      version: steps.length - 1,
    });
    setTime(Math.min(offset, duration(next) - 0.01));
  }
  function change(patch: Change) {
    try {
      const next = revise(base, i, patch);
      if (useTaste && patch.effect && patch.effect !== shot.effect) {
        let t = taste;
        if (shot.effect && shot.effect !== "none")
          t = vote(t, shot.effect, -1, projectType);
        if (patch.effect !== "none") t = vote(t, patch.effect, 1, projectType);
        updateTaste(t);
      }
      commit(next);
    } catch (e) {
      fail(message(e));
    }
  }
  function jump(v: number) {
    reset();
    setTime(0);
    save({ ...draft, version: v });
  }
  function move(delta: number) {
    const next = base.slice();
    next.splice(i, 1);
    next.splice(i + delta, 0, shot);
    commit(next);
    setTime(duration(next.slice(0, i + delta)));
  }
  const [writing, writeScript] = useState(false);
  const [script, setScript] = useState("");
  async function illustrateScript() {
    if (locked || !script.trim()) return;
    play(false);
    wait(true);
    fail("");
    const ctrl = (controller.current = new AbortController());
    try {
      const res =
        tester && useTaste
          ? await fetch("/api/edit/reviews", {
              cache: "no-store",
              signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(5000)]),
            }).catch(() => null)
          : null;
      const rows = res?.ok ? await res.json() : [];
      if (ctrl.signal.aborted) return;
      const next = scriptCuts(base, i, script, rows, taste, projectType);
      describe(
        "Faceless · " +
          (next.length - base.length + 1) +
          " shots. Replaces this scene’s picture with illustrations and your text. Keeps the existing audio." +
          (tester && useTaste && !res?.ok
            ? " Account feedback unavailable."
            : ""),
      );
      setProposal(next);
    } catch (e) {
      if (!ctrl.signal.aborted) fail(message(e));
    } finally {
      wait(false);
    }
  }
  async function roughCut() {
    if (locked) return;
    play(false);
    wait(true);
    fail("");
    const ctrl = (controller.current = new AbortController());
    try {
      const buffer = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(
        await file.arrayBuffer(),
      );
      if (ctrl.signal.aborted) return;
      const next = tighten(
        base,
        i,
        buffer.getChannelData(0),
        buffer.sampleRate,
      );
      const note = next
        ? "Scene " +
          (i + 1) +
          " · Remove " +
          (total - duration(next)).toFixed(1) +
          "s of quiet audio."
        : "No long pauses found in scene " + (i + 1) + ".";
      if (next) {
        describe(note);
        setProposal(next);
      }
      save({
        ...draft,
        messages: [...messages, "You · Tighten pauses", note].slice(-60),
      });
    } catch (err) {
      fail(
        err instanceof Error &&
          err.message === "Split the scene into smaller sections first."
          ? "This edit exceeds 100 scenes. Tighten a shorter section."
          : "Could not analyze this audio. Try a recording with a supported audio track.",
      );
    } finally {
      wait(false);
    }
  }
  const sent = useRef(false);
  useEffect(() => {
    if (!autoSend || !ready || sent.current) return;
    sent.current = true;
    void send();
    // One explicit composer submission per new recording, after preferences load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoSend, ready]);
  async function send() {
    if (writing) return illustrateScript();
    if (!prompt.trim() || locked) return;
    play(false);
    wait(true);
    fail("");
    const text = prompt.trim();
    if (
      /^(remove|trim|tighten|cut)( the)?( long)? (pauses|silence)[.!]?$/i.test(
        text,
      )
    ) {
      ask("");
      await roughCut();
      return;
    }
    const ctrl = (controller.current = new AbortController());
    setShare(false);
    try {
      const direct = directCommand(text, source - shot.start);
      const result = direct
        ? {
            change: direct,
            reply:
              "Review this change to scene " + (i + 1) + " before applying it.",
          }
        : await (async () => {
            if (!tester)
              throw Error(
                "Try a local command such as “Mute”, “Trim first 1s”, “Zoom to 125%” or “Split here”.",
              );
            const response = await fetch("/api/edit/director", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              signal: ctrl.signal,
              body: JSON.stringify({
                prompt: text,
                learn: useTaste,
                projectType,
                skill:
                  draft.skill ||
                  (/faceless/i.test(text + " " + draft.brief)
                    ? "Faceless"
                    : ""),
                tier,
                frames: share && samples ? samples.map((s) => s.image) : [],
                scene: shot,
                playhead: source - shot.start,
                context: JSON.stringify({
                  brief: draft.brief.slice(0, 1200),
                  preferences: useTaste ? preference(taste, projectType) : "",
                  projectType,
                  sampledSeconds: samples?.map((s) => s.time),
                  quality: samples ? audit!.quality : [],
                  previousScene: base[i - 1],
                  nextScene: base[i + 1],
                  sceneNumber: i + 1,
                  count: base.length,
                  duration: total,
                  previous: messages.slice(-4),
                }).slice(0, 6000),
              }),
            });
            const result = await response.json().catch(() => null);
            if (!response.ok || typeof result?.reply !== "string")
              throw Error(
                result?.error ||
                  "Riv couldn’t reply. Your direction is still here. Try again.",
              );
            return result;
          })();
      if (result.reviewUnavailable)
        note("Account feedback unavailable. Riv used this project’s context.");
      else if (result.reviewCount)
        note(
          "Riv received " +
            result.reviewCount +
            " relevant review" +
            (result.reviewCount === 1 ? "" : "s") +
            " from your account.",
        );
      if (result.beats) {
        const next = storyboard(base, i, result.beats);
        describe(
          result.beats
            .map((b: { at: number; effect: string }) => b.at + "s " + b.effect)
            .join(" · "),
        );
        setProposal(next);
      } else if (result.change && Object.keys(result.change).length) {
        const next = revise(base, i, result.change);
        if (JSON.stringify(next) !== JSON.stringify(base)) {
          describe(
            "Scene " +
              (i + 1) +
              " · " +
              Object.entries(result.change)
                .map(([k, v]) => k + " " + String(v))
                .join(" · "),
          );
          if (result.change.effect) record(result.change.effect);
          setProposal(next);
        }
      }
      if (!ctrl.signal.aborted) {
        save({
          ...draft,
          messages: [...messages, "You · " + text, result.reply].slice(-60),
        });
        ask("");
        setShare(false);
      }
    } catch (e) {
      fail(message(e));
    } finally {
      wait(false);
    }
  }
  async function download() {
    if (!audioFile) return;
    play(false);
    report(0);
    fail("");
    const ctrl = (controller.current = new AbortController());
    try {
      if (base.some((s) => physical.includes(s.effect ?? "")))
        await loadStage();
      if (ctrl.signal.aborted) return;
      const { encode } = await import("./encode");
      const blob = await encode(audioFile, base, report, ctrl.signal);
      if (ctrl.signal.aborted) return;
      try {
        const { quality } = await inspectQuality(blob, base, ctrl.signal, true);
        note("Export review · " + quality.join(" "));
      } catch {
        note("Could not verify the encoded frames. Review your download.");
      }
      if (ctrl.signal.aborted) return;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download =
        file.name.replace(/\.[^.]+$/, "") + "-v" + (version + 1) + ".mp4";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) {
      if (!ctrl.signal.aborted) fail(message(e));
    } finally {
      report(null);
    }
  }
  return (
    <>
      <main className={css.edit}>
        <header>
          <strong>{draft.name}</strong>
          <span>v{version + 1}</span>
          {tester && (
            <Feedback
              learning={useTaste}
              sourceSkill={writing ? "Faceless" : (draft.skill ?? "")}
              busy={thinking || progress !== null || !ready}
              pause={() => play(false)}
              moment={{
                time,
                source,
                scene: i + 1,
                version: version + 1,
                preview,
                projectType,
                tier,
                effect: shot.effect ?? "none",
              }}
              entries={draft.reviews ?? []}
              onSkill={(skill) => save({ ...draft, skill })}
              update={(reviews, skill = draft.skill) =>
                save({ ...draft, reviews, skill })
              }
            />
          )}
          <button
            aria-label="Undo"
            disabled={locked || !version}
            onClick={() => jump(version - 1)}
          >
            <Undo2 />
          </button>
          <button
            aria-label="Redo"
            disabled={locked || version === history.length - 1}
            onClick={() => jump(version + 1)}
          >
            <Redo2 />
          </button>
          {progress === null ? (
            <button
              className={css.primary}
              disabled={locked || !audioFile}
              onClick={download}
            >
              <Download />
              Export MP4
            </button>
          ) : (
            <button onClick={() => controller.current?.abort()}>
              Cancel · {progress}%
            </button>
          )}
        </header>
        <div className={css.stage}>
          <video hidden ref={player} playsInline preload="auto" />
          <canvas ref={canvas} aria-label="Edited video preview" />
          {preview && <b>Previewing changes</b>}
        </div>
        <div className={css.row}>
          <button
            disabled={!audioFile || progress !== null}
            onClick={playback}
            aria-label={playing ? "Pause" : "Play"}
          >
            {playing ? <Pause /> : <Play />}
          </button>
          <time>
            {!audioFile ? "Mixing… " : null}
            {clock(time)} / {clock(total)}
          </time>
          <input
            aria-label="Seek timeline"
            type="range"
            min={0}
            max={total}
            step=".01"
            value={time}
            onChange={(e) => seek(+e.target.value)}
          />
          <button
            disabled={locked}
            onClick={() => change({ splitAt: source - shot.start })}
          >
            <Scissors /> Split
          </button>
        </div>
        <div className={css.tracks}>
          <div className={css.film}>
            {shots.map((s, n) => (
              <button
                key={n}
                aria-label={"Select scene " + (n + 1)}
                data-active={n === i}
                style={{ flex: lengthOf(s) }}
                onClick={() => seek(duration(shots.slice(0, n)))}
              >
                {Array.from(
                  {
                    length: Math.max(1, Math.round((lengthOf(s) / total) * 12)),
                  },
                  (_, j) => (
                    <span
                      key={j}
                      style={{
                        backgroundImage:
                          "url(" +
                          (thumbs[
                            audioOnly
                              ? n
                              : Math.floor(
                                  (12 * (s.start + (j * total) / 12)) /
                                    mediaDuration,
                                )
                          ] ?? "") +
                          ")",
                      }}
                    />
                  ),
                )}
                <b>{n + 1}</b>
              </button>
            ))}
          </div>
          {(["title", "muted"] as const).map((k) => (
            <div key={k} className={css.track}>
              {shots.map((s, n) => (
                <button
                  key={n}
                  style={{ flex: lengthOf(s) }}
                  onClick={() => seek(duration(shots.slice(0, n)))}
                >
                  {k === "title"
                    ? s.title || "Title"
                    : s.muted
                      ? "Muted"
                      : "Source audio"}
                </button>
              ))}
            </div>
          ))}
          <i style={{ left: (time / total) * 100 + "%" }} />
        </div>
        <fieldset disabled={locked} className={css.controls}>
          <span>Scene {i + 1}</span>
          <select
            aria-label="Motion graphics"
            value={shot.effect ?? "none"}
            onChange={(e) => {
              const effect = e.target.value as Effect;
              change({
                effect,
                ...(physical.includes(effect) && !shot.camera
                  ? { camera: "push" }
                  : {}),
                ...(["kinetic", "cinematic", "editorial", "spotlight"].includes(
                  effect,
                ) && title
                  ? { title }
                  : {}),
              });
            }}
          >
            {Object.entries(effects).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {physical.includes(shot.effect ?? "") && (
            <select
              aria-label="Camera"
              value={shot.camera ?? ""}
              onChange={(e) => change({ camera: e.target.value as CameraMove })}
            >
              {!shot.camera && (
                <option value="" disabled>
                  Camera
                </option>
              )}
              {cameraMoves.map((move) => (
                <option key={move} value={move}>
                  {move}
                </option>
              ))}
            </select>
          )}
          <button
            aria-label="Move earlier"
            disabled={!i}
            onClick={() => move(-1)}
          >
            <ChevronLeft />
          </button>
          <button
            aria-label="Move later"
            disabled={i === base.length - 1}
            onClick={() => move(1)}
          >
            <ChevronRight />
          </button>
          <button onClick={() => change({ trimStart: source - shot.start })}>
            Trim left
          </button>
          <button onClick={() => change({ trimEnd: shot.end - source })}>
            Trim right
          </button>
          <button
            aria-label={shot.muted ? "Unmute scene" : "Mute scene"}
            onClick={() => change({ muted: !shot.muted })}
          >
            {shot.muted ? <VolumeX /> : <Volume2 />}
          </button>
          <button
            disabled={base.length === 1}
            aria-label="Delete scene"
            onClick={() => change({ remove: true })}
          >
            <Trash2 />
          </button>
          <select
            aria-label="Zoom"
            value={shot.zoom}
            onChange={(e) => change({ zoom: +e.target.value })}
          >
            {Array.from(new Set([1, 1.1, 1.25, 1.5, 2, shot.zoom])).map((z) => (
              <option key={z} value={z}>
                {z}×
              </option>
            ))}
          </select>
          <input
            aria-label="Title"
            maxLength={80}
            placeholder={shot.title || "Scene title"}
            value={title}
            onChange={(e) => setPendingTitle({ shot, value: e.target.value })}
          />
          <button
            disabled={!title && !shot.title}
            onClick={() => change({ title })}
          >
            {title ? "Set title" : "Clear title"}
          </button>
          {shot.reason && (
            <p className={css.reason}>
              <b>Shot note</b> {shot.reason}
            </p>
          )}
        </fieldset>
        {stageFailed && (
          <button onClick={() => setStageFailed(false)}>
            3D loading failed · Retry
          </button>
        )}
        {resultNote && (
          <p role="status" className={css.note}>
            {resultNote}
          </p>
        )}
        {error && <p role="alert">{error}</p>}
      </main>
      <section className={css.chat}>
        <header>
          <Sparkles />
          {tester ? (
            <select
              aria-label="Riv model"
              value={tier}
              disabled={locked}
              onChange={(e) => setTier(e.target.value)}
            >
              <option value="go">Riv GO</option>
              <option value="pro">Riv Pro · Opus 5.6</option>
            </select>
          ) : (
            <strong>Local commands</strong>
          )}{" "}
          Scene {i + 1} · {clock(time)}
        </header>
        <div ref={feed} className={css.feed}>
          <TastePanel
            taste={taste}
            updateTaste={updateTaste}
            brief={draft.brief}
            onBrief={(brief) => save({ ...draft, brief })}
            type={projectType}
            onType={(projectType) => save({ ...draft, projectType })}
            locked={locked}
            reviewSkill={draft.skill ?? ""}
            setReviewSkill={
              tester ? (skill) => save({ ...draft, skill }) : undefined
            }
          />
          {draft.narration && (
            <fieldset className={css.mix} disabled={locked}>
              <legend>Sound design</legend>
              {(["music", "effects"] as const).map((k) => (
                <label key={k}>
                  {k === "music" ? "Music" : "Effects"}
                  <input
                    type="range"
                    aria-label={k === "music" ? "Music level" : "Effects level"}
                    min={0}
                    max={100}
                    value={mix?.[k] ?? 0}
                    onChange={(e) => {
                      play(false);
                      save({
                        ...draft,
                        mix: {
                          music: mix?.music ?? 0,
                          effects: mix?.effects ?? 0,
                          [k]: Number(e.target.value),
                        },
                      });
                    }}
                  />
                  <output>{mix?.[k] ?? 0}%</output>
                </label>
              ))}
              <button
                onClick={() => {
                  play(false);
                  save({ ...draft, mix: { music: 0, effects: 0 } });
                }}
              >
                Voice only
              </button>
            </fieldset>
          )}
          {draft.narration && (
            <section
              className={css.directorCard}
              aria-label="Faceless narration summary"
            >
              <div className={css.directorMeta}>
                <span className={css.directorBadge}>
                  {draft.narration.provider}
                </span>
                <span className={css.directorTag}>
                  {draft.narration.aligned
                    ? "Word-aligned captions"
                    : "Estimated caption timing"}
                </span>
              </div>
              <p>
                <b>Story</b> {draft.narration.story}
              </p>
              <p>
                <b>Art direction</b> {draft.narration.look}
              </p>
              <p>
                <b>Initial critic review</b> {draft.narration.critic}
              </p>
              {draft.narration.issues.length > 0 && (
                <ul className={css.directorIssues}>
                  {draft.narration.issues.map((issue, idx) => (
                    <li key={idx}>{issue}</li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {tester ? (
            <p>
              Chat sends text, scene settings, automated checks and enabled
              preferences. Audio stays on this device. Frames are shared only
              when attached.
            </p>
          ) : (
            <p>
              Try “Split here”, “Zoom to 125%” or “Trim last 1s”. Use Faceless
              shots to illustrate a script over your audio. Edits stay in this
              browser.
            </p>
          )}
          {tier === "pro" && (
            <p>
              Pro uses Opus 5.6 for model requests and may cost more. Local
              commands stay local.
            </p>
          )}
          {file.type.startsWith("audio/") ? (
            <p>Faceless audio film · visual scenes replace camera video.</p>
          ) : (
            [
              "regional",
              "atlas",
              "lens",
              "editorial",
              "spotlight",
              ...physical,
            ].includes(shot.effect ?? "") && (
              <p>
                This illustration covers the original picture and baked-in
                captions. Audio stays intact.
              </p>
            )
          )}
          {["kinetic", "editorial", "spotlight"].includes(shot.effect ?? "") &&
            !shot.title && <p>Set a scene title to animate it.</p>}
          {samples && (
            <div className={css.samples}>
              {samples.map((f) => (
                <button
                  key={f.time}
                  title={"Seek to " + clock(offset + f.time)}
                  onClick={() => seek(offset + f.time)}
                >
                  <span style={{ backgroundImage: "url(" + f.image + ")" }} />
                  {clock(f.time)}
                </button>
              ))}
              <p>{audit?.quality.join(" ")}</p>
            </div>
          )}
          {messages.map((m, n) => (
            <p key={n} data-user={n % 2 === 0}>
              {m}
            </p>
          ))}
          {thinking && (
            <p role="status">
              {!writing && prompt && (
                <>
                  You · {prompt}
                  <br />
                </>
              )}
              Planning your edit…
            </p>
          )}
        </div>
        {!proposal && !writing && (
          <div className={css.review}>
            <button disabled={locked} onClick={analyze}>
              {samples ? "Inspect again" : "Inspect scene"}
            </button>
            {!audioOnly && (
              <button disabled={locked} onClick={findCuts}>
                Find cuts
              </button>
            )}
            {tester && samples && (
              <label>
                <input
                  type="checkbox"
                  checked={share}
                  disabled={locked}
                  onChange={(e) => setShare(e.target.checked)}
                />{" "}
                Send 6 frames with next chat
              </label>
            )}
          </div>
        )}
        {!proposal && !thinking && (
          <div className={css.review}>
            <button
              aria-pressed={writing}
              disabled={locked}
              onClick={() => writeScript(!writing)}
            >
              {writing
                ? tester
                  ? "Back to chat"
                  : "Back to commands"
                : "Faceless shots"}
            </button>
            {writing ? (
              <p>
                Paste narration below. Use one line per beat. Add [0] and [2.5]
                for exact timing or use equal spacing. Keeps your audio.
              </p>
            ) : (
              [
                tester ? "Plan a storyboard" : "Zoom to 125%",
                "Trim first 0.4s",
                shot.muted ? "Unmute" : "Mute",
              ].map((example) => (
                <button key={example} onClick={() => ask(example)}>
                  {example}
                </button>
              ))
            )}
          </div>
        )}
        {!proposal && !writing && (
          <button disabled={locked} onClick={roughCut}>
            <Scissors /> Tighten pauses in scene {i + 1}
          </button>
        )}
        {proposal && (
          <div className={css.review}>
            <p style={{ width: "100%", overflowWrap: "anywhere" }}>{summary}</p>
            <button
              onClick={() => {
                play(false);
                toggle(!preview);
                setTime(
                  Math.min(
                    duration(
                      base.slice(
                        0,
                        base.findIndex((s) => !proposal.includes(s)),
                      ),
                    ),
                    total,
                  ),
                );
              }}
            >
              {preview ? "Original" : "Preview"}
            </button>
            <button className={css.primary} onClick={() => commit(proposal)}>
              Apply
            </button>
            <button
              onClick={() => {
                if (useTaste && pendingEffect)
                  updateTaste(
                    vote(taste, pendingEffect, -1, projectType, "proposal"),
                  );
                reset();
                setTime(0);
              }}
            >
              Discard
            </button>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          <textarea
            aria-label={
              writing ? "Faceless script" : tester ? "Ask Riv" : "Local command"
            }
            maxLength={writing ? 3200 : 1200}
            disabled={locked}
            value={writing ? script : prompt}
            placeholder={
              writing
                ? "Paste your script here…"
                : tester
                  ? "Ask Riv to edit this scene…"
                  : "Type a command…"
            }
            onChange={(e) =>
              writing ? setScript(e.target.value) : ask(e.target.value)
            }
            onKeyDown={(e) => {
              if (
                !writing &&
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div>
            <span>
              Scene {i + 1} · {lengthOf(shot).toFixed(1)}s
            </span>
            <button
              className={css.primary}
              aria-label={
                writing
                  ? "Plan Faceless shots"
                  : !tester
                    ? "Preview command"
                    : tier === "go"
                      ? "Send to Riv GO"
                      : "Send to Riv Pro"
              }
              disabled={locked || !(writing ? script : prompt).trim()}
            >
              <ArrowUp />
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
