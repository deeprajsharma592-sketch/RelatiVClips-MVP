import type { Shot } from "./cut";
export type Mix = { music: number; effects: number };
export const defaultMix: Mix = { music: 45, effects: 55 };
const rate = 44100,
  tau = 2 * Math.PI;
const chords = [
  [146.83, 220, 329.63],
  [116.54, 174.61, 293.66],
  [130.81, 196, 329.63],
  [110, 164.81, 261.63],
];
const notes = [440, 659.25, 587.33, 880, 523.25, 440, 392, 329.63];
const sine = (phase: number) => Math.sin(tau * phase);
const clamp = (v: number) => Math.max(0, Math.min(1, v));

// Work on the mono PCM16 copy returned by the narration route. Each scene is
// written at its source offset, while score time follows the edited timeline.
export async function mixNarration(
  file: File,
  shots: Shot[],
  mix: Mix,
  signal: AbortSignal,
) {
  const music = clamp(mix.music / 100),
    fx = clamp(mix.effects / 100);
  if (!music && !fx) return file;
  const bytes = await file.arrayBuffer();
  signal.throwIfAborted();
  const header = new DataView(bytes);
  if (
    bytes.byteLength < 44 ||
    header.getUint32(24, true) !== rate ||
    header.getUint16(22, true) !== 1 ||
    header.getUint16(34, true) !== 16 ||
    header.getUint32(36) !== 0x64617461
  )
    throw Error("Unsupported narration format.");
  const samples = new Int16Array(bytes, 44);
  let offset = 0,
    duck = 0,
    noise = 0,
    seed = 14239;
  // A caption or camera change within a beat should not retrigger the cue.
  const cues: Shot[] = [];
  for (const shot of shots) {
    const prev = cues.at(-1);
    if (
      prev &&
      prev.end === shot.start &&
      prev.beat === shot.beat &&
      prev.effect === shot.effect &&
      prev.muted === shot.muted
    )
      prev.end = shot.end;
    else cues.push({ ...shot });
  }
  const opening = cues[0]?.effect;
  const pulseLength =
    opening === "helix" || opening === "turbine" || opening === "waterway"
      ? 0.8
      : opening === "chip" || opening === "network"
        ? 0.5
        : 0.625;
  for (const shot of cues) {
    const start = Math.round(shot.start * rate),
      end = Math.min(samples.length, Math.round(shot.end * rate));
    const n = end - start;
    const kind = shot.effect;
    const digital = ["network", "satellite", "chip"].includes(kind ?? "");
    const machine = ["assembly", "mechanism", "clock", "rail"].includes(
      kind ?? "",
    );
    const wind = ["turbine", "waterway", "city", "corridor"].includes(
      kind ?? "",
    );
    for (let i = 0; i < n; i++) {
      if ((i + offset) % 88200 === 0) {
        await new Promise((resolve) => setTimeout(resolve, 0));
        signal.throwIfAborted();
      }
      if (shot.muted) {
        samples[start + i] = 0;
        continue;
      }
      const voice = samples[start + i] / 32768;
      const target = clamp(Math.abs(voice) * 14);
      duck += (target - duck) * (target > duck ? 0.006 : 0.00013);
      const t = i / rate,
        global = (offset + i) / rate;
      const edge = clamp(Math.min(i, n - 1 - i) / 550);
      let bed = 0,
        effect = 0;
      if (music) {
        const bar = global / (4 * pulseLength),
          idx = Math.floor(bar),
          u = bar - idx;
        const chord = chords[idx % 4],
          pulse = global % pulseLength;
        const pad =
          0.021 * sine(chord[0] * global) +
          0.014 * sine(chord[1] * global) +
          0.01 * sine(chord[2] * global + 0.13 * sine(0.25 * global));
        bed =
          pad * Math.sin(Math.PI * u) ** 0.55 +
          0.023 *
            sine(notes[Math.floor(global / pulseLength) % 8] * pulse) *
            clamp(pulse * 180) *
            Math.exp(-6 * pulse);
      }
      if (fx) {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
        const white = seed / 2147483648 - 1;
        noise += 0.065 * (white - noise);
        const air = noise + 0.08 * white;
        if (t < 0.42) {
          const sweep = Math.sin((Math.PI * t) / 0.42) ** 2;
          effect +=
            0.18 * air * sweep +
            0.062 *
              Math.exp(-10 * t) *
              sine(58 * t + 2.2 * (1 - Math.exp(-28 * t)));
        }
        if (machine) {
          const step = kind === "clock" ? 1 : kind === "rail" ? 0.39 : 0.24;
          const x = t % step;
          effect +=
            Math.exp(-62 * x) *
            (0.09 * white + 0.102 * sine((kind === "clock" ? 1370 : 365) * x));
          if (kind === "rail") effect += 0.085 * noise + 0.013 * sine(84 * t);
        } else if (digital) {
          const x = t % 0.68;
          const hz =
            kind === "satellite" ? 880 : kind === "chip" ? 659.25 : 523.25;
          effect += 0.055 * clamp(x * 210) * Math.exp(-12 * x) * sine(hz * x);
        } else if (wind) {
          effect +=
            0.11 *
            noise *
            (0.7 + 0.3 * sine((kind === "turbine" ? 1.3 : 0.42) * t));
        } else if (kind === "helix" || kind === "spotlight") {
          effect += 0.044 * Math.exp(-3 * t) * sine(587.33 * t);
        }
      }
      const layer = (music * bed + fx * effect) * edge * (1 - 0.75 * duck);
      const headroom = Math.max(0, 0.92 - Math.abs(voice));
      samples[start + i] = Math.round(
        (voice + Math.max(-headroom, Math.min(headroom, layer))) * 32768,
      );
    }
    offset += n;
  }
  return new File([bytes], file.name, { type: file.type });
}
