import { it, expect, vi, afterEach } from "vitest";
import { POST } from "@/app/api/edit/director/route";
const from = vi.hoisted(() => vi.fn());
const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser }, from }),
}));
const origin = "https://www.relativclips.com";
function req(extra: Record<string, unknown> = {}) {
  return new Request(origin + "/api/edit/director", {
    method: "POST",
    headers: { origin, "content-type": "application/json" },
    body: JSON.stringify({
      prompt: "zoom",
      scene: { start: 0, end: 10, title: "", zoom: 1, muted: false },
      context: "",
      playhead: 1,
      ...extra,
    }),
  });
}
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
it("denies unverified users before calling a model", async () => {
  getUser.mockResolvedValue({ data: { user: null } });
  expect((await POST(req())).status).toBe(403);
});
it.each([1.5, 4])("checks proposed zoom %s", async (zoom) => {
  vi.stubEnv("RIV_JARVISLABS_API_KEY", "jarvis-test");
  vi.stubEnv("AI_GATEWAY_API_KEY", "fixture");
  getUser.mockResolvedValue({
    data: {
      user: {
        id: String(zoom),
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "yes",
      },
    },
  });
  vi.stubGlobal("fetch", async () =>
    Response.json({
      choices: [
        {
          message: {
            content: JSON.stringify({ reply: "Closer crop", change: { zoom } }),
          },
        },
      ],
    }),
  );
  expect((await POST(req())).status).toBe(zoom === 4 ? 502 : 200);
});
it("limits frame inputs and model selection before gateway access", async () => {
  getUser.mockResolvedValue({
    data: {
      user: {
        id: "limit",
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "yes",
      },
    },
  });
  const send = vi.fn();
  vi.stubGlobal("fetch", send);
  for (const extra of [
    { frames: ["https://example.org/asset"] },
    { frames: Array(7).fill("data:image/jpeg;base64,/9j/") },
    { tier: "custom" },
  ]) {
    expect((await POST(req(extra))).status).toBe(400);
  }
  expect(send).not.toHaveBeenCalled();
});
it("sends only explicit image attachments with Pro and validates a storyboard", async () => {
  getUser.mockResolvedValue({
    data: {
      user: {
        id: "pro",
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "yes",
      },
    },
  });
  vi.stubEnv("RIV_JARVISLABS_API_KEY", "jarvis-test");
  vi.stubEnv("AI_GATEWAY_API_KEY", "fixture");
  const beats = [
    { at: 0, title: "Opening", effect: "kinetic" },
    { at: 4, title: "", effect: "push" },
  ];
  const send = vi.fn(
    async (...args: [string, RequestInit]) =>
      args.length &&
      Response.json({
        choices: [
          {
            message: { content: JSON.stringify({ reply: "Two beats", beats }) },
          },
        ],
      }),
  );
  vi.stubGlobal("fetch", send);
  const image = "data:image/jpeg;base64,/9j/AA==";
  const result = await POST(req({ tier: "pro", frames: [image] }));
  expect((await result.json()).beats).toEqual(beats);
  const payload = JSON.parse(String(send.mock.calls[0][1].body));
  expect(payload.model).toBe("anthropic/claude-opus-5.6");
  expect(payload.messages[1].content[1].image_url.url).toBe(image);
});
it.each([true, false])(
  "routes only the signed-in creator's feedback when learning=%s",
  async (learn) => {
    const id = "review-" + learn;
    getUser.mockResolvedValue({
      data: {
        user: {
          id,
          email: "siddharthc050505@gmail.com",
          email_confirmed_at: "yes",
        },
      },
    });
    vi.stubEnv("RIV_JARVISLABS_API_KEY", "jarvis-test");
  vi.stubEnv("AI_GATEWAY_API_KEY", "fixture");
    const review = {
      scene: 1,
      time: 0,
      source: 0,
      version: 1,
      category: "Pacing",
      note: "Leave space",
      skill: "Faceless",
      score: 2,
      effect: "network",
      tier: "go",
      preview: true,
      projectType: "general",
    };
    const query = {
      select: vi.fn().mockReturnThis(),
      eq: vi.fn().mockReturnThis(),
      order: vi.fn().mockReturnThis(),
      limit: vi.fn().mockReturnThis(),
      abortSignal: async () => ({
        data: [
          { review },
          { review: { ...review, category: "Bug", note: "private bug" } },
        ],
      }),
    };
    from.mockReturnValue(query);
    const send = vi.fn(
      async (...args: [string, RequestInit]) =>
        args.length &&
        Response.json({
          choices: [
            {
              message: {
                content: JSON.stringify({
                  reply: "Consider a pause",
                  change: null,
                }),
              },
            },
          ],
        }),
    );
    vi.stubGlobal("fetch", send);
    const result = await POST(
      req({
        learn,
        skill: "Faceless",
        projectType: "general",
        owner_id: "another-user",
      }),
    );
    expect((await result.json()).reviewCount).toBe(learn ? 1 : 0);
    if (learn) expect(query.eq).toHaveBeenCalledWith("owner_id", id);
    else expect(query.eq).not.toHaveBeenCalled();
    const payload = String(send.mock.calls[0][1].body);
    expect(payload.includes("Leave space")).toBe(learn);
    expect(payload).not.toContain("private bug");
  },
);
