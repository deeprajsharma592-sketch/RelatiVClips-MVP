import { afterEach, describe, expect, it, vi } from "vitest";
import { models } from "@/app/edit/playground/plan";
import { POST } from "./route";

const { from, getUser } = vi.hoisted(() => ({
  from: vi.fn(),
  getUser: vi.fn(),
}));

vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser }, from }),
}));

const origin = "https://www.relativclips.com";
const validScene = { start: 0, end: 12, title: "", zoom: 1, muted: false };
let userCounter = 0;

function nextUserId(label: string) {
  userCounter += 1;
  return `director-route-${label}-${userCounter}`;
}

function makeRequest(
  body: Record<string, unknown> | string = {},
  {
    reqOrigin = origin,
    contentType = "application/json",
  }: { reqOrigin?: string; contentType?: string | null } = {},
) {
  const headers: Record<string, string> = { origin: reqOrigin };
  if (contentType !== null) headers["content-type"] = contentType;
  const payload =
    typeof body === "string"
      ? body
      : JSON.stringify({
          prompt: "Reframe the opening shot",
          scene: validScene,
          context: "",
          playhead: 1,
          ...body,
        });
  return new Request(`${origin}/api/edit/director`, {
    method: "POST",
    headers,
    body: payload,
  });
}

function mockTester(
  id: string,
  overrides: Partial<{
    email: string;
    email_confirmed_at?: string;
    is_anonymous?: boolean;
  }> = {},
) {
  getUser.mockResolvedValue({
    data: {
      user: {
        id,
        email: "deeprajsharma592@gmail.com",
        email_confirmed_at: "2026-01-01T00:00:00Z",
        is_anonymous: false,
        ...overrides,
      },
    },
  });
}

function mockGateway(content: unknown, ok = true, status = 200) {
  vi.stubEnv("RIV_JARVISLABS_API_KEY", "jarvis-test");
  vi.stubEnv("AI_GATEWAY_API_KEY", "fixture");
  const send = vi.fn(async () =>
    ok
      ? Response.json({
          choices: [{ message: { content } }],
        })
      : new Response("upstream error", { status }),
  );
  vi.stubGlobal("fetch", send);
  return send;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("/api/edit/director origin, content-type, auth and header gates", () => {
  it("rejects mismatched origins and disallowed content-types with 403 before auth", async () => {
    const send = mockGateway(JSON.stringify({ reply: "ok", change: null }));

    const crossSite = await POST(
      makeRequest({}, { reqOrigin: "https://evil.example" }),
    );
    expect(crossSite.status).toBe(403);

    for (const contentType of [null, "text/plain", "multipart/form-data"]) {
      const badType = await POST(makeRequest({}, { contentType }));
      expect(badType.status).toBe(403);
    }

    expect(getUser).not.toHaveBeenCalled();
    expect(send).not.toHaveBeenCalled();
  });

  it("rejects unconfirmed, anonymous, or non-tester accounts with 403", async () => {
    const send = mockGateway(JSON.stringify({ reply: "ok", change: null }));

    for (const overrides of [
      { email_confirmed_at: undefined },
      { is_anonymous: true },
      { email: "not-a-tester@example.com" },
    ]) {
      mockTester(nextUserId("auth-deny"), overrides);
      const res = await POST(makeRequest());
      expect(res.status).toBe(403);
    }

    expect(send).not.toHaveBeenCalled();
  });

  it("accepts application/json with charset parameters", async () => {
    mockGateway(JSON.stringify({ reply: "Gentle push added", change: { effect: "push" } }));

    for (const contentType of [
      "application/json; charset=utf-8",
      "application/json;charset=UTF-8",
    ]) {
      mockTester(nextUserId("charset"));
      const res = await POST(makeRequest({}, { contentType }));
      expect(res.status).toBe(200);
      expect(await res.json()).toMatchObject({
        reply: "Gentle push added",
        change: { effect: "push" },
      });
    }
  });
});

describe("/api/edit/director payload limits and per-user throttling", () => {
  it("returns 413 when raw body exceeds 950KB or serialized input exceeds 12KB", async () => {
    mockTester(nextUserId("size-raw"));
    const send = mockGateway(JSON.stringify({ reply: "ok", change: null }));

    const hugeRaw = await POST(makeRequest("x".repeat(950001)));
    expect(hugeRaw.status).toBe(413);
    expect(await hugeRaw.json()).toEqual({ error: "Shorten your request." });

    mockTester(nextUserId("size-ctx"));
    const hugeContext = await POST(
      makeRequest({
        scene: { ...validScene, title: "a".repeat(6500) },
        context: "b".repeat(5600),
      }),
    );
    expect(hugeContext.status).toBe(413);
    expect(await hugeContext.json()).toEqual({
      error: "Shorten the scene context.",
    });
    expect(send).not.toHaveBeenCalled();
  });

  it("returns 400 for invalid JSON, prompts, contexts, scenes, playheads, and oversized frames", async () => {
    const send = mockGateway(JSON.stringify({ reply: "ok", change: null }));

    const invalidPayloads: Array<Record<string, unknown> | string> = [
      "{not-json",
      { prompt: "   " },
      { prompt: "p".repeat(1201) },
      { context: 42 },
      { context: "c".repeat(6001) },
      { scene: null },
      { scene: { ...validScene, start: -0.5 } },
      { scene: { ...validScene, end: 300.1 } },
      { scene: { ...validScene, start: 5, end: 5.05 } },
      { playhead: Number.NaN },
      { frames: [`data:image/jpeg;base64,/9j/${"A".repeat(150000)}`] },
    ];

    for (const payload of invalidPayloads) {
      mockTester(nextUserId("bad-req"));
      const res = await POST(makeRequest(payload));
      expect(res.status).toBe(400);
    }

    expect(send).not.toHaveBeenCalled();
  });

  it("throttles repeat requests from the same user within 4 seconds and recovers afterward", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-29T00:00:00Z"));

    const userId = nextUserId("throttle");
    mockTester(userId);
    const send = mockGateway(JSON.stringify({ reply: "Zoom in", change: { zoom: 1.2 } }));

    const first = await POST(makeRequest());
    expect(first.status).toBe(200);

    const second = await POST(makeRequest());
    expect(second.status).toBe(429);
    expect(await second.json()).toEqual({
      error: "Wait a few seconds and retry.",
    });
    expect(send).toHaveBeenCalledTimes(1);

    vi.setSystemTime(new Date("2026-12-29T00:00:04.000Z"));
    const third = await POST(makeRequest());
    expect(third.status).toBe(200);
    expect(send).toHaveBeenCalledTimes(2);
  });
});

describe("/api/edit/director model routing, vision payload, and prompt vocabulary", () => {
  it("routes tier=go to DeepSeek with plain text user content and documents camera + assembly", async () => {
    mockTester(nextUserId("go-tier"));
    const send = mockGateway(
      JSON.stringify({
        reply: "Use an exploded assembly with an orbit move",
        change: { effect: "assembly", camera: "orbit" },
      }),
    );

    const res = await POST(makeRequest({ tier: "go", frames: [] }));
    expect(res.status).toBe(200);
    expect(send).toHaveBeenCalledTimes(1);

    const [url, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(String(init.body));
    expect(url).toBe("https://models.jarvislabs.net/v1/chat/completions");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jarvis-test");
    expect(body.reasoning_effort).toBe("none");
    expect(body.model).toBe(models.deepseek);
    expect(body.response_format).toEqual({ type: "json_object" });

    const systemPrompt: string = body.messages[0].content;
    expect(systemPrompt).toContain("assembly");
    for (const sceneKind of [
      "rail",
      "city",
      "waterway",
      "mechanism",
      "network",
      "corridor",
      "assembly",
    ]) {
      expect(systemPrompt).toContain(sceneKind);
    }
    for (const move of ["wide", "orbit", "track", "macro", "push"]) {
      expect(systemPrompt).toContain(move);
    }

    expect(typeof body.messages[1].content).toBe("string");
    expect(JSON.parse(body.messages[1].content)).toMatchObject({
      prompt: "Reframe the opening shot",
      feedback: [],
    });
  });

  it("routes tier=pro to Opus and forwards all attached frames in vision format", async () => {
    mockTester(nextUserId("pro-tier"));
    const send = mockGateway(
      JSON.stringify({ reply: "Tighter crop", change: { zoom: 1.4 } }),
    );
    const frames = [
      "data:image/jpeg;base64,/9j/AAAA",
      "data:image/jpeg;base64,/9j/BBBB",
    ];

    const res = await POST(makeRequest({ tier: "pro", frames }));
    expect(res.status).toBe(200);

    const [, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(String(init.body));
    expect(body.model).toBe("anthropic/claude-opus-5.6");
    expect(body.messages[1].content).toEqual([
      { type: "text", text: expect.any(String) },
      { type: "image_url", image_url: { url: frames[0] } },
      { type: "image_url", image_url: { url: frames[1] } },
    ]);
  });
});

describe("/api/edit/director code-fence parsing, revise/storyboard validation, and 502 failures", () => {
  it("strips markdown code fences before parsing and accepts camera + assembly edits", async () => {
    const cases = [
      {
        raw: '```json\n{"reply":"Show the exploded assembly","change":{"effect":"assembly","camera":"orbit"}}\n```',
        expectedChange: { effect: "assembly", camera: "orbit" },
      },
      {
        raw: '```\n{"reply":"Track across the rail line","change":{"effect":"rail","camera":"track","title":"Freight line"}}\n```',
        expectedChange: { effect: "rail", camera: "track", title: "Freight line" },
      },
    ];

    for (const { raw, expectedChange } of cases) {
      mockTester(nextUserId("fenced"));
      mockGateway(raw);
      const res = await POST(makeRequest());
      expect(res.status).toBe(200);
      expect(await res.json()).toEqual({
        reply: expect.any(String),
        reviewCount: 0,
        reviewUnavailable: false,
        change: expectedChange,
        beats: null,
      });
    }

    for (const camera of ["wide", "orbit", "track", "macro", "push"]) {
      mockTester(nextUserId(`cam-${camera}`));
      mockGateway(
        JSON.stringify({
          reply: `Camera ${camera}`,
          change: { effect: "mechanism", camera },
        }),
      );
      const res = await POST(makeRequest());
      expect(res.status).toBe(200);
    }
  });

  it("validates storyboard beats including assembly and rejects invalid beats", async () => {
    mockTester(nextUserId("beats-ok"));
    const beats = [
      { at: 0, effect: "city", title: "Before dawn" },
      { at: 4, effect: "assembly", title: "Core mechanism" },
      { at: 8, effect: "spotlight", title: "Payoff" },
    ];
    mockGateway(
      `\`\`\`json\n${JSON.stringify({ reply: "Three-beat assembly", change: null, beats })}\n\`\`\``,
    );

    const okRes = await POST(makeRequest());
    expect(okRes.status).toBe(200);
    expect(await okRes.json()).toMatchObject({
      reply: "Three-beat assembly",
      change: null,
      beats,
    });

    const badBeatSets = [
      [{ at: 0, effect: "city", title: "Only one" }],
      [
        { at: 1, effect: "city", title: "Late start" },
        { at: 4, effect: "rail", title: "Second" },
      ],
      [
        { at: 0, effect: "city", title: "Too short" },
        { at: 0.2, effect: "rail", title: "Second" },
      ],
      [
        { at: 0, effect: "unknown_fx", title: "Bad effect" },
        { at: 4, effect: "rail", title: "Second" },
      ],
      Array.from({ length: 9 }, (_, i) => ({
        at: i,
        effect: "push",
        title: `Beat ${i}`,
      })),
    ];

    for (const badBeats of badBeatSets) {
      mockTester(nextUserId("beats-bad"));
      mockGateway(
        JSON.stringify({ reply: "Bad beats", change: null, beats: badBeats }),
      );
      const badRes = await POST(makeRequest());
      expect(badRes.status).toBe(502);
    }
  });

  it("rejects invalid changes, malformed model outputs, and upstream gateway failures with 502", async () => {
    const invalidPayloads = [
      "not json at all",
      JSON.stringify({ reply: "   ", change: null }),
      JSON.stringify({ reply: "Bad camera", change: { camera: "fly" } }),
      JSON.stringify({ reply: "Bad effect", change: { effect: "hologram" } }),
      JSON.stringify({ reply: "Unknown field", change: { speed: 2 } }),
      JSON.stringify({ reply: "Delete only scene", change: { remove: true } }),
      JSON.stringify({ reply: "Tiny split", change: { splitAt: 0.05 } }),
    ];

    for (const content of invalidPayloads) {
      mockTester(nextUserId("bad-proposal"));
      mockGateway(content);
      const res = await POST(makeRequest());
      expect(res.status).toBe(502);
      expect(await res.json()).toEqual({
        error: "No usable proposal. Try a shorter, more specific request.",
      });
    }

    mockTester(nextUserId("gateway-down"));
    mockGateway("", false, 503);
    const unavailable = await POST(makeRequest());
    expect(unavailable.status).toBe(502);
    expect(await unavailable.json()).toEqual({
      error: "Riv is unavailable. Manual editing is still available.",
    });
  });
});

describe("/api/edit/director account-scoped riv_reviews filtering", () => {
  const baseReview = {
    scene: 1,
    time: 0,
    source: 0,
    version: 1,
    preview: false,
    effect: "assembly",
    tier: "go",
    score: 5,
  };

  it("skips riv_reviews when learn is false or omitted", async () => {
    for (const learn of [false, undefined]) {
      mockTester(nextUserId("learn-off"));
      const send = mockGateway(
        JSON.stringify({ reply: "Keep it simple", change: null }),
      );

      const res = await POST(
        makeRequest(learn === undefined ? {} : { learn }),
      );
      expect(res.status).toBe(200);
      expect(await res.json()).toMatchObject({
        reviewCount: 0,
        reviewUnavailable: false,
      });
      expect(from).not.toHaveBeenCalled();

      const [, init] = send.mock.calls[0] as unknown as [string, RequestInit];
      const payload = JSON.parse(String(init.body));
      expect(JSON.parse(payload.messages[1].content).feedback).toEqual([]);
    }
  });

  it("queries owner_id from the authenticated session and isolates reviews by projectType and skill", async () => {
    const userId = nextUserId("learn-on");
    mockTester(userId);
    const query = {
      select: vi.fn().mockReturnThis(),
      eq: vi.fn().mockReturnThis(),
      order: vi.fn().mockReturnThis(),
      limit: vi.fn().mockReturnThis(),
      abortSignal: vi.fn(async () => ({
        data: [
          {
            review: {
              ...baseReview,
              category: "Motion graphics",
              projectType: "explainer",
              skill: "Faceless",
              note: "Keep exploded assembly rotating slowly",
            },
          },
          {
            review: {
              ...baseReview,
              category: "Pacing",
              projectType: "general",
              skill: "",
              note: "Hold opening beat slightly longer",
            },
          },
          {
            review: {
              ...baseReview,
              category: "Motion graphics",
              projectType: "vlog",
              skill: "Faceless",
              note: "Wrong projectType review",
            },
          },
          {
            review: {
              ...baseReview,
              category: "Pacing",
              projectType: "explainer",
              skill: "TH2",
              note: "Wrong skill review",
            },
          },
          {
            review: {
              ...baseReview,
              category: "Export",
              projectType: "explainer",
              skill: "Faceless",
              note: "Excluded export note",
            },
          },
        ],
      })),
    };
    from.mockReturnValue(query);
    const send = mockGateway(
      JSON.stringify({ reply: "Applied taste notes", change: null }),
    );

    const res = await POST(
      makeRequest({
        learn: true,
        projectType: "explainer",
        skill: "Faceless",
        owner_id: "spoofed-owner",
      }),
    );

    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({
      reviewCount: 2,
      reviewUnavailable: false,
    });
    expect(from).toHaveBeenCalledWith("riv_reviews");
    expect(query.select).toHaveBeenCalledWith("review");
    expect(query.eq).toHaveBeenCalledWith("owner_id", userId);
    expect(query.limit).toHaveBeenCalledWith(60);

    const [, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    const body = String(init.body);
    expect(body).toContain("Keep exploded assembly rotating slowly");
    expect(body).toContain("Hold opening beat slightly longer");
    expect(body).not.toContain("Wrong projectType review");
    expect(body).not.toContain("Wrong skill review");
    expect(body).not.toContain("Excluded export note");
    expect(body).not.toContain("spoofed-owner");
  });

  it("reports reviewUnavailable when learn=true and riv_reviews returns null data", async () => {
    mockTester(nextUserId("learn-null"));
    from.mockReturnValue({
      select: vi.fn().mockReturnThis(),
      eq: vi.fn().mockReturnThis(),
      order: vi.fn().mockReturnThis(),
      limit: vi.fn().mockReturnThis(),
      abortSignal: vi.fn(async () => ({ data: null })),
    });
    mockGateway(JSON.stringify({ reply: "Fallback context", change: null }));

    const res = await POST(makeRequest({ learn: true }));
    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({
      reviewCount: 0,
      reviewUnavailable: true,
    });
  });

  it("defaults non-string projectType and skill safely without throwing", async () => {
    const userId = nextUserId("learn-nonstring");
    mockTester(userId);
    from.mockReturnValue({
      select: vi.fn().mockReturnThis(),
      eq: vi.fn().mockReturnThis(),
      order: vi.fn().mockReturnThis(),
      limit: vi.fn().mockReturnThis(),
      abortSignal: vi.fn(async () => ({
        data: [
          {
            review: {
              ...baseReview,
              category: "Pacing",
              projectType: "general",
              skill: "",
              note: "General fallback note",
            },
          },
          {
            review: {
              ...baseReview,
              category: "Motion graphics",
              projectType: "explainer",
              skill: "Faceless",
              note: "Scoped explainer note",
            },
          },
        ],
      })),
    });
    const send = mockGateway(
      JSON.stringify({ reply: "Handled safely", change: null }),
    );

    const res = await POST(
      makeRequest({
        learn: true,
        projectType: 123,
        skill: { nested: true },
      }),
    );
    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({
      reply: "Handled safely",
      reviewCount: 1,
      reviewUnavailable: false,
    });
    const [, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    const body = String(init.body);
    expect(body).toContain("General fallback note");
    expect(body).not.toContain("Scoped explainer note");
  });
});
