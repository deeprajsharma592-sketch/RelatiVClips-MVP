import { it, expect, vi } from "vitest";
import { scanAudio, reviewAudio, audioNotes } from "./audio-review";
import { review } from "./inspect";

const signal = new AbortController().signal;
function packet(timestamp: number, ...channels: Float32Array[]) {
  return {
    timestamp,
    buffer: {
      sampleRate: 1000,
      length: channels[0].length,
      numberOfChannels: channels.length,
      getChannelData: (i: number) => channels[i],
    },
  };
}
const samples = (length: number, value = 0) =>
  new Float32Array(length).fill(value);

it("merges quiet windows across packets, crops source edges and reports edit time", async () => {
  async function* chunks() {
    yield packet(4.9, samples(570).fill(1, 0, 100));
    yield packet(5.47, samples(530));
    yield packet(6, samples(1000, 0.01));
    yield packet(7, samples(1100, 0.2).fill(-1, 400, 405).fill(1, 1000));
  }
  const { findings, incomplete } = await scanAudio(chunks(), 5, 8, 2, signal);
  expect(audioNotes(findings, incomplete)).toEqual([
    "Silence at 2.0–3.0s.",
    "Low volume at 3.0–4.0s.",
    "Possible clipping at 4.4–4.5s.",
  ]);
});
it("ignores brief pauses and isolated stereo peaks without phase cancellation", async () => {
  async function* chunks() {
    yield packet(0, samples(400));
    yield packet(
      0.4,
      samples(600, 0.2).fill(1, 0, 1),
      samples(600, -0.2).fill(-1, 0, 1),
    );
  }
  expect(await scanAudio(chunks(), 0, 1, 0, signal)).toEqual({
    findings: [],
    incomplete: false,
  });
});
it("distinguishes absent samples from digital silence", async () => {
  async function* chunks() {
    yield packet(0, samples(500, 0.2));
  }
  expect(await scanAudio(chunks(), 0, 2, 0, signal)).toEqual({
    findings: [],
    incomplete: true,
  });
});
const { buffers, dispose, track } = vi.hoisted(() => ({
  buffers: vi.fn(),
  dispose: vi.fn(),
  track: vi.fn(),
}));
vi.mock("mediabunny", () => ({
  Input: class {
    getPrimaryAudioTrack = track;
    dispose = dispose;
  },
  BlobSource: class {},
  ALL_FORMATS: [],
  AudioBufferSink: class {
    buffers = buffers;
  },
}));
const shot = { start: 6, end: 8, muted: false, title: "", zoom: 1 };
const shots = [{ ...shot, muted: true }, shot];
it.each([true, false])(
  "skips intentional mute and uses correct timebase for encoded=%s",
  async (encoded) => {
    track.mockResolvedValue({ canDecode: () => true });
    buffers.mockClear().mockImplementation(async function* (start: number) {
      yield packet(start, samples(2000));
    });
    expect(await reviewAudio(new Blob(), shots, signal, encoded)).toEqual([
      "Silence at 2.0–4.0s.",
    ]);
    expect(buffers.mock.calls).toEqual([encoded ? [2, 4] : [6, 8]]);
    expect(dispose).toHaveBeenCalled();
  },
);
it("handles missing tracks, unsupported audio, decoder failures and cancellation", async () => {
  const run = () => reviewAudio(new Blob(), shots, signal, false);
  track.mockResolvedValue(null);
  expect(await run()).toEqual(["No audio track found."]);
  track.mockResolvedValue({ canDecode: () => false });
  expect((await run())[0]).toContain("codec unavailable");
  track.mockRejectedValue(Error());
  expect((await run())[0]).toContain("review unavailable");
  await expect(
    reviewAudio(new Blob(), shots, AbortSignal.abort(), false),
  ).rejects.toMatchObject({ name: "AbortError" });
});
it("offers timecoded guidance without including frame data", () => {
  const frame = {
    time: 0,
    brightness: 100,
    contrast: 40,
    difference: 0,
    image: "private",
  };
  const notes = review([
    frame,
    { ...frame, time: 1.2, brightness: 245, difference: 110 },
  ]).join(" ");
  expect(notes).toContain("1.2s");
  expect(notes).toContain("title contrast");
  expect(notes).toContain("transition continuity");
  expect(notes).not.toContain("private");
});
