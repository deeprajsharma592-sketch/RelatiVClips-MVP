import { it, expect, vi } from "vitest";
import {
  mixNarration,
  defaultMix,
  BEAT_SFX_LIST,
  synthesizeBeatSfxBuffer,
  playBeatSfx,
  type BeatSfx,
  type BeatSfxCue,
} from "./sound";
import type { Shot } from "./cut";
import { matchingAsset } from "./assets";

function voice(value = 0) {
  const data = new ArrayBuffer(44 + 88200),
    h = new DataView(data);
  h.setUint32(24, 44100, true);
  h.setUint16(22, 1, true);
  h.setUint16(34, 16, true);
  h.setUint32(36, 0x64617461);
  new Int16Array(data, 44).fill(value);
  return new File([data], "voice.wav", { type: "audio/wav" });
}
const shot: Shot = {
  start: 0,
  end: 1,
  zoom: 1,
  muted: false,
  title: "",
  effect: "clock",
};
const signal = new AbortController().signal;
const pcm = async (file: File) => new Int16Array(await file.arrayBuffer(), 44);
it("keeps voice-only audio unchanged and cancels stale mixes", async () => {
  const file = voice();
  expect(
    await mixNarration(file, [shot], { music: 0, effects: 0 }, signal),
  ).toBe(file);
  await expect(
    mixNarration(file, [shot], defaultMix, AbortSignal.abort()),
  ).rejects.toThrow();
});
it("keeps muted sections silent, scores edited ranges and preserves the original", async () => {
  const file = voice(1234);
  const shots = [
    { ...shot, start: 0.5 },
    { ...shot, end: 0.25, muted: true },
  ];
  const samples = await pcm(
    await mixNarration(file, shots, defaultMix, signal),
  );
  expect(samples.slice(0, 11025).every((x) => x === 0)).toBe(true);
  expect(samples.slice(11025, 22050).every((x) => x === 1234)).toBe(true);
  expect(samples.slice(22050).some((x) => x !== 1234)).toBe(true);
  expect((await pcm(file)).every((x) => x === 1234)).toBe(true);
});
it("synthesizes distinct repeatable cues without overflowing loud speech", async () => {
  const render = async (effect: Shot["effect"]) =>
    pcm(
      await mixNarration(
        voice(),
        [{ ...shot, effect }],
        { effects: 100, music: 0 },
        signal,
      ),
    );
  const clock = await render("clock"),
    chip = await render("chip"),
    again = await render("clock");
  expect(clock.some((x, i) => x !== chip[i])).toBe(true);
  expect(clock.every((x, i) => x === again[i])).toBe(true);
  expect(
    (
      await pcm(await mixNarration(voice(32767), [shot], defaultMix, signal))
    ).every((x) => x === 32767),
  ).toBe(true);
});
it("matches concrete subjects without illustrating unrelated chips", () => {
  expect(
    ["deadline", "GPS", "processor", "wind energy", "DNA", "potato chips"].map(
      matchingAsset,
    ),
  ).toEqual(["clock", "satellite", "chip", "turbine", "helix", undefined]);
});
it("does not retrigger effects when changing captions inside one beat", async () => {
  const file = voice();
  const whole = await pcm(await mixNarration(file, [shot], defaultMix, signal));
  const split = await pcm(
    await mixNarration(
      file,
      [
        { ...shot, end: 0.5 },
        { ...shot, start: 0.5, title: "Next" },
      ],
      defaultMix,
      signal,
    ),
  );
  expect(whole.every((x, i) => x === split[i])).toBe(true);
});

it("synthesizes non-silent, finite, bounded, deterministic, pairwise-distinct buffers for all 8 BeatSfx cues", () => {
  expect(BEAT_SFX_LIST).toEqual([
    "hit",
    "paper",
    "tick",
    "shutter",
    "whoosh",
    "rise",
    "pop",
    "click",
  ]);
  const buffers = new Map<BeatSfx, Float32Array>();
  for (const sfx of BEAT_SFX_LIST) {
    const first = synthesizeBeatSfxBuffer(sfx, 44100);
    const second = synthesizeBeatSfxBuffer(sfx, 44100);
    expect(first).toBeInstanceOf(Float32Array);
    expect(first.length).toBeGreaterThan(0);
    expect(first.length).toBe(second.length);

    let peak = 0;
    let sumSq = 0;
    let allFinite = true;
    let allBounded = true;
    let allDeterministic = true;
    for (let i = 0; i < first.length; i++) {
      const sample = first[i];
      if (!Number.isFinite(sample)) allFinite = false;
      if (sample < -1 || sample > 1) allBounded = false;
      if (sample !== second[i]) allDeterministic = false;
      const abs = Math.abs(sample);
      if (abs > peak) peak = abs;
      sumSq += sample * sample;
    }
    expect(allFinite).toBe(true);
    expect(allBounded).toBe(true);
    expect(allDeterministic).toBe(true);
    const rms = Math.sqrt(sumSq / first.length);
    expect(peak).toBeGreaterThan(0.15);
    expect(rms).toBeGreaterThan(0.01);
    buffers.set(sfx, first);
  }

  // Every pair of cues must produce measurably distinct waveforms.
  for (let i = 0; i < BEAT_SFX_LIST.length; i++) {
    for (let j = i + 1; j < BEAT_SFX_LIST.length; j++) {
      const a = buffers.get(BEAT_SFX_LIST[i])!;
      const b = buffers.get(BEAT_SFX_LIST[j])!;
      const overlap = Math.min(a.length, b.length);
      let diffSq = 0;
      for (let k = 0; k < overlap; k++) {
        const d = a[k] - b[k];
        diffSq += d * d;
      }
      const rmsDiff = Math.sqrt(diffSq / overlap);
      expect(rmsDiff).toBeGreaterThan(0.02);
    }
  }
});

it("injects beatSfxCues on silence, ducks under active speech, avoids legacy double-whoosh, never clips, and respects muted/split shots", async () => {
  const pureShot: Shot = {
    start: 0,
    end: 1,
    zoom: 1,
    muted: false,
    title: "",
  };
  const cues: BeatSfxCue[] = [{ start: 0.1, sfx: "hit", gain: 1 }];
  const fxOnly = { music: 0, effects: 100 };

  // 1. Injects audible SFX on silence without legacy double-whoosh before cue onset.
  const silentOut = await pcm(
    await mixNarration(voice(0), [pureShot], fxOnly, signal, cues),
  );
  const preCuePeak = silentOut
    .slice(0, 4000)
    .reduce((m, x) => Math.max(m, Math.abs(x)), 0);
  expect(preCuePeak).toBe(0);
  const silentHitDelta = silentOut
    .slice(4410, 4410 + 14112)
    .reduce((acc, x) => acc + Math.abs(x), 0);
  expect(silentHitDelta).toBeGreaterThan(1_000_000);

  // 2. Ducks cleanly under active speech (added delta is strictly smaller than on silence).
  const speechLevel = 9000;
  const speechOut = await pcm(
    await mixNarration(voice(speechLevel), [pureShot], fxOnly, signal, cues),
  );
  const speechHitDelta = speechOut
    .slice(4410, 4410 + 14112)
    .reduce((acc, x) => acc + Math.abs(x - speechLevel), 0);
  expect(speechHitDelta).toBeGreaterThan(0);
  expect(speechHitDelta).toBeLessThan(silentHitDelta * 0.45);

  // 3. Never clips loud 32767 narration.
  const loudOut = await pcm(
    await mixNarration(voice(32767), [pureShot], fxOnly, signal, cues),
  );
  expect(loudOut.every((x) => x === 32767)).toBe(true);

  // 4. Keeps muted shots completely silent even when beatSfxCues fall inside them.
  const mutedOut = await pcm(
    await mixNarration(
      voice(2000),
      [{ ...pureShot, muted: true }],
      fxOnly,
      signal,
      cues,
    ),
  );
  expect(mutedOut.every((x) => x === 0)).toBe(true);

  // 5. Split caption shots never retrigger a beatSfxCue.
  const splitOut = await pcm(
    await mixNarration(
      voice(0),
      [
        { ...pureShot, end: 0.5, title: "Part 1" },
        { ...pureShot, start: 0.5, title: "Part 2" },
      ],
      fxOnly,
      signal,
      cues,
    ),
  );
  expect(splitOut.every((x, i) => x === silentOut[i])).toBe(true);
});

it("schedules Web Audio playback via playBeatSfx with optional ducking and handles falsy contexts", () => {
  expect(() => playBeatSfx(null, "pop")).not.toThrow();
  expect(() => playBeatSfx(undefined, "click")).not.toThrow();

  const createMockCtx = () => {
    const channelData: Float32Array[] = [];
    const sourceNode = {
      buffer: null as AudioBuffer | null,
      connect: vi.fn(),
      start: vi.fn(),
    };
    const gainNode = {
      gain: { value: 1, setValueAtTime: vi.fn() },
      connect: vi.fn(),
    };
    const destination = { id: "dest" } as unknown as AudioDestinationNode;
    const ctx = {
      sampleRate: 44100,
      currentTime: 1.5,
      destination,
      createBuffer: vi.fn((channels: number, length: number, sr: number) => {
        const data = new Float32Array(length);
        channelData.push(data);
        return {
          numberOfChannels: channels,
          length,
          sampleRate: sr,
          getChannelData: () => data,
        } as unknown as AudioBuffer;
      }),
      createBufferSource: vi.fn(() => sourceNode as unknown as AudioBufferSourceNode),
      createGain: vi.fn(() => gainNode as unknown as GainNode),
    } as unknown as AudioContext;
    return { ctx, sourceNode, gainNode, destination, channelData };
  };

  // Unducked playback with default gain (0.55)
  const unducked = createMockCtx();
  playBeatSfx(unducked.ctx, "shutter", { when: 2.25 });
  expect(unducked.ctx.createBuffer).toHaveBeenCalledTimes(1);
  expect(unducked.channelData[0].some((v) => Math.abs(v) > 0.1)).toBe(true);
  expect(unducked.sourceNode.buffer).not.toBeNull();
  expect(unducked.sourceNode.connect).toHaveBeenCalledWith(unducked.gainNode);
  expect(unducked.gainNode.connect).toHaveBeenCalledWith(unducked.destination);
  expect(unducked.gainNode.gain.value).toBeCloseTo(0.55, 5);
  expect(unducked.gainNode.gain.setValueAtTime).toHaveBeenCalledWith(0.55, 2.25);
  expect(unducked.sourceNode.start).toHaveBeenCalledWith(2.25);

  // Ducked playback scales gain cleanly (gain * 0.35)
  const ducked = createMockCtx();
  playBeatSfx(ducked.ctx, "pop", { gain: 0.8, ducked: true });
  expect(ducked.gainNode.gain.value).toBeCloseTo(0.8 * 0.35, 5);
  expect(ducked.gainNode.gain.value).toBeLessThan(0.8);
  expect(ducked.sourceNode.start).toHaveBeenCalledWith(1.5);
});
