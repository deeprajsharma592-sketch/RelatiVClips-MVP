"use client";
import { useState } from "react";
import {
  choices,
  defaults,
  searchReferences,
  reviseCue,
  type Profile,
  type Reference,
  type Cue,
} from "@/lib/creative-profile";
import sprite from "@/lib/edit-motion-index.json";
import css from "./creative.module.css";

function Thumbnail({ id }: { id: string }) {
  const i = (sprite as Record<string, number>)[id] ?? 0;
  return (
    <span
      aria-hidden
      className={css.thumb}
      style={{
        backgroundPosition:
          ((i % 10) * 100) / 9 + "% " + (Math.floor(i / 10) * 100) / 9 + "%",
      }}
    />
  );
}
export function CreativeControls({
  profile,
  change,
  library,
  owner,
}: {
  profile: Profile;
  change: (p: Profile) => void;
  library: Reference[];
  owner: string;
}) {
  const [query, search] = useState("");
  const [message, say] = useState("");
  const select = (p: Partial<Profile>) => {
    change({ ...profile, ...p });
    say("");
  };
  const matches = searchReferences(library, query);
  const picked = library.find((r) => r.id === profile.motion);
  return (
    <details className={css.panel}>
      <summary>
        Motion & sound ·{" "}
        {picked?.name ?? (profile.motion === "off" ? "Off" : "Match speech")}
      </summary>
      <div className={css.row}>
        {Object.entries(choices).map(([key, list]) => (
          <label key={key}>
            {key}
            <select
              value={profile[key as keyof Profile]}
              onChange={(e) => select({ [key]: e.target.value })}
            >
              {list.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        ))}
        <label>
          Accent
          <input
            type="color"
            value={profile.color}
            onChange={(e) => select({ color: e.target.value })}
          />
        </label>
      </div>
      <div className={css.row}>
        <button
          type="button"
          aria-pressed={profile.motion === "auto"}
          onClick={() => select({ motion: "auto" })}
        >
          Match speech
        </button>
        <button
          type="button"
          aria-pressed={profile.motion === "off"}
          onClick={() => select({ motion: "off" })}
        >
          No accents
        </button>
        <input
          type="search"
          aria-label="Search motion references"
          placeholder="Search by subject or movement"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      {picked && (
        <p>
          {picked.intent} · {picked.duration}s. {picked.direction}
        </p>
      )}
      <div className={css.grid}>
        {matches.map((r) => (
          <button
            type="button"
            aria-pressed={profile.motion === r.id}
            key={r.id}
            title={r.direction}
            onClick={() => select({ motion: r.id })}
          >
            <Thumbnail id={r.id} />
            {r.name}
          </button>
        ))}
        {!matches.length && <p>No matching animations.</p>}
      </div>
      <div className={css.row}>
        <button
          type="button"
          onClick={() => {
            try {
              localStorage.setItem(
                "riv:look:" + owner,
                JSON.stringify(profile),
              );
              say("Saved for your account in this browser.");
            } catch {
              say(
                "Storage unavailable. These settings still apply to this edit.",
              );
            }
          }}
        >
          Save my style
        </button>
        <button type="button" onClick={() => select(defaults)}>
          Use defaults
        </button>
        <span role="status">{message}</span>
      </div>
    </details>
  );
}
function stamp(time: number) {
  const rounded = Math.round(time * 100);
  return Math.floor(rounded / 6000) + ":" + ((rounded % 6000) / 100).toFixed(2).padStart(5, "0");
}
export function CueEditor({
  cues,
  library,
  duration,
  seek,
  apply,
  disabled,
}: {
  cues: Cue[];
  library: Reference[];
  duration: number;
  seek: (time: number) => void;
  apply: (c: Cue[]) => void;
  disabled: boolean;
}) {
  const [i, set] = useState(0),
    [error, fail] = useState(""),
    [undo, remember] = useState<Cue[][]>([]);
  const cue = cues[i];
  const ref = library.find((r) => r.id === cue?.id);
  if (!ref) return null;
  function patch(delta: number, color: string, replacement: Reference) {
    try {
      const next = reviseCue(cues, i, delta, duration, color, replacement);
      remember([...undo.slice(-19), cues]);
      apply(next);
      fail("");
    } catch (e) {
      fail((e as Error).message);
    }
  }
  return (
    <fieldset disabled={disabled} className={css.panel}>
      <legend>Revise animation</legend>
      <select
        aria-label="Animation timestamp"
        value={i}
        onChange={(e) => {
          set(+e.target.value);
          seek(cues[+e.target.value].start);
          fail("");
        }}
      >
        {cues.map((c, n) => (
          <option value={n} key={n}>
            {stamp(c.start)} · {c.text}
          </option>
        ))}
      </select>
      <div className={css.row}>
        <button type="button" onClick={() => seek(cue.start)}>
          Go to {stamp(cue.start)}
        </button>
        {[-0.3, -0.1, 0.1, 0.3].map((t) => (
          <button
            type="button"
            key={t}
            onClick={() => patch(t, cue.color, ref)}
          >
            {t > 0 ? "+" : ""}
            {t}s
          </button>
        ))}
        <input
          aria-label="Animation color"
          type="color"
          value={cue.color}
          onChange={(e) => patch(0, e.target.value, ref)}
        />
        <button
          type="button"
          disabled={!undo.length}
          onClick={() => {
            apply(undo[undo.length - 1]);
            remember(undo.slice(0, -1));
            fail("");
          }}
        >
          Undo
        </button>
      </div>
      <label>
        Animation
        <select value={cue.id} onChange={(event) => {
          const replacement = library.find((r) => r.id === event.target.value);
          if (replacement) patch(0, cue.color, replacement);
        }}>
          {library.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      </label>
      <div className={css.grid}>
        {library
          .filter((r) => r.family === ref.family)
          .map((r) => (
            <button
              type="button"
              key={r.id}
              aria-pressed={r.id === cue.id}
              onClick={() => patch(0, cue.color, r)}
            >
              <Thumbnail id={r.id} />
              {r.motion}
            </button>
          ))}
      </div>
      <p role="status">
        {error ||
          "The original stays above. Export to render your revised MP4."}
      </p>
    </fieldset>
  );
}
