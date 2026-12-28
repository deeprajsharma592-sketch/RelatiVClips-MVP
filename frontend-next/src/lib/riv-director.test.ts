import { it, expect, vi, afterEach } from "vitest";
import { POST } from "@/app/api/edit/director/route";
const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser } }),
}));
const origin = "https://www.relativclips.com";
function req() {
  return new Request(origin + "/api/edit/director", {
    method: "POST",
    headers: { origin, "content-type": "application/json" },
    body: JSON.stringify({
      prompt: "zoom",
      scene: { start: 0, end: 10, title: "", zoom: 1, muted: false },
      context: "",
      playhead: 1,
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
