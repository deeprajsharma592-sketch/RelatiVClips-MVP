import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getSession = vi.hoisted(() => vi.fn());
const getUser = vi.hoisted(() => vi.fn());
const rpc = vi.hoisted(() => vi.fn());
const fromMock = vi.hoisted(() => vi.fn());
const requestEdit = vi.hoisted(() => vi.fn());

vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({
    auth: { getUser, getSession },
    from: fromMock,
    rpc,
  }),
}));

vi.mock("../provider", () => ({
  requestEdit,
}));

import { POST } from "./route";

const origin = "https://www.relativclips.com";

function makeReq(
  body: unknown,
  opts: { host?: string; contentType?: string } = {},
) {
  return new Request(origin + "/api/edit/faceless", {
    method: "POST",
    headers: {
      origin: opts.host ?? origin,
      "content-type": opts.contentType ?? "application/json",
    },
    body: JSON.stringify(body),
  });
}

function makeUser(id: string) {
  return {
    data: {
      user: {
        id,
        email: "siddharthc050505@gmail.com",
        email_confirmed_at: "2026-01-01T00:00:00Z",
      },
    },
  };
}

const VALID_SCRIPT =
  "You unlock drawer seven at 2:14 AM and spot a warm keycard. " +
  "The building logs every swipe after midnight, giving you ninety seconds. " +
  "A stamped envelope sits underneath with your handwriting across the flap. " +
  "Your phone lights up: drop the card by Elevator B immediately. " +
  "Heavy footsteps stop right behind the frosted glass door. " +
  "Walk out with the card, or slide it back under the desk?";

function storyPayload(script = VALID_SCRIPT) {
  return {
    title: "Drawer Seven",
    winning_angle: "Your own handwriting seals the trap",
    hook_type: "mid_action",
    script,
    visual_bible: {
      style_name: "Noir Comic",
      art_direction: "2D graphic novel chiaroscuro, no text in image",
      palette: {
        bg: "#090D16",
        secondary: "#151D2E",
        accent: "#E6392F",
        highlight: "#F4C95D",
        text: "#F8F6F1",
      },
      lighting: "sodium streetlight",
      character_anchor: "courier in dark coat",
      lens: "35mm vertical framing",
      negative_rules: "no text, no watermarks",
    },
    keyframes: [
      { id: "k1", label: "Drawer", prompt: "Metal office drawer cracked open", subject: "drawer", mood: "tense" },
      { id: "k2", label: "Keycard", prompt: "Red keycard beside envelope", subject: "keycard", mood: "eerie" },
      { id: "k3", label: "Hallway", prompt: "Shadow outside frosted door", subject: "shadow", mood: "urgent" },
      { id: "k4", label: "Phone", prompt: "Glowing phone screen in darkness", subject: "phone", mood: "sharp" },
    ],
    beats: [
      { id: "b1", frame_id: "k1", text: "You unlock drawer seven at 2:14 AM and spot a warm keycard.", camera: "push_in", is_punch_in: false, focus: "center", sfx: "hit" },
      { id: "b2", frame_id: "k1", text: "The building logs every swipe after midnight, giving you ninety seconds.", camera: "punch_in", is_punch_in: true, focus: "top", sfx: "shutter" },
      { id: "b3", frame_id: "k2", text: "A stamped envelope sits underneath with your handwriting across the flap.", camera: "pan_right", is_punch_in: false, focus: "center", sfx: "whoosh" },
      { id: "b4", frame_id: "k3", text: "Heavy footsteps stop right behind the frosted glass door.", camera: "punch_in", is_punch_in: true, focus: "right", sfx: "tick" },
      { id: "b5", frame_id: "k4", text: "Walk out with the card, or slide it back under the desk?", camera: "pull_out", is_punch_in: false, focus: "bottom", sfx: "rise" },
    ],
    choice_card: {
      prompt: "What do you do?",
      option_a: "TAKE THE CARD",
      option_b: "SLIDE IT BACK",
      cta: "Comment A or B for Part 2",
    },
  };
}

function llmOk(json: unknown) {
  return Response.json({
    choices: [{ message: { content: JSON.stringify(json) } }],
  });
}

describe("POST /api/edit/faceless", () => {
  beforeEach(() => {
    rpc.mockReset().mockResolvedValue({ data: true });
    vi.stubEnv("RIV_JARVISLABS_API_KEY", "unit-test");
    getSession.mockReset();
    requestEdit.mockReset();
    fromMock.mockReset();
    fromMock.mockReturnValue({
      select: () => ({
        eq: () => ({
          order: () => ({
            limit: () => ({
              abortSignal: async () => ({ data: [] }),
            }),
          }),
        }),
      }),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("rejects cross-origin, non-json, unauthorized, oversized, and invalid story payloads", async () => {
    expect((await POST(makeReq({ topic: "test" }, { host: "https://evil.example" }))).status).toBe(403);
    expect((await POST(makeReq({ topic: "test" }, { contentType: "text/plain" }))).status).toBe(403);

    getUser.mockResolvedValueOnce({ data: { user: null } });
    expect((await POST(makeReq({ topic: "test" }))).status).toBe(403);

    getUser.mockResolvedValue(makeUser("faceless-validate"));
    expect((await POST(makeReq({ mode: "story", topic: "a".repeat(13000) }))).status).toBe(413);
    expect((await POST(makeReq({ mode: "story", topic: "ok", style: "bad_style" }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "ok", partNumber: 100 }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "ok", keyframeCount: 3 }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "ok", keyframeCount: 8 }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "ok", previousChoice: "x".repeat(201) }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "ok\0bad" }))).status).toBe(400);
    expect((await POST(makeReq({ mode: "story", topic: "" }))).status).toBe(400);
    expect(requestEdit).not.toHaveBeenCalled();
  });

  it("returns a parsed story plan with no-store header in story mode", async () => {
    getUser.mockResolvedValueOnce(makeUser("faceless-story-ok"));
    requestEdit.mockResolvedValueOnce(llmOk(storyPayload()));

    const res = await POST(
      makeReq({
        mode: "story",
        style: "noir_thriller",
        topic: "the warm keycard in drawer seven",
        endingType: "cliffhanger_ab",
        keyframeCount: 4,
        imageTier: "budget",
        learn: true,
      }),
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Cache-Control")).toBe("private, no-store");
    expect(res.headers.get("X-Riv-Image-Previews")).toBe("enabled");
    const plan = await res.json();
    expect(plan.version).toBe(2);
    expect(plan.style).toBe("noir_thriller");
    expect(plan.fallback).toBe(false);
    expect(plan.keyframes).toHaveLength(4);
    expect(plan.choiceCard.optionA).toBe("TAKE THE CARD");
    expect(plan.costEstimate.imageTier).toBe("budget");
    expect(requestEdit).toHaveBeenCalledTimes(1);
    expect(fromMock).toHaveBeenCalledWith("riv_reviews");
  });

  it.each([
    [{ data: false }, 429],
    [{ data: null, error: { message: "not installed" } }, 503],
    [{ data: null }, 503],
  ] as const)("blocks provider calls when quota returns %j", async (claim, status) => {
    const account = makeUser("public-" + crypto.randomUUID());
    getUser.mockResolvedValueOnce(account);
    rpc.mockResolvedValueOnce(claim);
    const res = await POST(makeReq({ mode: "story", topic: "First day in the studio" }));
    expect(res.status).toBe(status);
    expect(rpc).toHaveBeenCalledWith("claim_riv_faceless_request");
    expect(requestEdit).not.toHaveBeenCalled();
  });

  it("accepts XPERIMENT and supplies its first-person direction", async () => {
    rpc.mockResolvedValueOnce({ data: true });
    const account = makeUser("faceless-diary");
    getUser.mockResolvedValueOnce(account);
    requestEdit.mockResolvedValueOnce(llmOk(storyPayload()));
    const res = await POST(makeReq({
      mode: "story", style: "xperiment_diary", niche: "xperiment_diary",
      topic: "My microphone stopped working", endingType: "standalone_twist",
      imageTier: "byo", keyframeCount: 4,
    }));
    expect(res.status).toBe(200);
    expect(res.headers.get("X-Riv-Image-Previews")).toBe("enabled");
    expect((await res.json()).style).toBe("xperiment_diary");
    expect(requestEdit.mock.calls[0][1].messages[0].content).toContain("first-person founder diary");
  });

  it("returns quality issues without spending on a second generation", async () => {
    getUser.mockResolvedValueOnce(makeUser("faceless-retry-ok"));
    requestEdit.mockResolvedValueOnce(llmOk(storyPayload(
      "Have you ever wondered what sits inside drawer seven? " + VALID_SCRIPT,
    )));
    const res = await POST(makeReq({ style: "noir_thriller", topic: "drawer seven", keyframeCount: 4 }));
    expect(res.status).toBe(200);
    expect(requestEdit).toHaveBeenCalledTimes(1);
    const plan = await res.json();
    expect(plan.antiSlopIssues.join(" ")).toContain("Banned cliché opener");
    expect(plan.beats.map((beat: {text:string}) => beat.text).join(" ")).toBe(plan.script);
  });

  it("uses the authenticated Azure story contract only when direct planning is unconfigured", async () => {
    vi.stubEnv("RIV_JARVISLABS_API_KEY", "");
    vi.stubEnv("BACKEND_BASE_URL", "https://api.example/");
    const account = makeUser("azure-story");
    getUser.mockResolvedValueOnce(account);
    getSession.mockResolvedValueOnce({ data: { session: { user: account.data.user, access_token: "fixture" } } });
    const upstream = vi.fn().mockResolvedValueOnce(Response.json({
      ...storyPayload(), version: 2, provider: "azure", fallback: false,
    }));
    vi.stubGlobal("fetch", upstream);
    const res = await POST(makeReq({ mode: "story", topic: "drawer seven", imageTier: "budget", keyframeCount: 4 }));
    expect(res.status).toBe(200);
    expect(requestEdit).not.toHaveBeenCalled();
    expect(upstream).toHaveBeenCalledOnce();
    const [url, init] = upstream.mock.calls[0];
    expect(url).toBe("https://api.example/api/v1/faceless/story");
    expect(init.headers.Authorization).toBe("Bearer fixture");
    expect(JSON.parse(init.body)).toMatchObject({
      keyframe_count: 4, image_model: "black-forest-labs/flux.1-schnell",
    });
    expect((await res.json()).provider).toBe("azure");
  });

  it("never forwards an unrelated session or accepts public launch flags", async () => {
    vi.stubEnv("RIV_JARVISLABS_API_KEY", "");
    vi.stubEnv("BACKEND_BASE_URL", "https://api.example");
    vi.stubEnv("EDIT_PUBLIC_LAUNCH", "1");
    const upstream = vi.fn();
    vi.stubGlobal("fetch", upstream);
    const publicUser = makeUser("public-test");
    publicUser.data.user.email = "someone@example.com";
    getUser.mockResolvedValueOnce(publicUser);
    expect((await POST(makeReq({ mode: "story", topic: "draft" }))).status).toBe(403);
    getUser.mockResolvedValueOnce(makeUser("authorized"));
    getSession.mockResolvedValueOnce({ data: { session: { user: publicUser.data.user, access_token: "fixture" } } });
    expect((await POST(makeReq({ mode: "story", topic: "draft" }))).status).toBe(401);
    expect(upstream).not.toHaveBeenCalled();
    expect(requestEdit).not.toHaveBeenCalled();
  });

  it("returns 502 on provider failure or unparseable output in story mode", async () => {
    getUser.mockResolvedValueOnce(makeUser("faceless-502-http"));
    requestEdit.mockResolvedValueOnce(new Response("error", { status: 500 }));
    expect(
      (await POST(makeReq({ mode: "story", topic: "battery swelling" }))).status,
    ).toBe(502);

    getUser.mockResolvedValueOnce(makeUser("faceless-502-json"));
    requestEdit.mockResolvedValueOnce(
      Response.json({ choices: [{ message: { content: "not json" } }] }),
    );
    expect(
      (await POST(makeReq({ mode: "story", topic: "battery swelling" }))).status,
    ).toBe(502);
  });

  it("rejects 3-word locked scripts and accepts 4-word locked scripts in story mode", async () => {
    getUser.mockResolvedValue(makeUser("faceless-short-script"));
    expect(
      (
        await POST(
          makeReq({
            mode: "story",
            style: "noir_thriller",
            script: "Three short words.",
          }),
        )
      ).status,
    ).toBe(400);
    expect(requestEdit).not.toHaveBeenCalled();

    const fourWordScript = "Drawer seven holds truth.";
    requestEdit.mockResolvedValueOnce(llmOk(storyPayload(fourWordScript)));
    const res = await POST(
      makeReq({
        mode: "story",
        style: "noir_thriller",
        script: fourWordScript,
        keyframeCount: 4,
      }),
    );
    expect(requestEdit).toHaveBeenCalledTimes(1);
    expect(res.status).toBe(200);
  });

  it("preserves legacy faceless mode when neither mode=story nor style is passed", async () => {
    getUser.mockResolvedValueOnce(makeUser("faceless-legacy-ok"));
    const legacyScript = "One train waits. Two tracks merge ahead.";
    requestEdit.mockResolvedValueOnce(
      llmOk({
        story: "Two tracks converge and force one train to hold.",
        look: "Clean steel blueprint geometry throughout.",
        beats: [
          {
            text: "One train waits.",
            kind: "rail",
            camera: "wide",
            reason: "Establish the waiting train.",
          },
          {
            text: "Two tracks merge ahead.",
            kind: "network",
            camera: "push",
            reason: "Show the converging bottleneck.",
          },
        ],
      }),
    );

    const res = await POST(
      makeReq({
        topic: "rail bottleneck",
        script: legacyScript,
        projectType: "general",
        learn: false,
      }),
    );

    expect(res.status).toBe(200);
    const data = await res.json();
    expect(data.beats).toHaveLength(2);
    expect(data.beats[0].kind).toBe("rail");
    expect(data.version).toBeUndefined();
  });
});
