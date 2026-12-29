// Server only. Keep the free model order and voice mapping aligned with deploy/playground/riv.py.
const models = [
  "heygen/heygen-voice-1-turbo:free",
  "inworld/inworld-tts-2-flash-realtime:free",
  "inworld/inworld-tts-2-realtime:free",
] as const;
const names = [
  "HeyGen Voice Turbo",
  "Inworld Realtime TTS-2 Flash",
  "Inworld Realtime TTS-2",
];
export const voices = [
  "bram",
  "nadine",
  "tabitha",
  "gareth",
  "noelle",
  "meredith",
  "sabrina",
  "lucian",
  "weston",
  "vincent",
];
const rate = 44100;
const limit = 300 * rate * 2;
const maxJson = Math.ceil((limit * 4) / 3) + 1_000_000;
type Speech = { pcm: Buffer; starts: number[] };

function decode(data: unknown) {
  if (
    typeof data !== "string" ||
    !data ||
    data.length % 4 ||
    !/^[a-zA-Z0-9+/]+={0,2}$/.test(data)
  )
    throw Error("Invalid audio");
  return Buffer.from(data, "base64");
}

async function heygen(
  script: string,
  voice: string,
  key: string,
  signal: AbortSignal,
): Promise<Speech> {
  const res = await fetch("https://openrouter.ai/api/v1/audio/speech", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + key,
    },
    body: JSON.stringify({
      model: models[0],
      voice,
      input: script,
      response_format: "pcm",
      timestamp_granularities: ["word"],
      provider: { allow_fallbacks: false },
    }),
    signal,
    redirect: "error",
    cache: "no-store",
  });
  if (
    !res.ok ||
    !res.body ||
    Number(res.headers.get("content-length")) > maxJson
  ) {
    await res.body?.cancel().catch(() => {});
    throw Error("HeyGen unavailable");
  }
  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > maxJson) {
      await reader.cancel().catch(() => {});
      throw Error("Speech too long");
    }
    chunks.push(value);
  }
  const data = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (!data || typeof data !== "object" || data.error)
    throw Error("HeyGen failed");
  const starts: number[] = [];
  if (Array.isArray(data.words)) {
    for (const item of data.words) {
      const word = item?.word ?? item?.text;
      if (
        typeof word === "string" &&
        word.trim() &&
        typeof item?.start === "number" &&
        Number.isFinite(item.start)
      )
        starts.push(item.start);
    }
  }
  return { pcm: decode(data.audio), starts };
}

// Node 26's bundled Undici accepts WebSocketInit.headers. DOM lib types only cover browser protocols.
const connect = (url: string, key: string) => {
  const Socket = globalThis.WebSocket as unknown as new (
    url: string,
    options: { headers: Record<string, string> },
  ) => WebSocket;
  return new Socket(url, { headers: { Authorization: "Bearer " + key } });
};

function realtime(
  model: (typeof models)[1] | (typeof models)[2],
  script: string,
  voice: string,
  key: string,
  signal: AbortSignal,
): Promise<Speech> {
  if (model !== models[1] && model !== models[2]) {
    return Promise.reject(Error("Unsupported realtime model"));
  }
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const ws = connect(
      "wss://openrouter.ai/api/alpha/realtime?model=" + model,
      key,
    );
    const chunks: Buffer[] = [];
    const starts: number[] = [];
    let bytes = 0,
      finished = false,
      received = 0;
    function finish(ok = false) {
      if (finished) return;
      finished = true;
      signal.removeEventListener("abort", abort);
      if (ok) resolve({ pcm: Buffer.concat(chunks), starts });
      else reject(Error("Realtime speech incomplete"));
      try {
        ws.close();
      } catch {
        // Ignore close errors if the socket is already closed or closing.
      }
    }
    const abort = () => finish();
    signal.addEventListener("abort", abort, { once: true });
    if (signal.aborted) {
      finish();
      return;
    }
    ws.onerror = abort;
    ws.onclose = abort;
    ws.onopen = () => {
      if (finished) return;
      try {
        ws.send(
          JSON.stringify({
            create: {
              voiceId: voice,
              timestampType: "WORD",
              audioConfig: { audioEncoding: "PCM", sampleRateHertz: rate },
            },
          }),
        );
        let text = script;
        while (text) {
          let end =
            text.length <= 2000
              ? text.length
              : text.lastIndexOf(" ", 1999) + 1 || 2000;
          if (end < text.length && /[\uD800-\uDBFF]/.test(text[end - 1])) end--;
          ws.send(JSON.stringify({ sendText: { text: text.slice(0, end) } }));
          text = text.slice(end);
        }
        ws.send(JSON.stringify({ flushContext: {} }));
      } catch {
        finish();
      }
    };
    ws.onmessage = (event) => {
      if (finished) return;
      try {
        if (
          typeof event.data !== "string" ||
          event.data.length > 4 * 1024 * 1024 ||
          (received += event.data.length) > maxJson + 3_000_000
        )
          return finish();
        const { result, error } = JSON.parse(event.data);
        if (error || result?.status?.code) return finish();
        const chunk = result?.audioChunk;
        if (chunk) {
          const pcm = decode(chunk.audioContent);
          bytes += pcm.length;
          if (bytes > limit) return finish();
          chunks.push(pcm);
          const alignment = chunk.timestampInfo?.wordAlignment;
          if (Array.isArray(alignment?.words)) {
            const times = Array.isArray(alignment.wordStartTimeSeconds)
              ? alignment.wordStartTimeSeconds
              : [];
            for (const [i, word] of alignment.words.entries()) {
              const token = typeof word === "string" ? word.trim() : "";
              if (token && !/^[\p{P}\p{S}]+$/u.test(token))
                starts.push(times[i]);
            }
          }
        }
        if (
          result &&
          typeof result === "object" &&
          Object.hasOwn(result, "flushCompleted") &&
          result.flushCompleted !== false
        )
          finish(true);
      } catch {
        finish();
      }
    };
  });
}

const paidVoiceMap: Record<string, string> = {
  bram: "onyx",
  gareth: "ash",
  lucian: "echo",
  weston: "fable",
  vincent: "ballad",
  nadine: "coral",
  tabitha: "sage",
  noelle: "nova",
  meredith: "shimmer",
  sabrina: "alloy",
};

function mapPaidVoice(voice: string): string {
  return paidVoiceMap[voice] ?? "alloy";
}

function resamplePcm16Mono(
  pcm: Buffer,
  fromRate: number,
  toRate: number,
): Buffer {
  if (fromRate === toRate) return pcm;
  const inSamples = pcm.length >> 1;
  if (inSamples < 2) return Buffer.alloc(0);
  const outSamples = Math.max(1, Math.round((inSamples * toRate) / fromRate));
  const out = Buffer.allocUnsafe(outSamples * 2);
  const ratio = (inSamples - 1) / Math.max(1, outSamples - 1);
  for (let i = 0; i < outSamples; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = pcm.readInt16LE(idx * 2);
    const s1 = idx + 1 < inSamples ? pcm.readInt16LE((idx + 1) * 2) : s0;
    const sample = Math.max(
      -32768,
      Math.min(32767, Math.round(s0 + (s1 - s0) * frac)),
    );
    out.writeInt16LE(sample, i * 2);
  }
  return out;
}

function parsePaidSampleRate(res: Response): number {
  const headerRate = Number(res.headers.get("x-sample-rate"));
  if (
    Number.isFinite(headerRate) &&
    headerRate >= 8000 &&
    headerRate <= 96000
  ) {
    return Math.round(headerRate);
  }
  const ctMatch = res.headers.get("content-type")?.match(/rate=(\d{4,6})/i);
  if (ctMatch) {
    const parsed = Number(ctMatch[1]);
    if (Number.isFinite(parsed) && parsed >= 8000 && parsed <= 96000) {
      return Math.round(parsed);
    }
  }
  // OpenAI gpt-4o-mini-tts PCM output is 24,000 Hz mono 16-bit signed LE PCM.
  return 24000;
}

async function openAiFallback(
  script: string,
  voice: string,
  key: string,
  signal: AbortSignal,
): Promise<Buffer> {
  const model =
    process.env.OPENROUTER_TTS_PAID_MODEL?.trim() || "openai/gpt-4o-mini-tts";
  const res = await fetch("https://openrouter.ai/api/v1/audio/speech", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + key,
    },
    body: JSON.stringify({
      model,
      input: script,
      voice: mapPaidVoice(voice),
      response_format: "pcm",
    }),
    signal,
    redirect: "error",
    cache: "no-store",
  });
  if (!res.ok || !res.body) {
    await res.body?.cancel().catch(() => {});
    throw Error("Paid fallback unavailable");
  }
  const contentType = res.headers.get("content-type")?.toLowerCase() ?? "";
  const isJson = contentType.includes("application/json");
  const maxBytes = isJson ? maxJson : limit;
  const declared = Number(res.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > maxBytes) {
    await res.body.cancel().catch(() => {});
    throw Error("Speech too long");
  }
  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > maxBytes) {
      await reader.cancel().catch(() => {});
      throw Error("Speech too long");
    }
    chunks.push(value);
  }
  const rawBuf = Buffer.concat(chunks);
  let pcm = rawBuf;
  if (isJson) {
    const data = JSON.parse(rawBuf.toString("utf8"));
    if (!data || typeof data !== "object" || data.error) {
      throw Error("Paid fallback failed");
    }
    pcm = decode(data.audio);
  }
  const sourceRate = parsePaidSampleRate(res);
  if (
    pcm.length % 2 ||
    pcm.length < sourceRate * 2 * 0.3 ||
    pcm.length > sourceRate * 2 * 300 ||
    !pcm.some((v) => v !== 0) ||
    pcm.toString("ascii", 0, 4) === "RIFF"
  ) {
    throw Error("Invalid paid fallback audio");
  }
  return resamplePcm16Mono(pcm, sourceRate, rate);
}

function wav(pcm: Buffer) {
  const header = Buffer.alloc(44);
  header.write("RIFF", 0);
  header.writeUInt32LE(36 + pcm.length, 4);
  header.write("WAVEfmt ", 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(rate, 24);
  header.writeUInt32LE(rate * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36);
  header.writeUInt32LE(pcm.length, 40);
  let offset = 0;
  // Stream the verified result so long clips do not need a single large response payload.
  return new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(header);
    },
    pull(controller) {
      controller.enqueue(pcm.subarray(offset, offset + 65536));
      offset += 65536;
      if (offset >= pcm.length) controller.close();
    },
  });
}

export async function narrate(
  script: string,
  voice: string,
  key: string,
  request: AbortSignal,
  allowPaidFallback = false,
) {
  for (const [index, model] of models.entries()) {
    if (request.aborted) break;
    const signal = AbortSignal.any([
      request,
      AbortSignal.timeout(index === 0 ? 25000 : 42000),
    ]);
    const speaker =
      model === models[0]
        ? voice
        : ["bram", "gareth", "lucian", "weston", "vincent"].includes(voice)
          ? "Dennis"
          : "Ashley";
    try {
      const { pcm, starts } =
        model === models[0]
          ? await heygen(script, speaker, key, signal)
          : await realtime(model, script, speaker, key, signal);
      signal.throwIfAborted();
      if (
        pcm.length % 2 ||
        pcm.length < rate * 2 * 0.3 ||
        pcm.length > limit ||
        !pcm.some((v) => v !== 0) ||
        pcm.toString("ascii", 0, 4) === "RIFF"
      )
        continue;
      const headers = new Headers({
        "Content-Type": "audio/wav",
        "Cache-Control": "private, no-store",
        "X-Riv-Voice": names[index] + " Free / " + speaker,
      });
      const words = script.trim() ? script.trim().split(/\s+/) : [];
      // Omit incomplete or malformed timing rather than presenting estimated boundaries as provider data.
      if (
        starts.length > 0 &&
        starts.length === words.length &&
        starts.length <= 650 &&
        starts.every(
          (t, i) =>
            Number.isFinite(t) &&
            t >= 0 &&
            t < pcm.length / (2 * rate) &&
            (!i || t > starts[i - 1]),
        )
      ) {
        headers.set(
          "X-Riv-Timing-Ms",
          starts.map((t) => Math.round(t * 1000)).join(","),
        );
      }
      return new Response(wav(pcm), { headers });
    } catch {
      // Never return provider bodies or combine fragments from different narrators.
    }
  }
  const paidFallbackRaw =
    process.env.OPENROUTER_TTS_PAID_FALLBACK?.trim().toLowerCase() ?? "";
  const paidEnabled =
    allowPaidFallback &&
    !request.aborted &&
    ["1", "true", "on", "yes"].includes(paidFallbackRaw);
  if (paidEnabled) {
    const signal = AbortSignal.any([request, AbortSignal.timeout(35000)]);
    try {
      const pcm = await openAiFallback(script, voice, key, signal);
      signal.throwIfAborted();
      if (
        pcm.length % 2 === 0 &&
        pcm.length >= rate * 2 * 0.3 &&
        pcm.length <= limit &&
        pcm.some((v) => v !== 0)
      ) {
        const headers = new Headers({
          "Content-Type": "audio/wav",
          "Cache-Control": "private, no-store",
          "X-Riv-Voice": `${voice} / OpenAI Fallback`,
          "X-Riv-Paid-Fallback": "1",
        });
        return new Response(wav(pcm), { headers });
      }
    } catch {
      // Fall through to concise 502 without leaking provider details.
    }
  }
  return Response.json(
    {
      error: paidEnabled
        ? "Narration providers are unavailable. Retry later or use a recording."
        : "All three free narrators are unavailable. Retry later or use a recording.",
    },
    { status: 502 },
  );
}
