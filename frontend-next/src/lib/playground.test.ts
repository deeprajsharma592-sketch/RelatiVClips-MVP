import { it, expect, vi, afterEach } from "vitest";
import { playgroundAccess } from "./playground-access";
import {
  cues,
  localPlan,
  validPlan,
  styles,
  models,
  modes,
  families,
  type Style,
} from "@/app/edit/playground/plan";
import { POST } from "@/app/api/edit/playground/route";
import { draw } from "@/app/edit/playground/draw";
const { getUser } = vi.hoisted(() => ({ getUser: vi.fn() }));
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser } }),
}));
vi.mock("@vercel/oidc", () => ({ getVercelOidcTokenSync: () => "fixture" }));
const tester = {
  id: "owner",
  email: "siddharthc050505@gmail.com",
  email_confirmed_at: "2026-12-28",
};
afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("requires one of two verified accounts regardless of wider beta access", () => {
  expect(playgroundAccess(tester)).toBe(true);
  expect(
    playgroundAccess({ ...tester, email: "DeeprajSharma592@gmail.com" }),
  ).toBe(true);
  for (const user of [
    null,
    { ...tester, email: "siddharthc0505c@gmail.com" },
    { ...tester, email_confirmed_at: undefined },
    { ...tester, is_anonymous: true },
    { ...tester, email: "other@example.org" },
  ])
    expect(playgroundAccess(user)).toBe(false);
});
it("accepts explicit time or even spacing, rejects mixed and invalid time", () => {
  expect(cues("a\nb", 12)[1].start).toBe(6);
  expect(cues("[0] Hi\n[1.2] there", 12)[1]).toEqual({
    start: 1.2,
    text: "there",
  });
  for (const bad of ["[0] a\nb", "[0] a\n[0] b", "[0] a\n[12] b", "[1] a", ""])
    expect(cues(bad, 12)).toEqual([]);
});
it("renders every style for two beats, with and without footage", () => {
  expect(Object.keys(families)).toEqual(["th1", "th2", "th3", "faceless"]);
  expect(Object.keys(modes)).toHaveLength(5);
  const lines = cues("What matters?\nThe person.", 12);
  const ctx = new Proxy(
    {
      createLinearGradient: () => ({ addColorStop: vi.fn() }),
      measureText: () => ({ width: 120 }),
    },
    { get: (obj, k) => Reflect.get(obj, k) ?? vi.fn() },
  );
  const canvas = {
    width: 540,
    height: 960,
    getContext: () => ctx,
  } as unknown as HTMLCanvasElement;
  for (const style of Object.keys(styles) as Style[]) {
    const plan = localPlan(lines, style);
    expect(
      validPlan(
        plan,
        lines.map((l) => l.text),
      ),
    ).toBe(true);
    for (const source of [
      null,
      { readyState: 4, videoWidth: 720, videoHeight: 1280 } as HTMLVideoElement,
    ])
      plan.forEach((beat, i) =>
        draw(
          canvas,
          source,
          style,
          beat,
          lines[i].text,
          0.5,
          i,
          "Lower",
          false,
        ),
      );
  }
});
const request = (model = "glm", origin = "https://www.relativclips.com") =>
  new Request("https://www.relativclips.com/api/edit/playground", {
    method: "POST",
    headers: { origin, "content-type": "application/json" },
    body: JSON.stringify({
      model,
      style: "th1",
      lines: ["My line"],
      media: "never forward this",
    }),
  });
it("blocks unauthorized, cross-origin and unknown model requests before spending", async () => {
  const gateway = vi.fn();
  vi.stubGlobal("fetch", gateway);
  getUser
    .mockResolvedValueOnce({ data: { user: null } })
    .mockResolvedValueOnce({ data: { user: tester } });
  expect((await POST(request())).status).toBe(403);
  expect((await POST(request("glm", "https://other.example"))).status).toBe(
    403,
  );
  expect((await POST(request("other"))).status).toBe(400);
  expect(gateway).not.toHaveBeenCalled();
});
it.each(["deepseek", "glm"] as const)(
  "requests %s explicitly and validates line alignment",
  async (model) => {
    getUser.mockResolvedValue({ data: { user: tester } });
    const beats = [
      {
        focus: model === "glm" ? "invented" : "line",
        motion: "hold",
        reason: "Pause",
      },
    ];
    const gateway = vi
      .fn()
      .mockResolvedValue(
        Response.json({
          choices: [{ message: { content: JSON.stringify({ beats }) } }],
        }),
      );
    vi.stubEnv("RIV_JARVISLABS_API_KEY", "jarvis-test");
    vi.stubGlobal("fetch", gateway);
    const res = await POST(request(model));
    const body = gateway.mock.calls[0][1].body;
    expect(JSON.parse(body).model).toBe(models[model]);
    expect(body).not.toContain("never forward");
    expect(res.status).toBe(model === "glm" ? 502 : 200);
    expect((await POST(request(model))).status).toBe(429);
  },
);
