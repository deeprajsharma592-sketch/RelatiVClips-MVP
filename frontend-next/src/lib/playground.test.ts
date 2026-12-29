import { it, expect, vi, afterEach } from "vitest";
import { playgroundAccess, playgroundCohortAccess } from "./playground-access";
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
  delete process.env.EDIT_PUBLIC_LAUNCH;
  delete process.env.EDIT_ALLOWED_EMAILS;
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("requires one of two verified accounts regardless of wider beta access", () => {
  delete process.env.EDIT_PUBLIC_LAUNCH;
  delete process.env.EDIT_ALLOWED_EMAILS;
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
it("allows founders plus EDIT_ALLOWED_EMAILS cohort while still blocking strangers and unverified users", () => {
  process.env.EDIT_ALLOWED_EMAILS = "alice@example.com, Bob@Example.com , , ";
  expect(playgroundAccess(tester)).toBe(true);
  expect(
    playgroundAccess({ ...tester, email: "deeprajsharma592@gmail.com" }),
  ).toBe(true);
  expect(playgroundAccess({ ...tester, email: "alice@example.com" })).toBe(
    true,
  );
  expect(playgroundAccess({ ...tester, email: "bob@example.com" })).toBe(true);
  expect(playgroundAccess({ ...tester, email: "ALICE@EXAMPLE.COM" })).toBe(
    true,
  );
  for (const user of [
    null,
    { ...tester, email: "stranger@example.org" },
    { ...tester, email: "alice@example.com", email_confirmed_at: undefined },
    { ...tester, email: "bob@example.com", is_anonymous: true },
  ])
    expect(playgroundAccess(user)).toBe(false);
});
it("allows any confirmed non-anonymous user when EDIT_PUBLIC_LAUNCH=1", () => {
  process.env.EDIT_PUBLIC_LAUNCH = "1";
  expect(playgroundAccess(tester)).toBe(true);
  expect(playgroundAccess({ ...tester, email: "stranger@example.org" })).toBe(
    true,
  );
  for (const user of [
    null,
    undefined,
    { ...tester, email: "stranger@example.org", email_confirmed_at: undefined },
    { ...tester, email: "stranger@example.org", is_anonymous: true },
    { ...tester, email_confirmed_at: "" },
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

it("keeps unmetered previews private during public launch", () => {
  vi.stubEnv("EDIT_PUBLIC_LAUNCH", "1");
  vi.stubEnv("EDIT_BETA_EMAILS", "beta@example.org");
  try {
    expect(playgroundAccess(tester)).toBe(true);
    expect(playgroundCohortAccess(tester)).toBe(false);
    expect(playgroundCohortAccess({ ...tester, email: "Beta@example.org" })).toBe(true);
    expect(playgroundCohortAccess({ ...tester, email: "beta@example.org", is_anonymous: true })).toBe(false);
  } finally {
    vi.unstubAllEnvs();
  }
});
