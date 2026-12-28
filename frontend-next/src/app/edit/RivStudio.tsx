"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Camera, Clapperboard, Upload, ArrowUpRight } from "lucide-react";
import Export from "./playground/Export";
import { modes, styles, type Band } from "./playground/plan";
import s from "./playground/play.module.css";
import css from "./riv.module.css";
const talking = {
  choose: "Riv GO chooses",
  th1: "TH1 · Educational",
  th2: "TH2 · Reflective",
  th3: "TH3 · Kinetic",
};
export default function RivStudio() {
  const [faceless, setFaceless] = useState(false);
  const [skill, setSkill] = useState<keyof typeof talking>("choose");
  const [mode, setMode] = useState<keyof typeof modes>("editorial_collage");
  const [script, setScript] = useState("");
  const [topic, setTopic] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [src, setSrc] = useState("");
  const [duration, setDuration] = useState(0);
  const [format, setFormat] = useState("9:16");
  const [band, setBand] = useState<Band>("Lower");
  const [calm, setCalm] = useState(false);
  const brief = useMemo(
    () =>
      new File(
        [JSON.stringify({ script, topic: script.trim() ? "" : topic })],
        "script.json",
        { type: "application/json" },
      ),
    [script, topic],
  );
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    const id = requestAnimationFrame(() => setSrc(url));
    return () => {
      cancelAnimationFrame(id);
      URL.revokeObjectURL(url);
    };
  }, [file]);
  const style = faceless ? mode : skill === "choose" ? "th1" : skill;
  return (
    <main className={s.lab}>
      <header>
        <strong>RelatiV Edit</strong>
        <Link href="/edit?workspace=classic">
          Classic workspace <ArrowUpRight size={15} />
        </Link>
      </header>
      <div className={css.wrap}>
        <section>
          <h1>What are you making?</h1>
          <div className={s.tabs}>
            <button aria-pressed={!faceless} onClick={() => setFaceless(false)}>
              <Camera size={19} /> Talking head
            </button>
            <button aria-pressed={faceless} onClick={() => setFaceless(true)}>
              <Clapperboard size={19} /> Faceless
            </button>
          </div>
          {faceless ? (
            <>
              <label>
                Video type
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as typeof mode)}
                >
                  {Object.entries(modes).map(([id, title]) => (
                    <option key={id} value={id}>
                      {title}
                    </option>
                  ))}
                </select>
              </label>
              <p>{styles[mode]}</p>
              <label>
                Script · optional
                <textarea
                  maxLength={3200}
                  rows={7}
                  value={script}
                  onChange={(e) => setScript(e.target.value)}
                  placeholder="Paste your English narration or let Riv GO write it."
                />
              </label>
              {!script.trim() && (
                <label>
                  Topic · optional
                  <textarea
                    maxLength={500}
                    rows={2}
                    value={topic}
                    onChange={(e) => setTopic(e.target.value)}
                    placeholder="What should the story be about?"
                  />
                </label>
              )}
              <p>
                {script.trim()
                  ? "Your script will be narrated in English."
                  : topic.trim()
                    ? "Riv GO will write and narrate a short English script on your topic."
                    : "Riv GO will choose a topic and write a short English script."}{" "}
                You can review and reuse the text after rendering.
              </p>
            </>
          ) : (
            <>
              <label className={s.upload}>
                <Upload size={18} />
                <span>{file?.name ?? "Choose a recording with speech"}</span>
                <input
                  type="file"
                  accept="video/mp4,video/quicktime,video/webm"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      setDuration(0);
                      setFile(f);
                    }
                    e.target.value = "";
                  }}
                />
              </label>
              {src && (
                <video
                  key={src}
                  src={src}
                  controls
                  playsInline
                  preload="metadata"
                  onLoadedMetadata={(e) =>
                    setDuration(e.currentTarget.duration)
                  }
                  onError={() => setDuration(-1)}
                />
              )}
              {duration < 0 && (
                <p role="alert">Choose a playable MP4 with speech.</p>
              )}
              <label>
                Talking-head style
                <select
                  value={skill}
                  onChange={(e) => setSkill(e.target.value as typeof skill)}
                >
                  {Object.entries(talking).map(([id, title]) => (
                    <option key={id} value={id}>
                      {title}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                {skill === "choose"
                  ? "Riv GO reads the transcript and picks TH1 for teaching, TH2 for reflective stories or TH3 for energetic lists and comparisons."
                  : styles[skill]}
              </p>
            </>
          )}
        </section>
        <section>
          <h2>Riv GO</h2>
          <label>
            Format
            <select value={format} onChange={(e) => setFormat(e.target.value)}>
              {["9:16", "16:9", "1:1"].map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
          </label>
          <label>
            Captions
            <select
              value={band}
              onChange={(e) => setBand(e.target.value as Band)}
            >
              {["Middle", "Lower", "Bottom"].map((b) => (
                <option key={b}>{b}</option>
              ))}
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={calm}
              onChange={(e) => setCalm(e.target.checked)}
            />{" "}
            Calm motion
          </label>
          <p>
            {faceless
              ? script.trim()
                ? "Local English voice on LOQ."
                : "Script generation sends your topic and video type to OpenRouter and may incur model charges."
              : skill === "choose"
                ? "Automatic selection sends transcript text to OpenRouter and may incur model charges."
                : "Local transcription and rendering on LOQ."}
          </p>
          <Export
            file={faceless ? brief : file}
            duration={faceless ? 1 : duration}
            director="Riv GO"
            disabled={
              !faceless && (!Number.isFinite(duration) || duration <= 0)
            }
            sample={false}
            spec={{
              style,
              riv: faceless
                ? "narrate"
                : skill === "choose"
                  ? "choose"
                  : "fixed",
              format,
              band,
              calm,
              plan: null,
              lines: [],
            }}
            onTranscript={(text) => {
              setScript(text);
              setFaceless(true);
            }}
          />
        </section>
      </div>
    </main>
  );
}
