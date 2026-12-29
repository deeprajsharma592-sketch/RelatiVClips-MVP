import {
  ALL_FORMATS,
  Input,
  BlobSource,
  Output,
  Mp4OutputFormat,
  BufferTarget,
  CanvasSink,
  CanvasSource,
  AudioBufferSource,
  canEncodeAudio,
} from "mediabunny";
import { duration, lengthOf, paint, type Shot } from "./cut";
import type { FacelessShotTiming, FacelessStoryPlan } from "./faceless-story";
import { findTimingAtTime, paintFaceless2D } from "./faceless-2d";

export type StoryboardEncodeBundle = {
  plan: FacelessStoryPlan;
  timings: FacelessShotTiming[];
  images: Map<string, HTMLImageElement>;
};

export async function encode(
  file: File,
  shots: Shot[],
  progress: (p: number) => void,
  signal: AbortSignal,
  storyboard?: StoryboardEncodeBundle,
) {
  if (!shots.length) throw Error("No scenes to export.");
  const total = duration(shots);
  if (!(total > 0)) throw Error("No scenes to export.");
  const input = new Input({
    formats: ALL_FORMATS,
    source: new BlobSource(file),
  });
  const target = new BufferTarget();
  const output = new Output({ format: new Mp4OutputFormat(), target });
  let canceling: Promise<void> | undefined;
  const abort = () => {
    if (output.state === "started") canceling = output.cancel();
  };
  signal.addEventListener("abort", abort, { once: true });
  try {
    signal.throwIfAborted();
    const track = await input.getPrimaryVideoTrack();
    const isWav =
      file.type === "audio/wav" ||
      file.type === "audio/x-wav" ||
      /\.wav$/i.test(file.name);
    const narrated = isWav;
    if (!narrated && (!track || !(await track.canDecode())))
      throw Error("This browser cannot decode this video. Try H.264 MP4.");
    const sink =
      track && !narrated ? new CanvasSink(track, { poolSize: 2 }) : null;
    const width = track?.displayWidth || 1080;
    const height = track?.displayHeight || 1920;
    const canvas = document.createElement("canvas"),
      scale = Math.min(
        1,
        1920 / Math.max(width, height),
        1080 / Math.min(width, height),
      );
    canvas.width = Math.round((width * scale) / 2) * 2;
    canvas.height = Math.round((height * scale) / 2) * 2;
    const video = new CanvasSource(canvas, { codec: "avc", bitrate: 6000000 });
    output.addVideoTrack(video, { frameRate: 30 });
    let decoded: AudioBuffer | undefined, audio: AudioBufferSource | undefined;
    if ((await input.getPrimaryAudioTrack()) && shots.some((s) => !s.muted)) {
      if (!(await canEncodeAudio("aac")))
        throw Error(
          "AAC encoding unavailable. Use a browser with AAC support.",
        );
      decoded = await new OfflineAudioContext(2, 1, 48000).decodeAudioData(
        await file.arrayBuffer(),
      );
      audio = new AudioBufferSource({ codec: "aac", bitrate: 160000 });
      output.addAudioTrack(audio);
    }
    signal.throwIfAborted();
    await output.start();
    let offset = 0,
      frame = 0;
    for (const shot of shots) {
      signal.throwIfAborted();
      const end = offset + lengthOf(shot);
      if (audio && decoded) {
        const rate = decoded.sampleRate;
        const sampleCount = Math.round(end * rate) - Math.round(offset * rate);
        if (sampleCount > 0) {
          const samples = new AudioBuffer({
            length: sampleCount,
            numberOfChannels: decoded.numberOfChannels,
            sampleRate: rate,
          });
          if (!shot.muted) {
            const start = Math.max(0, Math.round(shot.start * rate));
            if (start < decoded.length) {
              const stop = Math.min(decoded.length, start + sampleCount);
              for (let c = 0; c < decoded.numberOfChannels; c++) {
                samples
                  .getChannelData(c)
                  .set(decoded.getChannelData(c).subarray(start, stop));
              }
            }
          }
          await audio.add(samples);
        }
      }
      const frameCount = Math.max(0, Math.ceil(end * 30 - 1e-9) - frame);
      const times = Array.from({ length: frameCount }, (_, i) =>
        Math.max(
          shot.start,
          Math.min(shot.end, shot.start + (frame + i) / 30 - offset),
        ),
      );
      if (!sink) {
        const ctx2d =
          storyboard && isWav && storyboard.timings.length > 0
            ? canvas.getContext("2d")
            : null;
        for (const t of times) {
          signal.throwIfAborted();
          if (ctx2d && storyboard) {
            const activeTiming =
              findTimingAtTime(storyboard.timings, t, shot.beatId) ??
              storyboard.timings[0];
            paintFaceless2D(ctx2d, {
              width: canvas.width,
              height: canvas.height,
              plan: storyboard.plan,
              timing: activeTiming,
              time: t,
              image: storyboard.images.get(activeTiming.frameId) ?? null,
            });
          } else {
            paint(canvas, canvas, shot, t);
          }
          await video.add(
            frame / 30,
            Math.max(1e-6, Math.min(1 / 30, total - frame / 30)),
          );
          if (++frame % 6 === 0) {
            progress(Math.min(99, Math.floor((frame / 30 / total) * 100)));
            await new Promise((resolve) => setTimeout(resolve, 0));
          }
        }
      } else {
        for await (const sample of sink.canvasesAtTimestamps(times)) {
          signal.throwIfAborted();
          const source =
            sample ??
            (await sink.getCanvas(
              Math.min(
                shot.end,
                shot.start + Math.min(0.05, lengthOf(shot) / 2),
              ),
            ));
          if (!source) throw Error("Could not decode a frame.");
          const t = Math.max(
            shot.start,
            Math.min(shot.end, shot.start + frame / 30 - offset),
          );
          paint(canvas, source.canvas, shot, t);
          await video.add(
            frame / 30,
            Math.max(1e-6, Math.min(1 / 30, total - frame / 30)),
          );
          frame++;
          if (frame % 6 === 0)
            progress(Math.min(99, Math.floor((frame / 30 / total) * 100)));
        }
      }
      offset = end;
    }
    signal.throwIfAborted();
    progress(99);
    await output.finalize();
    return new Blob([target.buffer!], { type: "video/mp4" });
  } catch (err) {
    signal.throwIfAborted();
    throw err;
  } finally {
    signal.removeEventListener("abort", abort);
    input.dispose();
    if (canceling) await canceling;
    else if (output.state === "started") await output.cancel();
  }
}
