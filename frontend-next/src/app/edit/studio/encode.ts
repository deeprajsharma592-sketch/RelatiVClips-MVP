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
export async function encode(
  file: File,
  shots: Shot[],
  progress: (p: number) => void,
  signal: AbortSignal,
) {
  const input = new Input({
    formats: ALL_FORMATS,
    source: new BlobSource(file),
  });
  const target = new BufferTarget();
  const output = new Output({ format: new Mp4OutputFormat(), target });
  try {
    const track = await input.getPrimaryVideoTrack();
    if (!track || !(await track.canDecode()))
      throw Error("This browser cannot decode this video. Try H.264 MP4.");
    const sink = new CanvasSink(track, { poolSize: 2 });
    const canvas = document.createElement("canvas"),
      scale = Math.min(
        1,
        1920 / Math.max(track.displayWidth, track.displayHeight),
        1080 / Math.min(track.displayWidth, track.displayHeight),
      );
    canvas.width = Math.round((track.displayWidth * scale) / 2) * 2;
    canvas.height = Math.round((track.displayHeight * scale) / 2) * 2;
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
    await output.start();
    let offset = 0,
      frame = 0;
    const total = duration(shots);
    for (const shot of shots) {
      signal.throwIfAborted();
      const end = offset + lengthOf(shot);
      if (audio && decoded) {
        const samples = new AudioBuffer({
          length: Math.round(end * 48000) - Math.round(offset * 48000),
          numberOfChannels: decoded.numberOfChannels,
          sampleRate: 48000,
        });
        if (!shot.muted)
          for (let c = 0; c < decoded.numberOfChannels; c++) {
            const start = Math.round(shot.start * 48000);
            samples
              .getChannelData(c)
              .set(
                decoded
                  .getChannelData(c)
                  .subarray(start, start + samples.length),
              );
          }
        await audio.add(samples);
      }
      const times = Array.from(
        { length: Math.ceil(end * 30) - frame },
        (_, i) => shot.start + (frame + i) / 30 - offset,
      );
      for await (const sample of sink.canvasesAtTimestamps(times)) {
        signal.throwIfAborted();
        const source = sample ?? (await sink.getCanvas(shot.start + 0.05));
        if (!source) throw Error("Could not decode a frame.");
        paint(canvas, source.canvas, shot, shot.start + frame / 30 - offset);
        await video.add(frame / 30, Math.min(1 / 30, total - frame / 30));
        frame++;
        if (frame % 6 === 0)
          progress(Math.min(99, Math.floor((frame / 30 / total) * 100)));
      }
      offset = end;
    }
    await output.finalize();
    return new Blob([target.buffer!], { type: "video/mp4" });
  } finally {
    input.dispose();
    if (output.state === "started") await output.cancel();
  }
}
