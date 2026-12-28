"use client";
import { useMemo, useState, type ComponentProps } from "react";
import EditComposer from "@/components/edit-workspace/EditComposer";
import Export from "./playground/Export";
import { modes, type Band } from "./playground/plan";
import css from "./riv.module.css";
type Props = ComponentProps<typeof EditComposer>;
export default function RivStudio({
  enabled,
  onStudio,
  onFaceless,
  ...props
}: Props & {
  enabled: boolean;
  onStudio?: () => void;
  onFaceless?: () => void;
}) {
  const [render, setRender] = useState(false);
  if (onStudio && !render) {
    const hint =
      props.reference || props.broll?.length || props.source?.kind === "youtube"
        ? "Use Standard edit for references, B-roll or YouTube."
        : !props.source?.file
          ? "Attach one recording · Up to 5 min / 256 MiB"
          : props.source.file.size > 268435456
            ? "Choose a file under 256 MiB."
            : !props.prompt.trim()
              ? "Describe the edit to open Studio."
              : props.prompt.trim().length > 1200
                ? "Shorten your direction to 1,200 characters."
                : "";
    return (
      <EditComposer
        {...props}
        tier="go"
        onSubmit={onStudio}
        loq={{
          studio: true,
          ready: !hint,
          hint:
            hint || "Riv receives your direction. Video stays in this browser.",
          placeholder: "Describe your first edit, then open it with Riv…",
          controls: (
            <div className={css.tools}>
              {onFaceless && (
                <button type="button" onClick={onFaceless}>
                  Create Faceless video
                </button>
              )}
              {enabled && (
                <button type="button" onClick={() => setRender(true)}>
                  TH styles & Faceless · LOQ
                </button>
              )}
            </div>
          ),
        }}
      />
    );
  }
  return enabled ? (
    <PrivateComposer {...props} back={() => setRender(false)} />
  ) : (
    <EditComposer {...props} />
  );
}
function PrivateComposer({ back, ...props }: Props & { back: () => void }) {
  const [skill, setSkill] = useState<
    "choose" | "th1" | "th2" | "th3" | "faceless"
  >("choose");
  const [mode, setMode] = useState<keyof typeof modes>("editorial_collage");
  const [voice, setVoice] = useState("bram");
  const [write, setWrite] = useState(false);
  const [format, setFormat] = useState("9:16");
  const [band, setBand] = useState<Band>("Lower");
  const [calm, setCalm] = useState(false);
  const { prompt, source, onChangePrompt } = props;
  const faceless = skill === "faceless";
  const file = source?.file ?? null;
  const brief = useMemo(
    () =>
      new File(
        [
          JSON.stringify({
            voice,
            script: write ? "" : prompt,
            topic: write ? prompt : "",
          }),
        ],
        "script.json",
        { type: "application/json" },
      ),
    [prompt, write, voice],
  );
  const style = faceless ? mode : skill === "choose" ? "th1" : skill;
  const conflict =
    faceless && source
      ? "Remove the recording to create a Faceless video."
      : !faceless && source && !file
        ? "Use Standard edit for YouTube links."
        : props.reference || props.broll?.length
          ? "Use Standard edit for references and B-roll."
          : write && faceless && prompt.length > 500
            ? "Keep your topic under 500 characters."
            : "";
  const hint =
    conflict ||
    (faceless
      ? write || !prompt.trim()
        ? "Riv GO writes the script · HeyGen Free → Inworld Flash Free → Inworld Free"
        : "Your script · HeyGen Free → Inworld Flash Free → Inworld Free"
      : !file
        ? "Attach a video with + to render."
        : skill === "choose"
          ? "Riv GO selects TH1, TH2 or TH3 from your speech."
          : "Fixed style · Local transcription");
  const controls = (
    <div className={css.tools}>
      <select
        aria-label="Editing skill"
        value={skill}
        onChange={(e) => setSkill(e.target.value as typeof skill)}
      >
        <option value="choose">Auto · Talking head</option>
        <option value="th1">TH1 · Educational</option>
        <option value="th2">TH2 · Reflective</option>
        <option value="th3">TH3 · Kinetic</option>
        <option value="faceless">Faceless</option>
      </select>
      {faceless && (
        <>
          <select
            aria-label="Faceless video type"
            value={mode}
            onChange={(e) => setMode(e.target.value as typeof mode)}
          >
            {Object.entries(modes).map(([id, title]) => (
              <option key={id} value={id}>
                {title}
              </option>
            ))}
          </select>
          <select
            aria-label="Preferred HeyGen Free narrator"
            title="Inworld uses Dennis or Ashley if HeyGen is unavailable"
            value={voice}
            onChange={(e) => setVoice(e.target.value)}
          >
            {[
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
            ].map((v) => (
              <option key={v} value={v}>
                {v[0].toUpperCase() + v.slice(1)}
              </option>
            ))}
          </select>
          <select
            aria-label="Script source"
            value={write ? "topic" : "script"}
            onChange={(e) => setWrite(e.target.value === "topic")}
          >
            <option value="script">My script</option>
            <option value="topic">Write for me</option>
          </select>
        </>
      )}
      <select
        aria-label="Frame"
        value={format}
        onChange={(e) => setFormat(e.target.value)}
      >
        {["9:16", "16:9", "1:1"].map((f) => (
          <option key={f}>{f}</option>
        ))}
      </select>
      <details>
        <summary>Style</summary>
        <div>
          <select
            aria-label="Caption position"
            value={band}
            onChange={(e) => setBand(e.target.value as Band)}
          >
            {["Middle", "Lower", "Bottom"].map((b) => (
              <option key={b} value={b}>
                {b} captions
              </option>
            ))}
          </select>
          <label>
            <input
              type="checkbox"
              checked={calm}
              onChange={(e) => setCalm(e.target.checked)}
            />{" "}
            Calm motion
          </label>
        </div>
      </details>
    </div>
  );
  return (
    <Export
      file={faceless ? brief : file}
      spec={{
        style,
        riv: faceless ? "narrate" : skill === "choose" ? "choose" : "fixed",
        direction: !faceless ? prompt : "",
        format,
        band,
        calm,
        plan: null,
        lines: [],
      }}
      duration={1}
      director="Riv GO"
      disabled={false}
      sample={false}
      onTranscript={(text) => {
        setSkill("faceless");
        setWrite(false);
        onChangePrompt(text);
      }}
    >
      {(run, busy, blocked) => (
        <>
          <button type="button" disabled={busy} onClick={back}>
            ← Interactive Studio
          </button>
          <EditComposer
            {...props}
            tier="go"
            submitting={busy}
            onSubmit={run}
            loq={{
              controls,
              hint,
              ready: !conflict && !blocked,
              placeholder: faceless
                ? write
                  ? "Describe a topic, or leave blank for an original story…"
                  : "Paste an English script, or leave blank for Riv GO to write one…"
                : skill === "choose"
                  ? "Describe the mood or style you want, or let Riv GO choose…"
                  : "Add a recording with + and send to render in the selected style.",
            }}
          />
        </>
      )}
    </Export>
  );
}
