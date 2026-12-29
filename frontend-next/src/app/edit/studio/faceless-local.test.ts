import { expect, it } from "vitest";
import { importIllustration, importVoice, monoWav } from "./faceless-local";

it("downmixes stereo and writes the 44.1k mono PCM16 header used by the sound mixer", () => {
  const left = new Float32Array([1, -1, 1]);
  const right = new Float32Array([1, -1, -1]);
  const audio = {
    sampleRate: 44100, duration: 1, length: 44100, numberOfChannels: 2,
    getChannelData: (index: number) => index === 0 ? left : right,
  } as AudioBuffer;
  const data = new DataView(monoWav(audio));
  expect(data.getUint32(24, true)).toBe(44100);
  expect(data.getUint16(22, true)).toBe(1);
  expect(data.getUint16(34, true)).toBe(16);
  expect(data.getUint32(36)).toBe(0x64617461);
  expect(data.getUint32(40, true)).toBe(88200);
  expect(data.getInt16(44, true)).toBe(32767);
  expect(data.getInt16(46, true)).toBe(-32767);
  expect(data.getInt16(48, true)).toBe(0);
  expect(() => monoWav({ ...audio, duration: 301 })).toThrow(/5 minutes/);
});

it("rejects unsupported files before decoding", async () => {
  const signal = new AbortController().signal;
  const file = new File(["<svg/>"], "image.svg", { type: "image/svg+xml" });
  await expect(importIllustration(file, signal)).rejects.toThrow(/JPG/);
  await expect(importVoice(file, signal)).rejects.toThrow(/WAV/);
});
