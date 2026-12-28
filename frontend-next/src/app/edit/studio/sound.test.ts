import { it, expect } from "vitest";
import { mixNarration, defaultMix } from "./sound";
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
