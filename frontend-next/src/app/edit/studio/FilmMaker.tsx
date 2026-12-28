"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Clapperboard, Sparkles } from "lucide-react";
import { defaultMix } from "./sound";
import { critique } from "./critic";
import {
  cameraMoves,
  type DirectedBeat,
  type Direction,
  shotKinds,
  validScript,
} from "./direction";
import { effects } from "./motion";
import { editNarration, loadStage, physical } from "./stage";
import { type Draft, local } from "./storage";
import { projectTypes, type ProjectType, type Taste } from "./taste";
import css from "./studio.module.css";

const VOICES = [
  "bram",
  "nadine",
  "tabitha",
  "gareth",
  "noelle",
  "meredith",
  "sabrina",
  "lucian",
  "weston",
  "vincent",
] as const;

type CachedNarration = {
  key: string;
  file: File;
  starts: number[];
  provider: string;
  duration: number;
};

function defaultMode(initial: string): "script" | "topic" {
  const words = initial.trim().split(/\s+/).filter(Boolean);
  return words.length >= 4 ? "script" : "topic";
}

function availableKinds(script: string, current: DirectedBeat["kind"]) {
  return shotKinds.filter(
    (k) => k !== "regional" || k === current || /\bsiliguri\b/i.test(script),
  );
}

async function decodeNarration(
  file: File,
  signal: AbortSignal,
): Promise<number> {
  try {
    if (typeof OfflineAudioContext === "undefined") {
      throw Error("OfflineAudioContext unavailable");
    }
    const bytes = await file.arrayBuffer();
    signal.throwIfAborted();
    const audio = await new OfflineAudioContext(1, 1, 44100).decodeAudioData(
      bytes,
    );
    return audio.duration;
  } catch (err) {
    signal.throwIfAborted();
    throw Error(
      "Could not decode the narrated audio in this browser. Retry or try another voice.",
      { cause: err },
    );
  }
}

export default function FilmMaker({
  owner,
  initial,
  back,
  finish,
}: {
  owner: string;
  initial: string;
  back: () => void;
  finish: (draft: Draft, file: File) => Promise<void>;
}) {
  const [mode, choose] = useState<"script" | "topic">(() =>
    defaultMode(initial),
  );
  const [script, setScript] = useState(() =>
    defaultMode(initial) === "script" ? initial : "",
  );
  const [topic, setTopic] = useState(() =>
    defaultMode(initial) === "topic" ? initial : "",
  );
  const [voice, setVoice] = useState<string>("bram");
  const [type, setType] = useState<ProjectType>("general");
  const [plan, setPlan] = useState<Direction | null>(null);
  const [phase, report] = useState("");
  const [error, fail] = useState("");
  const ctrl = useRef<AbortController | null>(null);
  const saved = useRef<CachedNarration | null>(null);

  useEffect(() => () => ctrl.current?.abort(), []);

  function adjust(index: number, change: Partial<DirectedBeat>) {
    setPlan((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        beats: prev.beats.map((beat, i) => {
          if (i !== index) return beat;
          const next = { ...beat, ...change };
          if (
            physical.includes(next.kind) &&
            !cameraMoves.includes(next.camera)
          ) {
            next.camera = "wide";
          }
          return next;
        }),
      };
    });
  }

  async function run() {
    if (phase) return;
    const controller = new AbortController();
    ctrl.current = controller;
    const { signal } = controller;
    fail("");

    async function post(path: string, body: object) {
      const res = await fetch("/api/edit/" + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.any([signal, AbortSignal.timeout(125000)]),
      });
      if (!res.ok) {
        const data = (await res.json().catch(() => null)) as {
          error?: unknown;
        } | null;
        const message =
          typeof data?.error === "string" && data.error.trim()
            ? data.error
            : "Riv couldn’t complete this step. Retry in a moment.";
        throw Error(message);
      }
      return res;
    }

    try {
      if (!plan) {
        report("Directing the story and planning shots…");
        const taste = await local<Taste | undefined>(owner, "readonly", (s) =>
          s.get("taste"),
        ).catch(() => ({ enabled: false }));
        signal.throwIfAborted();
        const res = await post("faceless", {
          script: mode === "script" ? script.trim() : "",
          topic: mode === "topic" ? topic.trim() : "",
          learn: taste?.enabled !== false,
          projectType: type,
        });
        const direction = (await res.json()) as Direction;
        signal.throwIfAborted();
        if (
          !direction ||
          typeof direction.script !== "string" ||
          typeof direction.story !== "string" ||
          typeof direction.look !== "string" ||
          !Array.isArray(direction.beats) ||
          !direction.beats.length
        ) {
          throw Error("Riv couldn’t complete this step. Retry in a moment.");
        }
        setPlan(direction);
        setScript(direction.script);
        return;
      }

      const key = JSON.stringify([plan.script, voice]);
      let cached = saved.current?.key === key ? saved.current : null;
      if (!cached) {
        report("Recording the narration with free voices…");
        const res = await post("narration", { script: plan.script, voice });
        const timing = res.headers.get("X-Riv-Timing-Ms")?.trim() ?? "";
        const provider = res.headers.get("X-Riv-Voice") || "Free narration";
        const name =
          plan.script
            .split(/\s+/)
            .slice(0, 6)
            .join(" ")
            .replace(/[^\p{L}\p{N} -]/gu, "")
            .trim()
            .slice(0, 65) || "Faceless";
        const blob = await res.blob();
        signal.throwIfAborted();
        const file = new File([blob], name + ".wav", { type: "audio/wav" });
        const starts = timing
          ? timing.split(",").map((t) => Number(t) / 1000)
          : [];
        report("Matching cuts to speech and building the 3D scenes…");
        const [duration] = await Promise.all([
          decodeNarration(file, signal),
          loadStage(),
        ]);
        signal.throwIfAborted();
        cached = { key, file, starts, provider, duration };
        saved.current = cached;
      } else {
        report("Matching cuts to speech and building the 3D scenes…");
        await loadStage();
        signal.throwIfAborted();
      }

      const { file, provider, starts, duration } = cached;
      const { shots, aligned } = editNarration(plan, duration, starts);
      report("Checking rendered frames, captions and camera changes…");
      const review = await critique(shots, signal);
      signal.throwIfAborted();

      const draft: Draft = {
        id: crypto.randomUUID(),
        name: file.name.replace(/\.wav$/, ""),
        version: 0,
        brief: plan.story.slice(0, 500),
        skill: "Faceless",
        projectType: type,
        history: [review.shots],
        messages: [],
        mix: defaultMix,
        narration: {
          story: plan.story,
          look: plan.look,
          aligned,
          provider,
          critic: review.summary,
          issues: review.issues,
        },
      };
      report("Saving your film…");
      await finish(draft, file);
    } catch (e) {
      if (!signal.aborted) {
        if (e instanceof Error && e.name === "TimeoutError") {
          fail("This step took too long. Retry in a moment.");
        } else {
          fail(
            e instanceof Error && e.message
              ? e.message
              : "Unable to build the film.",
          );
        }
      }
    } finally {
      if (ctrl.current === controller) {
        ctrl.current = null;
        report("");
      }
    }
  }

  const valid =
    mode === "script"
      ? validScript(script)
      : !!topic.trim() && topic.length <= 500 && !topic.includes("\0");

  return (
    <main className={css.maker}>
      <div>
        <button type="button" disabled={!!phase} onClick={back}>
          <ArrowLeft aria-hidden="true" /> Studio
        </button>
        <h1>{plan ? "Review the shot list" : "Create a Faceless video"}</h1>
        {!plan ? (
          <p>
            Start with a script or let Riv GO write one. Review the shots before
            recording a voice.
          </p>
        ) : (
          <>
            <p>
              <b>Story</b> {plan.story}
            </p>
            <p>
              <b>Art direction</b> {plan.look}
            </p>
            {plan.reviewCount > 0 && (
              <p>Planned with {plan.reviewCount} of your reviews.</p>
            )}
          </>
        )}
        <fieldset disabled={!!phase}>
          {!plan ? (
            <>
              <div className={css.choices}>
                <button
                  type="button"
                  aria-pressed={mode === "script"}
                  onClick={() => {
                    choose("script");
                    fail("");
                  }}
                >
                  My script
                </button>
                <button
                  type="button"
                  aria-pressed={mode === "topic"}
                  onClick={() => {
                    choose("topic");
                    fail("");
                  }}
                >
                  Write for me
                </button>
                <select
                  value={type}
                  aria-label="Project type"
                  onChange={(e) => setType(e.target.value as ProjectType)}
                >
                  {Object.entries(projectTypes).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                aria-label={
                  mode === "script" ? "Narration script" : "Film topic"
                }
                rows={7}
                placeholder={
                  mode === "script"
                    ? "Paste 4–360 words of narration…"
                    : "Why can a delayed train bring a city to a halt?"
                }
                maxLength={mode === "script" ? 3200 : 500}
                value={mode === "script" ? script : topic}
                onChange={(e) =>
                  mode === "script"
                    ? setScript(e.target.value)
                    : setTopic(e.target.value)
                }
              />
              <p>
                Planning sends your text and enabled feedback to Riv GO. Model
                charges may apply. Free voices only.
              </p>
            </>
          ) : (
            <>
              <div className={css.choices}>
                <button
                  type="button"
                  onClick={() => {
                    setPlan(null);
                    choose("script");
                    fail("");
                  }}
                >
                  Edit script
                </button>
                <label>
                  HeyGen voice{" "}
                  <select
                    value={voice}
                    onChange={(e) => setVoice(e.target.value)}
                  >
                    {VOICES.map((v) => (
                      <option key={v} value={v}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <p>
                HeyGen Turbo Free → Inworld Flash Free → Inworld Realtime Free.
                Inworld uses Dennis or Ashley. The script goes to the voice
                provider.
              </p>
              {plan.beats.map((beat, index) => (
                <div key={index} className={css.beat}>
                  <div>
                    <b>
                      {index + 1}. {beat.text}
                    </b>
                    <p>{beat.reason}</p>
                  </div>
                  <select
                    aria-label={"Shot " + (index + 1)}
                    value={beat.kind}
                    onChange={(e) =>
                      adjust(index, {
                        kind: e.target.value as DirectedBeat["kind"],
                      })
                    }
                  >
                    {availableKinds(plan.script, beat.kind).map((kind) => (
                      <option key={kind} value={kind}>
                        {effects[kind]}
                      </option>
                    ))}
                  </select>
                  {physical.includes(beat.kind) && (
                    <select
                      aria-label={"Camera " + (index + 1)}
                      value={
                        cameraMoves.includes(beat.camera) ? beat.camera : "wide"
                      }
                      onChange={(e) =>
                        adjust(index, {
                          camera: e.target.value as DirectedBeat["camera"],
                        })
                      }
                    >
                      {cameraMoves.map((move) => (
                        <option key={move} value={move}>
                          {move}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              ))}
            </>
          )}
        </fieldset>
        <div className={css.action}>
          {error && <p role="alert">{error}</p>}
          {phase ? (
            <div className={css.choices}>
              <span role="status">{phase}</span>
              <button
                type="button"
                disabled={phase === "Saving your film…"}
                onClick={() => ctrl.current?.abort()}
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              className={css.primary}
              disabled={!plan && !valid}
              onClick={() => void run()}
            >
              {plan ? (
                <>
                  <Clapperboard aria-hidden="true" /> Record &amp; open Studio
                </>
              ) : (
                <>
                  <Sparkles aria-hidden="true" /> Plan shots with Riv GO
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </main>
  );
}
