"use client";
import { directShots } from "./shots";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  LockKeyhole,
  Pause,
  Play,
  Upload,
  RotateCcw,
} from "lucide-react";
import {
  families,
  modes,
  styles,
  models,
  bands,
  cues,
  localPlan,
  type Model,
  type Choice,
  type Band,
} from "./plan";
import Export from "./Export";
import { draw } from "./draw";
import s from "./play.module.css";

const sample =
  "What makes an edit feel right?\nStart with the voice.\nGive each idea room.\nThen let the picture answer.";
type Pref = { band: Band; calm: boolean };
const defaults: Pref = { band: "Lower", calm: false };
const labels = { deepseek: "Riv GO", glm: "GLM 5.4" };
type Lane = "local" | Model;
const name = (id: Lane) => (id === "local" ? "Local sketch" : labels[id]);

export default function Playground({ owner }: { owner: string }) {
  const [family, setFamily] = useState<keyof typeof families>("th1");
  const [mode, setMode] = useState<keyof typeof modes>("map_explainer");
  const style = family === "faceless" ? mode : family;
  const [script, setScript] = useState(sample);
  const [format, setFormat] = useState("9:16");
  const [width, height] =
    format === "9:16"
      ? [540, 960]
      : format === "16:9"
        ? [960, 540]
        : [720, 720];
  const [duration, setDuration] = useState(12);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const media = useRef<HTMLVideoElement>(null);
  const left = useRef<HTMLCanvasElement>(null),
    right = useRef<HTMLCanvasElement>(null);
  const [plans, setPlans] = useState<Partial<Record<Model, Choice[]>>>({});
  const [busy, setBusy] = useState<Model | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [lane, setLane] = useState<Lane>("local");
  const [compare, setCompare] = useState(false);
  const [prefs, setPrefs] = useState<Pref>(defaults);
  const [saved, setSaved] = useState<Pref | null>(null);
  const key = "relativ:playground:v1:" + owner + ":" + style;
  useEffect(() => {
    const handle = requestAnimationFrame(() => {
      let value = null;
      try {
        const item = JSON.parse(localStorage.getItem(key) ?? "null");
        if (item && bands.includes(item.band) && typeof item.calm === "boolean")
          value = item;
      } catch {}
      setSaved(value);
      setPrefs(value ?? defaults);
      setNotice("");
    });
    return () => cancelAnimationFrame(handle);
  }, [key]);
  function save(clear = false) {
    try {
      if (clear) localStorage.removeItem(key);
      else localStorage.setItem(key, JSON.stringify(prefs));
      setSaved(clear ? null : prefs);
      if (clear) setPrefs(defaults);
      setNotice(
        clear
          ? "This style was reset."
          : "Saved for this style on this browser.",
      );
    } catch {
      setNotice("Browser storage unavailable.");
    }
  }
  const lines = cues(script, duration);
  const index = Math.max(0, lines.filter((l) => l.start <= time).length - 1);
  const baseline = localPlan(lines, style);
  const plan = lane === "local" ? baseline : (plans[lane] ?? baseline);
  const a = compare ? plans.deepseek : plan,
    b = compare ? plans.glm : plan;
  const line = lines[index];
  const beatA = a?.[index],
    beatB = b?.[index];
  const current = useRef(0);
  function seek(t: number) {
    current.current = t;
    setTime(t);
    if (file && media.current?.readyState) media.current.currentTime = t;
  }
  function stop() {
    media.current?.pause();
    setPlaying(false);
  }
  function reset() {
    stop();
    seek(0);
    setPlans({});
    setLane("local");
    setCompare(false);
    setError("");
  }
  useEffect(() => {
    const el = media.current;
    if (!file || !el) return;
    const url = URL.createObjectURL(file);
    el.src = url;
    return () => {
      el.pause();
      el.removeAttribute("src");
      el.load();
      URL.revokeObjectURL(url);
    };
  }, [file]);
  useEffect(() => {
    if (!playing) return;
    let id = 0;
    const start = performance.now() - current.current * 1000;
    function tick(now: number) {
      const t = file ? (media.current?.currentTime ?? 0) : (now - start) / 1000;
      current.current = Math.min(duration, t);
      setTime(current.current);
      if (t >= duration || media.current?.ended) {
        setPlaying(false);
        return;
      }
      id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing, duration, file]);
  const [frame, setFrame] = useState(0);
  useEffect(() => {
    if (!line || !left.current || !right.current || !beatA || !beatB) return;
    const source = file ? media.current : null;
    const take = directShots(lines, style, duration).find(
      (s) => s.start <= time && time < s.end,
    );
    const pref = compare ? prefs : defaults;
    draw(
      left.current,
      source,
      style,
      beatA,
      line.text,
      time - line.start,
      index,
      pref.band,
      pref.calm,
      take,
      time,
    );
    draw(
      right.current,
      source,
      style,
      beatB,
      line.text,
      time - line.start,
      index,
      prefs.band,
      prefs.calm,
      take,
      time,
    );
  }, [
    file,
    style,
    beatA,
    beatB,
    lines,
    duration,
    line,
    time,
    index,
    compare,
    prefs,
    frame,
    width,
  ]);
  async function generate(model: Model) {
    stop();
    setBusy(model);
    setError("");
    try {
      const res = await fetch("/api/edit/playground", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ style, model, lines: lines.map((l) => l.text) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Planning failed.");
      setPlans((old) => ({ ...old, [model]: data.beats }));
      setLane(model);
      setCompare(Boolean(plans[model === "glm" ? "deepseek" : "glm"]));
      seek(0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Planning failed.");
    } finally {
      setBusy(null);
    }
  }
  const matched =
    saved && saved.band === prefs.band && saved.calm === prefs.calm;
  return (
    <main className={s.lab}>
      <header>
        <Link href="/dashboard">
          <ArrowLeft size={16} />
          Dashboard
        </Link>
        <span>
          <LockKeyhole size={14} />
          Private playground
        </span>
      </header>
      <div className={s.layout}>
        <aside>
          <h1>Playground</h1>
          <fieldset disabled={!!busy}>
            <legend>Editing skill</legend>
            <div className={s.tabs}>
              {(Object.keys(families) as (keyof typeof families)[]).map(
                (id) => (
                  <button
                    key={id}
                    aria-pressed={family === id}
                    onClick={() => {
                      reset();
                      setFamily(id);
                    }}
                  >
                    {families[id]}
                  </button>
                ),
              )}
            </div>
            {family === "faceless" && (
              <label>
                Visual mode
                <select
                  value={mode}
                  onChange={(e) => {
                    reset();
                    setMode(e.target.value as typeof mode);
                  }}
                >
                  {Object.entries(modes).map(([id, title]) => (
                    <option key={id} value={id}>
                      {title}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <p>{styles[style]}</p>
            <label className={s.upload}>
              <Upload size={16} />
              <span>
                {file?.name ??
                  (family === "faceless"
                    ? "Choose narration or video"
                    : "Choose footage")}
              </span>
              <input
                type="file"
                accept="video/*,audio/*"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    reset();
                    setFile(f);
                    e.target.value = "";
                  }
                }}
              />
            </label>
            {file ? (
              <button
                onClick={() => {
                  reset();
                  setFile(null);
                  setDuration(12);
                }}
              >
                Remove file
              </button>
            ) : (
              <p>12-second sample · Choose a recording to export.</p>
            )}
            <label>
              Script or transcript
              <textarea
                rows={5}
                value={script}
                onChange={(e) => {
                  reset();
                  setScript(e.target.value);
                }}
              />
            </label>
            <p>
              One line per beat, evenly spaced. For exact starts use [0] and
              [2.5] in seconds. Replace the sample when using footage.
            </p>
            <label>
              Frame
              <select
                value={format}
                onChange={(e) => setFormat(e.target.value)}
              >
                {["9:16", "16:9", "1:1"].map((f) => (
                  <option key={f}>{f}</option>
                ))}
              </select>
            </label>
          </fieldset>
          <Export
            file={file}
            spec={{
              style,
              format,
              ...prefs,
              lines,
              plan: lane === "local" ? null : plan,
            }}
            duration={duration}
            director={name(lane)}
            disabled={!!busy}
            sample={script === sample}
            onTranscript={(text) => {
              reset();
              setScript(text);
            }}
          />
          <h2>Director</h2>
          <p>
            Each run sends the script and style to JarvisLabs (DeepSeek) or Vercel AI Gateway (GLM) and may
            incur model fees. Rendering is separate.
          </p>
          <div className={s.buttons}>
            {(Object.keys(models) as Model[]).map((id) => (
              <button
                key={id}
                disabled={!!busy || !line}
                onClick={() => generate(id)}
              >
                {busy === id ? "Planning…" : "Run " + labels[id]}
              </button>
            ))}
          </div>
          {error && <p role="alert">{error}</p>}
        </aside>
        <section className={s.review}>
          <div className={s.tools}>
            <h2>Motion preview</h2>
            <select
              aria-label="Comparison"
              value={compare ? "both" : lane}
              onChange={(e) => {
                setCompare(e.target.value === "both");
                if (e.target.value !== "both") setLane(e.target.value as Lane);
              }}
            >
              <option value="local">Local sketch · Memory off / on</option>
              {(["deepseek", "glm"] as const).map(
                (id) =>
                  plans[id] && (
                    <option key={id} value={id}>
                      {name(id)} · Memory off / on
                    </option>
                  ),
              )}
              {plans.deepseek && plans.glm && (
                <option value="both">Riv GO vs GLM</option>
              )}
            </select>
          </div>
          <video
            hidden
            ref={media}
            playsInline
            preload="auto"
            onLoadedMetadata={(e) => {
              const d = e.currentTarget.duration;
              if (Number.isFinite(d) && d > 0) setDuration(d);
              else setError("Choose a file with a known duration.");
            }}
            onLoadedData={() => setFrame((f) => f + 1)}
            onSeeked={() => setFrame((f) => f + 1)}
            onError={() => {
              stop();
              setError("Unable to play this file. Try MP4 or WAV.");
            }}
          />
          {line ? (
            <div className={s.stage}>
              {[0, 1].map((i) => (
                <figure key={i}>
                  <canvas
                    width={width}
                    height={height}
                    ref={i ? right : left}
                    aria-label={i ? "Preview B" : "Preview A"}
                  />
                  <figcaption>
                    {compare
                      ? i
                        ? labels.glm
                        : labels.deepseek
                      : i
                        ? "Memory on · " + (matched ? "saved" : "draft")
                        : "Memory off"}
                  </figcaption>
                </figure>
              ))}
            </div>
          ) : (
            <p role="alert">
              Use 1–24 lines of up to 100 characters. Timed lines must start at
              zero and increase within the recording.
            </p>
          )}
          <div className={s.transport}>
            <button
              aria-label={playing ? "Pause" : "Play"}
              disabled={!line}
              onClick={async () => {
                if (playing) {
                  stop();
                  return;
                }
                if (time >= duration) seek(0);
                try {
                  if (file) await media.current?.play();
                  setPlaying(true);
                } catch {
                  setError("Media playback failed.");
                }
              }}
            >
              {playing ? <Pause size={17} /> : <Play size={17} />}
            </button>
            <input
              aria-label="Playhead"
              type="range"
              min={0}
              max={duration}
              step=".01"
              value={time}
              onChange={(e) => seek(Number(e.target.value))}
              onPointerDown={stop}
              onKeyDown={stop}
            />
            <span>
              {time.toFixed(1)} / {duration.toFixed(1)}s
            </span>
          </div>
          {line && (
            <div className={s.notes}>
              <h2>
                Beat {index + 1} · {line.text}
              </h2>
              {(compare ? [beatA, beatB] : [beatA]).map(
                (v, i) =>
                  v && (
                    <p key={i}>
                      <strong>
                        {compare ? (i ? "GLM" : "Riv GO") : name(lane)} ·{" "}
                        {v.motion} · “{v.focus}”
                      </strong>{" "}
                      — {v.reason}
                    </p>
                  ),
              )}
            </div>
          )}
          <div className={s.memory}>
            <h2>Playground memory</h2>
            <p>
              Saved per style on this browser only. Both models use the same
              settings in model comparison.
            </p>
            <div className={s.buttons}>
              <select
                aria-label="Caption position"
                value={prefs.band}
                onChange={(e) => {
                  setNotice("");
                  setPrefs({ ...prefs, band: e.target.value as Band });
                }}
              >
                {bands.map((b) => (
                  <option key={b} value={b}>
                    {b} captions
                  </option>
                ))}
              </select>
              <label>
                <input
                  type="checkbox"
                  checked={prefs.calm}
                  onChange={(e) => {
                    setNotice("");
                    setPrefs({ ...prefs, calm: e.target.checked });
                  }}
                />{" "}
                Calm motion
              </label>
              <button className={s.save} onClick={() => save()}>
                Save preferences
              </button>
              <button
                aria-label="Reset style memory"
                onClick={() => save(true)}
              >
                <RotateCcw size={15} />
              </button>
            </div>
            <p role="status">
              {notice ||
                (!compare && prefs.band === "Lower" && !prefs.calm
                  ? "Both previews match. Change caption position or motion to compare."
                  : "")}
            </p>
          </div>
        </section>
      </div>
    </main>
  );
}
