import { it, expect, vi, afterEach } from "vitest";
import { POST } from "@/app/api/edit/director/route";
const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser } }),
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
