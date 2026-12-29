import { afterEach, expect, it, vi } from "vitest";
import { POST } from "@/app/api/edit/faceless/route";
import { models } from "@/app/edit/playground/plan";
import { parseDirection, repairDirection, validScript } from "./direction";

const { getUser, from } = vi.hoisted(() => ({
  getUser: vi.fn(),
  from: vi.fn(),
}));
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ rpc: async () => ({ data: true }), auth: { getUser }, from }),
}));
const origin = "https://www.relativclips.com";
const plan = {
  story: "The train arrives before the city wakes.",
  look: "Trace a line of light across the railway.",
  beats: [
    {
      text: "Before the city stirs,",
      kind: "city",
      camera: "wide",
      reason: "Establish the scale.",
    },
    {
      text: "the train arrives.",
      kind: "rail",
      camera: "track",
      reason: "Follow the movement.",
    },
  ],
};
const script = "Before the city stirs,\nthe train arrives.";
function request(
  data: unknown,
  site = origin,
  contentType = "application/json",
) {
  return new Request(origin + "/api/edit/faceless", {
    method: "POST",
    headers: { origin: site, "content-type": contentType },
    body: JSON.stringify(data),
  });
}
function tester(id: string) {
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
  const gateway = vi.fn(
    async (...args: [string, RequestInit]) =>
      args.length &&
      Response.json({
        choices: [{ message: { content: JSON.stringify(plan) } }],
      }),
  );
  vi.stubGlobal("fetch", gateway);
  return gateway;
}
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("preserves the original narration, normalizes beat whitespace and strips extra model properties", () => {
  const input = {
    ...plan,
    script: "Replace this",
    reviewCount: 200,
    beats: plan.beats.map((b) => ({
      ...b,
      text: "  " + b.text,
      url: "private",
    })),
  };
  expect(parseDirection(input, script, 2)).toEqual({
    ...plan,
    script,
    reviewCount: 2,
  });
  expect(parseDirection(plan, "", 0)?.script).toBe(script.replace("\n", " "));
  expect(
    parseDirection(plan, "Before the city stirs the train arrives.", 0),
  ).toBeNull();
});
it("validates boundary lengths, the supported shot vocabulary and the Siliguri constraint", () => {
  expect(validScript("one two three")).toBe(false);
  expect(validScript("one two three four")).toBe(true);
  expect(validScript("train ".repeat(360))).toBe(true);
  expect(validScript("train ".repeat(361))).toBe(false);
  for (const patch of [
    { text: "a" },
    { text: "one two three four five six seven eight nine ten" },
    { camera: "fly" },
    { kind: "unknown" },
    { kind: "regional" },
    { reason: "" },
  ]) {
    expect(
      parseDirection(
        { ...plan, beats: [{ ...plan.beats[0], ...patch }, plan.beats[1]] },
        "",
        0,
      ),
    ).toBeNull();
  }
  expect(parseDirection({ ...plan, beats: [plan.beats[0]] }, "", 0)).toBeNull();
  expect(
    parseDirection({ ...plan, beats: Array(41).fill(plan.beats[0]) }, "", 0),
  ).toBeNull();
});
it("rejects cross-site access, signed-out requests and invalid briefs before a gateway call", async () => {
  const gateway = tester("denied");
  expect(
    (await POST(request({ script }, "https://other.example"))).status,
  ).toBe(403);
  expect(getUser).not.toHaveBeenCalled();
  for (const data of [
    {},
    { script: "too short" },
    { topic: "a".repeat(501) },
    { topic: "idea", learn: "true" },
    { topic: "idea", projectType: "__proto__" },
  ]) {
    expect((await POST(request(data))).status).toBe(400);
  }
  getUser.mockResolvedValue({ data: { user: null } });
  expect((await POST(request({ script }))).status).toBe(403);
  expect(gateway).not.toHaveBeenCalled();
});
it("uses GO for a topic, honors paused learning and throttles repeat submissions", async () => {
  const gateway = tester("topic");
  const data = {
    topic: "A train arrives before dawn",
    learn: false,
    model: "other",
  };
  const result = await POST(request(data));
  expect(result.status).toBe(200);
  expect(result.headers.get("cache-control")).toContain("no-store");
  expect((await result.json()).script).toBe(script.replace("\n", " "));
  expect(JSON.parse(String(gateway.mock.calls[0][1].body)).model).toBe(
    models.deepseek,
  );
  expect(from).not.toHaveBeenCalled();
  expect((await POST(request(data))).status).toBe(429);
  expect(gateway).toHaveBeenCalledOnce();
});
it("uses matching creative reviews for the authenticated account only", async () => {
  const gateway = tester("author");
  const review = {
    time: 0,
    source: 0,
    scene: 1,
    version: 1,
    preview: false,
    effect: "rail",
    tier: "go",
    skill: "Faceless",
    category: "Motion graphics",
    score: 4,
    projectType: "story",
    note: "Follow moving trains",
  };
  const query = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    order: vi.fn().mockReturnThis(),
    limit: vi.fn().mockReturnThis(),
    abortSignal: async () => ({
      data: [
        { review },
        { review: { ...review, category: "Bug", note: "Private report" } },
        {
          review: {
            ...review,
            skill: "TH2",
            note: "Other skill",
            effect: "city",
          },
        },
      ],
    }),
  };
  from.mockReturnValue(query);
  const response = await POST(
    request({
      script,
      learn: true,
      projectType: "story",
      owner_id: "someone-else",
    }),
  );
  expect(await response.json()).toEqual({ ...plan, script, reviewCount: 1 });
  expect(query.eq).toHaveBeenCalledWith("owner_id", "author");
  const body = String(gateway.mock.calls[0][1].body);
  expect(body).toContain(review.note);
  expect(body).not.toMatch(/Other skill|Private report|someone-else/);
});
it("refuses a storyboard that silently rewrites the source", async () => {
  tester("rewrite");
  const res = await POST(request({ script: "The train was late today." }));
  expect(res.status).toBe(502);
});
it("repairs a single-word cut error without changing narration or accepting invented words", () => {
  const uneven = {
    ...plan,
    beats: [
      { ...plan.beats[0], text: "Before" },
      { ...plan.beats[1], text: "the city stirs, the train arrives." },
    ],
  };
  const fixed = repairDirection(uneven, script, 0);
  expect(fixed?.beats.map((b) => b.text)).toEqual([
    "Before the",
    "city stirs, the train arrives.",
  ]);
  expect(fixed?.script).toBe(script);
  expect(repairDirection(uneven, script + " Later.", 0)).toBeNull();
});
it("normalizes omitted, null, empty or none cameras on non-physical plates to wide", () => {
  const siliguriScript =
    "Siliguri wakes early, then trains cross the corridor today.";
  const plateInput = {
    ...plan,
    beats: [
      {
        text: "Siliguri wakes early,",
        kind: "regional",
        camera: "none",
        reason: "Show the Siliguri corridor.",
      },
      {
        text: "then trains cross",
        kind: "spotlight",
        reason: "Highlight the key turn.",
      },
      {
        text: "the corridor today.",
        kind: "editorial",
        camera: null,
        reason: "Frame the paper callout.",
      },
    ],
  };
  const parsed = parseDirection(plateInput, siliguriScript, 0);
  expect(parsed?.beats.map((b) => b.camera)).toEqual(["wide", "wide", "wide"]);

  const emptyCamera = {
    ...plan,
    beats: [
      {
        text: "Before the city stirs,",
        kind: "spotlight",
        camera: "",
        reason: "Key phrase plate.",
      },
      {
        text: "the train arrives.",
        kind: "editorial",
        camera: "None",
        reason: "Paper cutout plate.",
      },
    ],
  };
  expect(
    parseDirection(emptyCamera, script, 0)?.beats.map((b) => b.camera),
  ).toEqual(["wide", "wide"]);

  const repairedPlates = repairDirection(
    {
      ...plan,
      beats: [
        {
          text: "Before",
          kind: "spotlight",
          reason: "Key phrase plate.",
        },
        {
          text: "the city stirs, the train arrives.",
          kind: "editorial",
          camera: null,
          reason: "Paper cutout plate.",
        },
      ],
    },
    script,
    0,
  );
  expect(repairedPlates?.beats).toEqual([
    {
      text: "Before the",
      kind: "spotlight",
      camera: "wide",
      reason: "Key phrase plate.",
    },
    {
      text: "city stirs, the train arrives.",
      kind: "editorial",
      camera: "wide",
      reason: "Paper cutout plate.",
    },
  ]);

  expect(
    parseDirection(
      {
        ...plan,
        beats: [
          {
            text: "Before the city stirs,",
            kind: "regional",
            camera: "none",
            reason: "Missing Siliguri in script.",
          },
          plan.beats[1],
        ],
      },
      script,
      0,
    ),
  ).toBeNull();
});
it("rejects invalid cameras on physical kinds and invalid non-empty plate cameras", () => {
  for (const kind of [
    "rail",
    "city",
    "waterway",
    "mechanism",
    "network",
    "corridor",
    "assembly",
  ] as const) {
    expect(
      parseDirection(
        {
          ...plan,
          beats: [plan.beats[0], { ...plan.beats[1], kind, camera: "fly" }],
        },
        script,
        0,
      ),
    ).toBeNull();
  }
  for (const badCamera of ["fly", "none", null, "", undefined]) {
    expect(
      parseDirection(
        {
          ...plan,
          beats: [
            plan.beats[0],
            { ...plan.beats[1], kind: "rail", camera: badCamera },
          ],
        },
        script,
        0,
      ),
    ).toBeNull();
  }
  expect(
    parseDirection(
      {
        ...plan,
        beats: [
          { ...plan.beats[0], kind: "spotlight", camera: "fly" },
          plan.beats[1],
        ],
      },
      script,
      0,
    ),
  ).toBeNull();
});
it("unwraps fenced json responses and accepts charset parameters in POST /api/edit/faceless", async () => {
  const gateway = tester("fenced");
  gateway.mockResolvedValueOnce(
    Response.json({
      choices: [
        {
          message: {
            content: "```json\n" + JSON.stringify(plan) + "\n```",
          },
        },
      ],
    }),
  );
  const res = await POST(
    request({ script }, origin, "application/json; charset=utf-8"),
  );
  expect(res.status).toBe(200);
  expect(await res.json()).toEqual({ ...plan, script, reviewCount: 0 });
});
it("allows consecutive identical physical beats and smart punctuation while rejecting added or dropped words", () => {
  const repeated = {
    ...plan,
    beats: [
      { ...plan.beats[0], kind: "rail", camera: "track" },
      { ...plan.beats[1], kind: "rail", camera: "track" },
    ],
  };
  expect(parseDirection(repeated, script, 0)?.beats).toHaveLength(2);

  const smartScript = "Before\u00a0the “city’s” clock,\nthe train arrives.";
  const asciiPlan = {
    ...plan,
    beats: [
      { ...plan.beats[0], text: 'Before the "city\'s" clock,' },
      plan.beats[1],
    ],
  };
  expect(parseDirection(asciiPlan, smartScript, 0)?.script).toBe(smartScript);
  expect(
    parseDirection(
      asciiPlan,
      "Before the city's clock,\nthe extra train arrives.",
      0,
    ),
  ).toBeNull();
  expect(
    parseDirection(asciiPlan, "Before clock,\nthe train arrives.", 0),
  ).toBeNull();
});
