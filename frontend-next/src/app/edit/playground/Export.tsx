"use client";
import { useEffect, useState } from "react";
import type { Band, Choice, Cue, Style } from "./plan";
import { exportDeadline } from "./window";
import { uploadParts } from "./upload";
import s from "./play.module.css";
type Spec = {
  direction?: string;
  riv?: "choose" | "narrate" | "fixed";
  style: Style;
  format: string;
  band: Band;
  calm: boolean;
  lines: Cue[];
  plan: Choice[] | null;
};
type Job = {
  id: string;
  bytes: number;
  phase: string;
  detail: string;
  download: string | null;
  submitted: boolean;
  transcript: (Cue & { direction?: string })[] | null;
};
const endpoint = "/api/edit/playground/export";
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
async function request(path = "", body?: Blob | object) {
  const res = await fetch(
    endpoint + path,
    body
      ? {
          method: "POST",
          signal: AbortSignal.timeout(90000),
          headers: {
            "Content-Type":
              body instanceof Blob
                ? "application/octet-stream"
                : "application/json",
          },
          body: body instanceof Blob ? body : JSON.stringify(body),
        }
      : { cache: "no-store" },
  );
  const data = await res.json().catch(() => { throw Error(`Export request failed (HTTP ${res.status}).`); });
  if (!res.ok) throw Error(data.error || "Export unavailable.");
  return data;
}
export default function Export({
  file,
  spec,
  duration,
  director,
  disabled,
  sample,
  children,
  onTranscript,
}: {
  file: File | null;
  spec: Spec;
  duration: number;
  director: string;
  disabled: boolean;
  sample: boolean;
  children?: (
    run: () => Promise<void>,
    busy: boolean,
    blocked: boolean,
  ) => React.ReactNode;
  onTranscript: (s: string) => void;
}) {
  const [closed, setClosed] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [auto, setAuto] = useState(true);
  const [upload, setUpload] = useState("");
  const [error, setError] = useState("");
  const [offline, setOffline] = useState(false);
  const active = jobs.find((j) => !["failed", "done"].includes(j.phase));
  const [uploadTarget, setUploadTarget] = useState<{
    file: File;
    id: string;
  } | null>(null);
  useEffect(() => {
    let stopped = false;
    const remaining = exportDeadline - Date.now();
    const expiry = setTimeout(() => setClosed(true), Math.max(0, remaining));
    if (remaining <= 0) return () => clearTimeout(expiry);
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const data = await request();
        if (stopped) return;
        setJobs(data.jobs);
        setOffline(false);
        if (data.jobs.some((j: Job) => !["done", "failed"].includes(j.phase)))
          timer = setTimeout(refresh, 5000);
      } catch {
        if (!stopped) {
          setOffline(true);
          timer = setTimeout(refresh, 15000);
        }
      }
    }
    if (!upload) void refresh();
    return () => {
      clearTimeout(expiry);
      stopped = true;
      clearTimeout(timer);
    };
  }, [upload]);
  const interrupted = active && !active.submitted &&
    ["waiting", "uploading"].includes(active.phase);
  const matches = !!file && file.size === active?.bytes;
  async function start() {
    if (!file || upload || (active && (!interrupted || !matches))) return;
    setUpload("Waiting for relativserver…");
    setError("");
    try {
      let job: Job =
        active ??
        (await request("", {
          bytes: file.size,
          spec: { ...spec, auto: spec.riv ? true : auto },
        }));
      setUploadTarget({ file, id: job.id });
      for (let n = 0; job.phase === "waiting" && n < 60; n++) {
        await pause(3000);
        const data = await request();
        job = data.jobs.find((j: Job) => j.id === job.id) ?? job;
      }
      if (job.phase !== "uploading")
        throw Error("Worker busy. Retry when ready.");
      await uploadParts(file, job.id, request, setUpload);
      await request("", { submit: job.id });
      setUploadTarget(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setUpload("");
    }
  }
  const resume =
    interrupted &&
    matches &&
    uploadTarget?.id === active.id &&
    uploadTarget?.file === file;
  if (closed)
    return children ? (
      <p>
        LOQ testing has ended. <a href="/dashboard">Back to dashboard</a>
      </p>
    ) : null;
  const invalid =
    !file ||
    duration > 300 ||
    duration < 0.3 ||
    file.size > 268435456 ||
    (!auto && (!spec.lines.length || sample));
  return (
    <>
      {children?.(start, !!upload, offline || invalid || (!!active && !resume))}
      <div className={children ? "text-xs text-[#a5aeaa] space-y-2" : s.memory}>
        {children ? (
          <p role="status">
            {upload ||
              "LOQ · 1080p · Up to 5 min / 256 MiB · Until 2:30 am IST, 29 Dec"}
          </p>
        ) : (
          <>
            <h2>Export MP4</h2>
            <p>
              Until 2:30 am IST, 29 Dec · LOQ · 1080p at 30 fps · 5 min or 256
              MiB max. Free clips go first.
            </p>
            {!spec.riv && (
              <>
                <select
                  aria-label="Export timing"
                  value={auto ? "auto" : "script"}
                  onChange={(e) => setAuto(e.target.value === "auto")}
                  disabled={!!upload || !!active}
                >
                  <option value="auto">
                    Auto · GPU speech and local direction
                  </option>
                  <option value="script">Script · {director}</option>
                </select>
                <p>
                  {auto
                    ? "Whisper replaces the sample and times captions to your speech."
                    : "Uses the current script and selected director. Replace the sample text first."}{" "}
                  Uses the current caption and motion settings.
                </p>
              </>
            )}
            <button
              className={s.save}
              disabled={
                !!upload ||
                offline ||
                disabled ||
                invalid ||
                (!!active && !resume)
              }
              onClick={start}
            >
              {upload ||
                (active
                  ? resume
                    ? "Retry upload"
                    : "Job in progress"
                  : spec.riv === "narrate"
                    ? "Create video"
                    : "Upload and render")}
            </button>
            <p>
              Uploads private media only when you click. Keep this tab open
              during upload. Downloads expire after one hour or when the session
              ends.
            </p>
          </>
        )}
        {file &&
          (duration > 300 || file.size > 268435456 || duration < 0.3) && (
            <p role="alert">
              Choose a recording between 0.3 seconds and 5 minutes, up to 256
              MiB.
            </p>
          )}
        {interrupted && !upload && (
          <div>
            <p>Upload incomplete. Reattach the original recording ({active.bytes.toLocaleString()} bytes) to retry with the original edit settings. Uploads expire after 30 minutes.</p>
            {(children || !resume) && (
              <button type="button" className="rounded-md bg-[#34d399] px-3 py-2 text-black disabled:opacity-50"
                disabled={!matches || offline || disabled} onClick={start}>
                Retry upload
              </button>
            )}
          </div>
        )}
        {offline && <p role="alert">Temporary export session unavailable.</p>}
        {error && <p role="alert">{error}</p>}
        {jobs.map((j) => (
          <div key={j.id} aria-live="polite">
            <p>
              {j.phase === "uploading" ? (j.submitted ? "Queued for rendering" : "Awaiting upload") : j.detail} · {j.id.slice(0, 6)}
            </p>
            {j.transcript?.[0]?.direction && (
              <p>
                <strong>{j.transcript[0].direction}</strong>
              </p>
            )}
            {j.download && (
              <div className={s.buttons}>
                <a
                  className={
                    children ? "bg-[#34d399] text-black font-medium" : s.save
                  }
                  style={{ padding: "8px 12px", borderRadius: 6 }}
                  href={j.download}
                  referrerPolicy="no-referrer"
                >
                  Download MP4
                </a>
                {spec.riv && j.transcript && (
                  <details>
                    <summary>View script</summary>
                    <p>{j.transcript.map((l) => l.text).join(" ")}</p>
                    <button
                      onClick={() =>
                        onTranscript(j.transcript!.map((l) => l.text).join(" "))
                      }
                    >
                      Reuse in Faceless
                    </button>
                  </details>
                )}
                {!spec.riv && j.transcript && j.transcript.length <= 24 && (
                  <button
                    onClick={() => {
                      onTranscript(
                        j
                          .transcript!.map(
                            (l, i) => "[" + (i ? l.start : 0) + "] " + l.text,
                          )
                          .join("\n"),
                      );
                      setAuto(false);
                    }}
                  >
                    Use transcript
                  </button>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
