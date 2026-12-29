import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { narrate } from "./riv-speech";
import { POST } from "@/app/api/edit/narration/route";

const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser }, rpc: async () => ({ data: true }) }),
}));

const pcm = Buffer.alloc(88200, 0x11);
const audio = pcm.toString("base64");
const fetchMock = vi.fn();
const sessions: FakeSocket[] = [];
const origin = "https://www.relativclips.com";
function request(
  body: unknown = {},
  host = origin,
  contentType = "application/json",
) {
  return new Request(origin + "/api/edit/narration", {
    method: "POST",
    headers: { origin: host, "content-type": contentType },
    body: JSON.stringify(body),
  });
}
let failCount = 0;
class FakeSocket {
  onopen = () => {};
  onclose = () => {};
  onmessage: (e: { data: string }) => void = () => {};
  messages: {
    create?: { voiceId: string };
    sendText?: { text: string };
    flushContext?: object;
  }[] = [];
  close = vi.fn();
  constructor(
    public url: string,
    public options: unknown,
  ) {
    sessions.push(this);
    queueMicrotask(() => this.onopen());
  }
  send(raw: string) {
    const data = JSON.parse(raw);
    this.messages.push(data);
    if (!data.flushContext) return;
    const chunk = (audioContent: string) => ({
      result: {
        audioChunk: {
          audioContent,
          timestampInfo: {
            wordAlignment: {
              words: ["Hello", " ", "world", "."],
              wordStartTimeSeconds: [0.01, 0.1, 0.25, 0.34],
            },
          },
        },
      },
    });
    if (failCount-- > 0) {
      this.onmessage({
        data: JSON.stringify(
          chunk(Buffer.alloc(30000, 0x22).toString("base64")),
        ),
      });
      this.onclose();
    } else {
      this.onmessage({ data: JSON.stringify(chunk(audio)) });
      this.onmessage({
        data: JSON.stringify({ result: { flushCompleted: {} } }),
      });
    }
  }
}
beforeEach(() => {
  sessions.length = 0;
  failCount = 0;
  getUser.mockResolvedValue({
    data: {
      user: {
        id: "tester",
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "yes",
      },
    },
  });
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("fetch", fetchMock);
  fetchMock
    .mockReset()
    .mockImplementation(
      async () => new Response("ZDR violation", { status: 404 }),
    );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
it("gates the request, limits input, and reports a missing key without contacting a provider", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "");
  vi.stubEnv("OPENROUTER_API_KEY", "");
  expect(
    (await POST(request({ script: "hi" }, "https://evil.example"))).status,
  ).toBe(403);
  getUser.mockResolvedValueOnce({ data: { user: null } });
  expect((await POST(request({ script: "hi" }))).status).toBe(403);
  for (const body of [
    { script: "x".repeat(3201) },
    { script: "x", voice: "other" },
    { script: "  " },
    { script: "\u0000" },
  ])
    expect((await POST(request(body))).status).toBe(400);
  expect((await POST(request({ script: "hi" }))).status).toBe(503);
  expect(fetchMock).not.toHaveBeenCalled();
  expect(sessions).toHaveLength(0);
});
it("uses the dedicated key, preserves the free model allowlist and returns 44.1kHz mono PCM", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "fixture");
  vi.stubEnv("OPENROUTER_API_KEY", "ignored");
  fetchMock.mockResolvedValue(
    Response.json({
      audio,
      words: [
        { word: "Hello", start: 0.01 },
        { text: "world", start: 0.25 },
      ],
    }),
  );
  const res = await POST(request({ script: "Hello world", model: "paid" }));
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
    model: "heygen/heygen-voice-1-turbo:free",
    voice: "bram",
    input: "Hello world",
    response_format: "pcm",
    timestamp_granularities: ["word"],
    provider: { allow_fallbacks: false },
  });
  expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe(
    "Bearer fixture",
  );
  expect(sessions).toHaveLength(0);
  expect(res.headers.get("X-Riv-Voice")).toContain("HeyGen Voice Turbo Free");
  expect(res.headers.get("X-Riv-Timing-Ms")).toBe("10,250");
  const wav = Buffer.from(await res.arrayBuffer());
  expect(wav.toString("ascii", 0, 4)).toBe("RIFF");
  expect(wav.readUInt32LE(24)).toBe(44100);
  expect(wav.readUInt16LE(22)).toBe(1);
  expect(wav.readUInt16LE(34)).toBe(16);
  expect(wav.readUInt32LE(40)).toBe(pcm.length);
  expect(wav.subarray(44).equals(pcm)).toBe(true);
  expect((await POST(request({ script: "Hello world" }))).status).toBe(429);
});
it.each([0, 1, 2])(
  "discards partial audio and falls through free Inworld voices with %s failures",
  async (failures) => {
    failCount = failures;
    const res = await narrate(
      "Hello world",
      "nadine",
      "fixture",
      new AbortController().signal,
    );
    expect(sessions.map((s) => s.url)).toEqual(
      [
        "wss://openrouter.ai/api/alpha/realtime?model=inworld/inworld-tts-2-flash-realtime:free",
        "wss://openrouter.ai/api/alpha/realtime?model=inworld/inworld-tts-2-realtime:free",
      ].slice(0, failures + 1),
    );
    for (const s of sessions) {
      expect(s.options).toEqual({
        headers: { Authorization: "Bearer fixture" },
      });
      expect(s.messages[0].create?.voiceId).toBe("Ashley");
      expect(s.close).toHaveBeenCalledTimes(1);
    }
    if (failures === 2) {
      expect(res.status).toBe(502);
      expect(await res.text()).not.toMatch(/fixture|ZDR|Hello|Bearer/);
    } else {
      expect(res.headers.get("X-Riv-Timing-Ms")).toBe("10,250");
      expect(res.headers.get("X-Riv-Voice")).toContain(
        failures ? "TTS-2 Free / Ashley" : "Flash Free / Ashley",
      );
      expect(
        Buffer.from(await res.arrayBuffer())
          .subarray(44)
          .equals(pcm),
      ).toBe(true);
    }
  },
);
it("rejects silence and sends one continuous realtime context for longer input", async () => {
  fetchMock.mockResolvedValue(
    Response.json({ audio: Buffer.alloc(88200).toString("base64") }),
  );
  const text = "Sentence. ".repeat(310).trim();
  const res = await narrate(
    text,
    "gareth",
    "fixture",
    new AbortController().signal,
  );
  const { messages } = sessions[0];
  expect(messages[0].create?.voiceId).toBe("Dennis");
  expect(messages.map((m) => m.sendText?.text ?? "").join("")).toBe(text);
  expect(messages.every((m) => (m.sendText?.text.length ?? 0) <= 2000)).toBe(
    true,
  );
  expect(messages.filter((m) => m.flushContext)).toHaveLength(1);
  expect(res.headers.has("X-Riv-Timing-Ms")).toBe(false);
});
it("does not start narration after cancellation", async () => {
  await narrate("hello", "bram", "fixture", AbortSignal.abort());
  expect(fetchMock).not.toHaveBeenCalled();
  expect(sessions).toHaveLength(0);
});
it("accepts json content-type with charset and whitespace parameters and rejects non-json", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "fixture");
  fetchMock.mockImplementation(() =>
    Promise.resolve(
      Response.json({
        audio,
        words: [
          { word: "Hello", start: 0.01 },
          { word: "world", start: 0.25 },
        ],
      }),
    ),
  );
  expect(
    (
      await POST(
        request({ script: "Hello world" }, origin, "text/plain; charset=utf-8"),
      )
    ).status,
  ).toBe(403);
  for (const [i, contentType] of [
    "application/json; charset=utf-8",
    "application/json ; charset=utf-8",
    "Application/JSON; charset=utf-8",
  ].entries()) {
    getUser.mockResolvedValueOnce({
      data: {
        user: {
          id: "tester-ct-" + i,
          email: "siddharthc050505@gmail.com",
          email_confirmed_at: "yes",
        },
      },
    });
    const res = await POST(
      request({ script: "Hello world" }, origin, contentType),
    );
    expect(res.status).toBe(200);
  }
});
it("filters standalone punctuation tokens like em-dash in Inworld wordAlignment", async () => {
  class PunctSocket extends FakeSocket {
    override send(raw: string) {
      const data = JSON.parse(raw);
      this.messages.push(data);
      if (!data.flushContext) return;
      this.onmessage({
        data: JSON.stringify({
          result: {
            audioChunk: {
              audioContent: audio,
              timestampInfo: {
                wordAlignment: {
                  words: ["Hello", "—", " ", "“", "world", "”", "…"],
                  wordStartTimeSeconds: [0.01, 0.1, 0.12, 0.2, 0.25, 0.4, 0.45],
                },
              },
            },
          },
        }),
      });
      this.onmessage({
        data: JSON.stringify({ result: { flushCompleted: {} } }),
      });
    }
  }
  vi.stubGlobal("WebSocket", PunctSocket);
  const res = await narrate(
    "Hello world",
    "nadine",
    "fixture",
    new AbortController().signal,
  );
  expect(res.status).toBe(200);
  expect(res.headers.get("X-Riv-Timing-Ms")).toBe("10,250");
  expect(
    Buffer.from(await res.arrayBuffer())
      .subarray(44)
      .equals(pcm),
  ).toBe(true);
});
it("omits malformed or non-monotonic timestamps cleanly without failing audio", async () => {
  for (const timing of [
    { words: ["Hello", "world"], wordStartTimeSeconds: [0.3, 0.1] },
    { words: ["Hello", "world"], wordStartTimeSeconds: [0.1, 0.1] },
    { words: ["Hello", "world"], wordStartTimeSeconds: [0.01, "0.25"] },
    { words: ["Hello", "world"], wordStartTimeSeconds: [0.01, 5.0] },
    { words: ["Hello", "world"], wordStartTimeSeconds: [-0.01, 0.25] },
    { words: ["Hello", "world"], wordStartTimeSeconds: [0.01] },
  ]) {
    class BadTimingSocket extends FakeSocket {
      override send(raw: string) {
        const data = JSON.parse(raw);
        this.messages.push(data);
        if (!data.flushContext) return;
        this.onmessage({
          data: JSON.stringify({
            result: {
              audioChunk: {
                audioContent: audio,
                timestampInfo: { wordAlignment: timing },
              },
            },
          }),
        });
        this.onmessage({
          data: JSON.stringify({ result: { flushCompleted: {} } }),
        });
      }
    }
    vi.stubGlobal("WebSocket", BadTimingSocket);
    const res = await narrate(
      "Hello world",
      "bram",
      "fixture",
      new AbortController().signal,
    );
    expect(res.status).toBe(200);
    expect(res.headers.has("X-Riv-Timing-Ms")).toBe(false);
    expect(
      Buffer.from(await res.arrayBuffer())
        .subarray(44)
        .equals(pcm),
    ).toBe(true);
  }
});
it("filters non-number start entries from HeyGen words while validating monotonicity", async () => {
  fetchMock.mockResolvedValueOnce(
    Response.json({
      audio,
      words: [
        { word: "Hello", start: 0.01 },
        { word: "—", start: null },
        { word: "pause", start: "0.15" },
        { text: "world", start: 0.25 },
      ],
    }),
  );
  const validRes = await narrate(
    "Hello world",
    "bram",
    "fixture",
    new AbortController().signal,
  );
  expect(validRes.status).toBe(200);
  expect(validRes.headers.get("X-Riv-Timing-Ms")).toBe("10,250");

  fetchMock.mockResolvedValueOnce(
    Response.json({
      audio,
      words: [
        { word: "Hello", start: 0.01 },
        { word: "world", start: "0.25" },
      ],
    }),
  );
  const partialRes = await narrate(
    "Hello world",
    "bram",
    "fixture",
    new AbortController().signal,
  );
  expect(partialRes.status).toBe(200);
  expect(partialRes.headers.has("X-Riv-Timing-Ms")).toBe(false);
  expect(
    Buffer.from(await partialRes.arrayBuffer())
      .subarray(44)
      .equals(pcm),
  ).toBe(true);

  fetchMock.mockResolvedValueOnce(
    Response.json({
      audio,
      words: [
        { word: "Hello", start: 0.3 },
        { word: "world", start: 0.1 },
      ],
    }),
  );
  const nonMonotonicRes = await narrate(
    "Hello world",
    "bram",
    "fixture",
    new AbortController().signal,
  );
  expect(nonMonotonicRes.status).toBe(200);
  expect(nonMonotonicRes.headers.has("X-Riv-Timing-Ms")).toBe(false);
});
it("handles realtime WebSocket errors, already-closed close throws, and mid-flight aborts", async () => {
  let attempt = 0;
  class ErrorThenSuccessSocket {
    onopen = () => {};
    onclose = () => {};
    onerror = () => {};
    onmessage: (e: { data: string }) => void = () => {};
    close = vi.fn(() => {
      throw Error("Already closed");
    });
    constructor() {
      attempt++;
      queueMicrotask(() => {
        if (attempt === 1) this.onerror();
        else this.onopen();
      });
    }
    send(raw: string) {
      const data = JSON.parse(raw);
      if (!data.flushContext) return;
      this.onmessage({
        data: JSON.stringify({
          result: { audioChunk: { audioContent: audio } },
        }),
      });
      this.onmessage({
        data: JSON.stringify({ result: { flushCompleted: {} } }),
      });
    }
  }
  vi.stubGlobal("WebSocket", ErrorThenSuccessSocket);
  const fallbackRes = await narrate(
    "Hello world",
    "bram",
    "fixture",
    new AbortController().signal,
  );
  expect(attempt).toBe(2);
  expect(fallbackRes.status).toBe(200);
  expect(fallbackRes.headers.get("X-Riv-Voice")).toContain("TTS-2 Free / Dennis");

  const controller = new AbortController();
  let abortAttempts = 0;
  class HangingSocket {
    onopen = () => {};
    onclose = () => {};
    onerror = () => {};
    onmessage = () => {};
    close = vi.fn(() => {
      throw Error("Already closed");
    });
    constructor() {
      abortAttempts++;
      queueMicrotask(() => controller.abort());
    }
    send() {}
  }
  vi.stubGlobal("WebSocket", HangingSocket);
  const abortedRes = await narrate("Hello world", "bram", "fixture", controller.signal);
  expect(abortAttempts).toBe(1);
  expect(abortedRes.status).toBe(502);
});
it("cleans up the active set after completion and enforces the 5s per-user throttle", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "fixture");
  let now = Date.now();
  const nowSpy = vi.spyOn(Date, "now").mockImplementation(() => now);
  try {
    getUser.mockResolvedValue({
      data: {
        user: {
          id: "tester-throttle",
          email: "siddharthc050505@gmail.com",
          email_confirmed_at: "yes",
        },
      },
    });
    let resolveHeygen!: (res: Response) => void;
    fetchMock.mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          resolveHeygen = resolve;
        }),
    );
    class FailRealtimeSocket extends FakeSocket {
      override send(raw: string) {
        const data = JSON.parse(raw);
        if (data.flushContext) this.onclose();
      }
    }
    vi.stubGlobal("WebSocket", FailRealtimeSocket);

    const inFlight = POST(request({ script: "Hello world" }));
    await vi.waitFor(() => expect(resolveHeygen).toBeTypeOf("function"));

    now += 6000;
    const concurrent = await POST(request({ script: "Hello world" }));
    expect(concurrent.status).toBe(429);

    resolveHeygen(new Response("down", { status: 503 }));
    expect((await inFlight).status).toBe(502);

    fetchMock.mockResolvedValueOnce(Response.json({ audio }));
    expect((await POST(request({ script: "Hello world" }))).status).toBe(200);

    now += 1000;
    expect((await POST(request({ script: "Hello world" }))).status).toBe(429);

    now += 4000;
    fetchMock.mockResolvedValueOnce(Response.json({ audio }));
    expect((await POST(request({ script: "Hello world" }))).status).toBe(200);
  } finally {
    nowSpy.mockRestore();
  }
});
it("trims leading and trailing whitespace before enforcing the 3,200-character limit", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "fixture");
  const core = "x".repeat(3200);
  fetchMock.mockResolvedValueOnce(Response.json({ audio }));
  getUser.mockResolvedValue({
    data: {
      user: {
        id: "tester-trimmed-3200",
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "yes",
      },
    },
  });
  const okRes = await POST(request({ script: `  \n${core}\t  ` }));
  expect(okRes.status).toBe(200);
  expect(JSON.parse(fetchMock.mock.calls[0][1].body).input).toBe(core);
  const tooLongRes = await POST(request({ script: `  ${"x".repeat(3201)}  ` }));
  expect(tooLongRes.status).toBe(400);
});
it("never spends on public narration even when cohort fallback is enabled", async () => {
  vi.stubEnv("OPENROUTER_TTS_API_KEY", "fixture");
  vi.stubEnv("OPENROUTER_TTS_PAID_FALLBACK", "1");
  vi.stubEnv("EDIT_PUBLIC_LAUNCH", "1");
  vi.stubEnv("EDIT_ALLOWED_EMAILS", "");
  getUser.mockResolvedValueOnce({
    data: { user: { id: "public-user", email: "public@example.com", email_confirmed_at: "yes" } },
  });
  failCount = 2;
  const res = await POST(request({ script: "Hello world" }));
  expect(res.status).toBe(502);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect((await res.json()).error).toContain("All three free narrators");
});

it("falls back to paid OpenAI TTS and resamples 24kHz PCM to 44.1kHz WAV when all free models fail", async () => {
  vi.stubEnv("OPENROUTER_TTS_PAID_FALLBACK", "1");
  vi.stubEnv("OPENROUTER_TTS_PAID_MODEL", "");
  class FailRealtimeSocket extends FakeSocket {
    override send(raw: string) {
      const data = JSON.parse(raw);
      if (data.flushContext) this.onclose();
    }
  }
  vi.stubGlobal("WebSocket", FailRealtimeSocket);

  // 0.5s of 24kHz mono 16-bit PCM sine wave (12,000 samples = 24,000 bytes)
  const srcRate = 24000;
  const srcSamples = srcRate / 2;
  const pcm24 = Buffer.alloc(srcSamples * 2);
  for (let i = 0; i < srcSamples; i++) {
    const val = Math.round(Math.sin((2 * Math.PI * 440 * i) / srcRate) * 12000);
    pcm24.writeInt16LE(val, i * 2);
  }

  fetchMock
    .mockResolvedValueOnce(new Response("down", { status: 404 })) // HeyGen free
    .mockResolvedValueOnce(
      new Response(pcm24, {
        status: 200,
        headers: { "content-type": "audio/pcm" },
      }),
    );

  const res = await narrate(
    "Hello world",
    "nadine",
    "fixture",
    new AbortController().signal,
    true,
  );
  expect(res.status).toBe(200);
  expect(res.headers.get("X-Riv-Voice")).toBe("nadine / OpenAI Fallback");
  expect(res.headers.get("X-Riv-Paid-Fallback")).toBe("1");
  expect(res.headers.has("X-Riv-Timing-Ms")).toBe(false);

  expect(fetchMock).toHaveBeenCalledTimes(2);
  const paidBody = JSON.parse(fetchMock.mock.calls[1][1].body);
  expect(paidBody).toEqual({
    model: "openai/gpt-4o-mini-tts",
    input: "Hello world",
    voice: "coral",
    response_format: "pcm",
  });

  const wav = Buffer.from(await res.arrayBuffer());
  expect(wav.toString("ascii", 0, 4)).toBe("RIFF");
  expect(wav.toString("ascii", 8, 12)).toBe("WAVE");
  expect(wav.readUInt32LE(24)).toBe(44100);
  expect(wav.readUInt16LE(22)).toBe(1);
  expect(wav.readUInt16LE(34)).toBe(16);
  // 0.5s at 44,100 Hz mono 16-bit = 22,050 samples = 44,100 bytes
  expect(wav.readUInt32LE(40)).toBe(44100);
  expect(wav.length).toBe(44 + 44100);
});
it.each([undefined, "", "unknown", "0", "false", "FALSE", "off", "no"])(
  "skips paid TTS fallback when OPENROUTER_TTS_PAID_FALLBACK=%s",
  async (flag) => {
    vi.stubEnv("OPENROUTER_TTS_PAID_FALLBACK", flag);
    class FailRealtimeSocket extends FakeSocket {
      override send(raw: string) {
        const data = JSON.parse(raw);
        if (data.flushContext) this.onclose();
      }
    }
    vi.stubGlobal("WebSocket", FailRealtimeSocket);

    const res = await narrate(
      "Hello world",
      "bram",
      "fixture",
      new AbortController().signal,
      true,
    );
    expect(res.status).toBe(502);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect((await res.json()).error).toContain("All three free narrators");
  },
);
