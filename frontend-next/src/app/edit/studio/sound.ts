import type { Shot } from "./cut";
export type Mix = { music: number; effects: number };
export const defaultMix: Mix = { music: 45, effects: 55 };

export type BeatSfx =
  | "whoosh"
  | "hit"
  | "paper"
  | "tick"
  | "shutter"
  | "click"
  | "rise"
  | "pop";

export const BEAT_SFX_LIST: readonly BeatSfx[] = [
  "hit",
  "paper",
  "tick",
  "shutter",
  "whoosh",
  "rise",
  "pop",
  "click",
];

export interface BeatSfxCue {
  start: number;
  end?: number;
  sfx: BeatSfx;
  gain?: number;
}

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

function createRng(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 2147483648 - 1;
  };
}

function svfStep(
  x: number,
  cutoffHz: number,
  qFactor: number,
  sr: number,
  state: { lp: number; bp: number },
) {
  const fc = Math.max(20, Math.min(cutoffHz, sr * 0.35));
  const f = Math.min(0.68, 2 * Math.sin((Math.PI * fc) / sr));
  const damp = Math.max(0.45, 1 / Math.max(0.5, qFactor));
  const hp = x - state.lp - damp * state.bp;
  state.bp += f * hp;
  state.lp += f * state.bp;
  return { hp, bp: state.bp, lp: state.lp };
}

function finalizeSfxBuffer(
  buf: Float32Array,
  fadeInSamples: number,
  fadeOutSamples: number,
): Float32Array {
  const len = buf.length;
  for (let i = 0; i < len; i++) {
    let v = buf[i];
    if (!Number.isFinite(v)) v = 0;
    if (fadeInSamples > 0 && i < fadeInSamples) {
      v *= i / fadeInSamples;
    }
    if (fadeOutSamples > 0 && i >= len - fadeOutSamples) {
      v *= (len - 1 - i) / fadeOutSamples;
    }
    buf[i] = Math.max(-1, Math.min(1, v));
  }
  return buf;
}

export function synthesizeBeatSfxBuffer(
  sfx: BeatSfx,
  sampleRate = 44100,
): Float32Array {
  const sr =
    Number.isFinite(sampleRate) && sampleRate > 0
      ? Math.round(sampleRate)
      : rate;

  switch (sfx) {
    case "hit": {
      const dur = 0.32;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x1a2b3c4d);
      let phase = 0;
      let lp = 0;
      let crackLp = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const freq = 36 + 84 * Math.exp(-t / 0.042);
        phase += freq / sr;
        const sub = 0.78 * sine(phase) * Math.exp(-t / 0.095);
        const harm = 0.24 * sine(phase * 2) * Math.exp(-t / 0.042);
        const white = rand();
        lp += 0.24 * (white - lp);
        const hp = white - lp;
        crackLp += 0.55 * (hp - crackLp);
        const crack =
          0.58 * crackLp * Math.exp(-t / 0.011) +
          0.25 * sine(195 * t) * Math.exp(-t / 0.008);
        out[i] = Math.tanh((sub + harm + crack) * 1.15) * 0.88;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.0015 * sr),
        Math.round(0.025 * sr),
      );
    }

    case "paper": {
      const dur = 0.24;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x2b3c4d5e);
      const midSvf = { lp: 0, bp: 0 };
      let rustleLp = 0;
      const rustleAlpha = Math.min(0.95, (tau * 3100) / (tau * 3100 + sr));
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const white = rand();
        const mid = svfStep(white, 1650 + 550 * (t / dur), 1.4, sr, midSvf).bp;
        rustleLp += rustleAlpha * (white - rustleLp);
        const rustleHp = white - rustleLp;
        const env1 = Math.exp(-(((t - 0.052) / 0.036) ** 2));
        const env2 = 0.86 * Math.exp(-(((t - 0.142) / 0.046) ** 2));
        const crinkle =
          0.35 *
          (Math.exp(-Math.abs(t - 0.028) / 0.004) +
            Math.exp(-Math.abs(t - 0.062) / 0.005) +
            Math.exp(-Math.abs(t - 0.125) / 0.004) +
            Math.exp(-Math.abs(t - 0.158) / 0.005));
        const env = Math.min(1.25, env1 + env2) * (0.72 + 0.28 * crinkle);
        out[i] = Math.tanh((0.55 * mid + 0.48 * rustleHp) * env * 1.45) * 0.72;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.004 * sr),
        Math.round(0.02 * sr),
      );
    }

    case "tick": {
      const dur = 0.09;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x3c4d5e6f);
      let lp = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const metallic =
          0.52 * sine(1650 * t) * Math.exp(-t / 0.014) +
          0.34 * sine(3300 * t + 0.12) * Math.exp(-t / 0.0085) +
          0.12 * sine(4950 * t + 0.27) * Math.exp(-t / 0.0045);
        const white = rand();
        lp += 0.35 * (white - lp);
        const microClick = 0.42 * (white - lp) * Math.exp(-t / 0.0018);
        out[i] = Math.tanh((metallic + microClick) * 1.1) * 0.78;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.0005 * sr),
        Math.round(0.008 * sr),
      );
    }

    case "shutter": {
      const dur = 0.17;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x4d5e6f70);
      const svf = { lp: 0, bp: 0 };
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const bpNoise = svfStep(rand(), 2100, 1.1, sr, svf).bp;
        const stage1 =
          Math.exp(-t / 0.0075) * (0.62 * bpNoise + 0.35 * sine(2850 * t)) +
          Math.exp(-t / 0.012) * 0.34 * sine(380 * t);
        const t2 = t - 0.055;
        const stage2 =
          t2 >= 0
            ? Math.exp(-t2 / 0.0085) *
                (0.56 * bpNoise +
                  0.38 * sine(1980 * t2) +
                  0.22 * sine(3960 * t2)) +
              Math.exp(-t2 / 0.015) * 0.3 * sine(270 * t2)
            : 0;
        out[i] = Math.tanh((stage1 + stage2) * 1.15) * 0.82;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.0006 * sr),
        Math.round(0.012 * sr),
      );
    }

    case "whoosh": {
      const dur = 0.38;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x5e6f7081);
      const svf = { lp: 0, bp: 0 };
      let lpNoise = 0;
      let phase = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const u = t / dur;
        const bell = Math.sin(Math.PI * u) ** 1.6;
        const white = rand();
        lpNoise += 0.08 * (white - lpNoise);
        const cutoff =
          240 + 1350 * Math.sin(Math.PI * Math.pow(u, 0.82)) ** 1.5;
        const bp = svfStep(white, cutoff, 1.6, sr, svf).bp;
        const bodyFreq =
          125 + 190 * Math.sin(Math.PI * Math.pow(u, 0.85)) ** 1.3;
        phase += bodyFreq / sr;
        const airBody = 0.22 * sine(phase) * bell;
        out[i] =
          Math.tanh((0.88 * bp + 0.22 * lpNoise) * bell * 1.3 + airBody) * 0.78;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.012 * sr),
        Math.round(0.024 * sr),
      );
    }

    case "rise": {
      const dur = 0.62;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x6f708192);
      const svf = { lp: 0, bp: 0 };
      let phase = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const u = t / dur;
        const swell = Math.pow(u, 1.65) * (1 - 0.15 * Math.exp(-u * 12));
        const freq = 170 * Math.pow(720 / 170, Math.pow(u, 1.3));
        phase += freq / sr;
        const harmonics =
          0.42 * sine(phase) +
          0.22 * sine(phase * 1.5) +
          0.16 * sine(phase * 2.0);
        const cutoff = 420 * Math.pow(3400 / 420, u);
        const bp = svfStep(rand(), cutoff, 1.8, sr, svf).bp;
        const breath = 0.58 * bp * Math.pow(u, 1.4);
        out[i] = Math.tanh((harmonics * swell + breath) * 1.15) * 0.76;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.015 * sr),
        Math.round(0.02 * sr),
      );
    }

    case "pop": {
      const dur = 0.1;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x708192a3);
      let phase = 0;
      let lp = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const glide = 1 - Math.exp(-t / 0.014);
        const freq = 230 * Math.pow(640 / 230, glide);
        phase += freq / sr;
        const env = Math.exp(-t / 0.022);
        const tone = (0.76 * sine(phase) + 0.18 * sine(phase * 2)) * env;
        const white = rand();
        lp += 0.3 * (white - lp);
        const pluck = 0.16 * (white - lp) * Math.exp(-t / 0.0022);
        out[i] = Math.tanh((tone + pluck) * 1.1) * 0.82;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.0012 * sr),
        Math.round(0.01 * sr),
      );
    }

    case "click": {
      const dur = 0.045;
      const len = Math.max(1, Math.round(dur * sr));
      const out = new Float32Array(len);
      const rand = createRng(0x8192a3b4);
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const impulse =
          0.62 * sine(2400 * t) * Math.exp(-t / 0.0045) +
          0.2 * sine(4800 * t + 0.2) * Math.exp(-t / 0.0025);
        const transient = 0.48 * rand() * Math.exp(-t / 0.0014);
        out[i] = Math.tanh((impulse + transient) * 1.05) * 0.78;
      }
      return finalizeSfxBuffer(
        out,
        Math.round(0.0003 * sr),
        Math.round(0.005 * sr),
      );
    }
  }
}

export function playBeatSfx(
  ctx: AudioContext | null | undefined,
  sfx: BeatSfx,
  options?: { gain?: number; ducked?: boolean; when?: number },
): void {
  if (!ctx) return;
  const sampleRate = ctx.sampleRate || rate;
  const samples = synthesizeBeatSfxBuffer(sfx, sampleRate);
  const buffer = ctx.createBuffer(1, samples.length, sampleRate);
  if (typeof buffer.getChannelData === "function") {
    buffer.getChannelData(0).set(samples);
  } else if (typeof buffer.copyToChannel === "function") {
    buffer.copyToChannel(samples, 0);
  }
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  const gainNode = ctx.createGain();
  const baseGain =
    typeof options?.gain === "number" && Number.isFinite(options.gain)
      ? Math.max(0, options.gain)
      : 0.55;
  const effectiveGain = options?.ducked ? baseGain * 0.35 : baseGain;
  const now = ctx.currentTime ?? 0;
  const when =
    typeof options?.when === "number" && Number.isFinite(options.when)
      ? Math.max(now, options.when)
      : now;
  if (typeof gainNode.gain?.setValueAtTime === "function") {
    gainNode.gain.setValueAtTime(effectiveGain, when);
  }
  gainNode.gain.value = effectiveGain;
  source.connect(gainNode);
  gainNode.connect(ctx.destination);
  source.start(when);
}

// Work on the mono PCM16 copy returned by the narration route. Each scene is
// written at its source offset, while score time follows the edited timeline.
export async function mixNarration(
  file: File,
  shots: Shot[],
  mix: Mix,
  signal: AbortSignal,
  beatSfxCues?: readonly BeatSfxCue[],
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
  const beatSfxBuffers = new Map<BeatSfx, Float32Array>();
  if (fx && beatSfxCues && beatSfxCues.length > 0) {
    for (const cue of beatSfxCues) {
      if (!beatSfxBuffers.has(cue.sfx)) {
        beatSfxBuffers.set(cue.sfx, synthesizeBeatSfxBuffer(cue.sfx, rate));
      }
    }
  }
  const consumedBeatCueIndices = new Set<number>();
  const consumedBeatCueKeys = new Set<string>();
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
    const activeBeatCues: Array<{
      buffer: Float32Array;
      startSample: number;
      gain: number;
    }> = [];
    if (fx && beatSfxCues && beatSfxCues.length > 0) {
      if (shot.muted) {
        for (let ci = 0; ci < beatSfxCues.length; ci++) {
          const cue = beatSfxCues[ci];
          if (cue.start >= shot.start && cue.start < shot.end) {
            consumedBeatCueIndices.add(ci);
            consumedBeatCueKeys.add(`${cue.sfx}:${Math.round(cue.start * 1000)}`);
          }
        }
      } else {
        for (let ci = 0; ci < beatSfxCues.length; ci++) {
          if (consumedBeatCueIndices.has(ci)) continue;
          const cue = beatSfxCues[ci];
          if (cue.start >= shot.start - 0.01 && cue.start < shot.end) {
            consumedBeatCueIndices.add(ci);
            const dedupeKey = `${cue.sfx}:${Math.round(cue.start * 1000)}`;
            if (consumedBeatCueKeys.has(dedupeKey)) continue;
            consumedBeatCueKeys.add(dedupeKey);
            const buffer = beatSfxBuffers.get(cue.sfx);
            if (!buffer) continue;
            const gain =
              typeof cue.gain === "number" && Number.isFinite(cue.gain)
                ? Math.max(0, cue.gain)
                : 1;
            const startSample = Math.max(
              0,
              Math.round((cue.start - shot.start) * rate),
            );
            activeBeatCues.push({ buffer, startSample, gain });
          }
        }
      }
    }
    const runLegacyFx = activeBeatCues.length === 0 || Boolean(kind);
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
        effect = 0,
        beatEffect = 0;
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
        if (runLegacyFx) {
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
              (0.09 * white +
                0.102 * sine((kind === "clock" ? 1370 : 365) * x));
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
        for (let b = 0; b < activeBeatCues.length; b++) {
          const cue = activeBeatCues[b];
          const bi = i - cue.startSample;
          if (bi >= 0 && bi < cue.buffer.length) {
            beatEffect += cue.buffer[bi] * cue.gain;
          }
        }
      }
      const beatEdge = clamp((n - 1 - i) / 220);
      const layer =
        ((music * bed + fx * effect) * edge + fx * beatEffect * beatEdge) *
        (1 - 0.75 * duck);
      const headroom = Math.max(0, 0.92 - Math.abs(voice));
      samples[start + i] = Math.round(
        (voice + Math.max(-headroom, Math.min(headroom, layer))) * 32768,
      );
    }
    offset += n;
  }
  return new File([bytes], file.name, { type: file.type });
}
