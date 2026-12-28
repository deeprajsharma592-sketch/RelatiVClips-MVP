import { lengthOf, type Shot } from "./cut";

type Chunk = {
  timestamp: number;
  buffer: Pick<
    AudioBuffer,
    "sampleRate" | "numberOfChannels" | "getChannelData" | "length"
  >;
};
type Kind = "Silence" | "Low volume" | "Possible clipping";
type Finding = { kind: Kind; start: number; end: number };

// Score 100 ms windows across decoder packet boundaries. A single transient
// peak isn't enough to infer clipping. Levels here are RMS dBFS, not LUFS.
export async function scanAudio(
  chunks: AsyncIterable<Chunk>,
  start: number,
  end: number,
  offset: number,
  signal: AbortSignal,
) {
  const windows = Array.from({ length: Math.ceil((end - start) * 10) }, () => ({
    energy: 0,
    count: 0,
    peaks: 0,
  }));
  for await (const { buffer, timestamp } of chunks) {
    signal.throwIfAborted();
    const rate = buffer.sampleRate;
    const from = Math.max(0, Math.ceil((start - timestamp) * rate));
    const to = Math.min(buffer.length, Math.ceil((end - timestamp) * rate));
    for (let c = 0; c < buffer.numberOfChannels; c++) {
      const data = buffer.getChannelData(c);
      for (let i = from; i < to; i++) {
        const w =
          windows[Math.floor((timestamp - start + i / rate) * 10 + 1e-8)];
        if (!w) continue;
        w.count++;
        w.energy += data[i] * data[i];
        if (Math.abs(data[i]) >= 0.999) w.peaks++;
      }
    }
  }
  const runs: Finding[] = [];
  let incomplete = false;
  for (const [i, w] of windows.entries()) {
    const time = offset + i / 10;
    const stop = offset + Math.min(end - start, (i + 1) / 10);
    if (!w.count) {
      if (stop - time > 0.001) incomplete = true;
      continue;
    }
    const power = w.energy / w.count;
    const kind =
      w.peaks >= 3
        ? "Possible clipping"
        : power < 1e-5
          ? "Silence"
          : power < 1e-3
            ? "Low volume"
            : null;
    if (!kind) continue;
    const last = runs.at(-1);
    if (last?.kind === kind && Math.abs(last.end - time) < 0.0001)
      last.end = stop;
    else runs.push({ kind, start: time, end: stop });
  }
  return {
    incomplete,
    findings: runs.filter(
      (r) =>
        r.kind === "Possible clipping" ||
        r.end - r.start + 1e-6 >= Math.min(1, end - start),
    ),
  };
}

export function audioNotes(findings: Finding[], incomplete: boolean) {
  const notes: string[] = [];
  for (const kind of ["Silence", "Low volume", "Possible clipping"] as const) {
    const matches = findings.filter((f) => f.kind === kind);
    if (!matches.length) continue;
    const times = matches
      .slice(0, 3)
      .map((f) => f.start.toFixed(1) + "–" + f.end.toFixed(1) + "s");
    notes.push(
      kind +
        " at " +
        times.join(", ") +
        (matches.length > 3
          ? " and " + (matches.length - 3) + " more intervals"
          : "") +
        ".",
    );
  }
  if (incomplete)
    notes.push(
      "Some audio could not be checked. Listen through before sharing.",
    );
  if (!notes.length)
    notes.push(
      "No sustained silence, low volume or likely clipping detected in unmuted audio.",
    );
  return notes;
}

export async function reviewAudio(
  file: Blob,
  shots: Shot[],
  signal: AbortSignal,
  encoded: boolean,
) {
  signal.throwIfAborted();
  if (shots.every((s) => s.muted)) return ["Audio muted by edit."];
  try {
    const { Input, BlobSource, AudioBufferSink, ALL_FORMATS } = await import(
      "mediabunny"
    );
    const input = new Input({
      formats: ALL_FORMATS,
      source: new BlobSource(file),
    });
    try {
      const track = await input.getPrimaryAudioTrack();
      signal.throwIfAborted();
      if (!track) return ["No audio track found."];
      if (!(await track.canDecode()))
        return ["Audio codec unavailable for local review."];
      const sink = new AudioBufferSink(track);
      const findings: Finding[] = [];
      let offset = 0,
        incomplete = false;
      for (const shot of shots) {
        signal.throwIfAborted();
        const next = offset + lengthOf(shot);
        if (!shot.muted) {
          const start = encoded ? offset : shot.start;
          const end = encoded ? next : shot.end;
          const result = await scanAudio(
            sink.buffers(start, end),
            start,
            end,
            offset,
            signal,
          );
          findings.push(...result.findings);
          incomplete ||= result.incomplete;
        }
        offset = next;
      }
      signal.throwIfAborted();
      return audioNotes(findings, incomplete);
    } finally {
      input.dispose();
    }
  } catch {
    signal.throwIfAborted();
    return ["Audio review unavailable. Listen through before sharing."];
  }
}
