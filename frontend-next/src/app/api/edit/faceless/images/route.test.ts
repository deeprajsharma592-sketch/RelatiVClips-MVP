import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FACELESS_IMAGE_MODELS } from "@/app/edit/studio/faceless-story";

import sharp from "sharp";
const getSession = vi.hoisted(() => vi.fn());
const rpc = vi.hoisted(() => vi.fn());
const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser, getSession }, rpc }),
}));

import { POST } from "./route";

const origin = "https://www.relativclips.com";
const fetchMock = vi.fn();

let PNG_B64: string;
function makeReq(
  body: unknown,
  opts: { host?: string; contentType?: string } = {},
) {
  return new Request(origin + "/api/edit/faceless/images", {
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

describe("POST /api/edit/faceless/images", () => {
  beforeEach(async () => {
    PNG_B64 = (await sharp({ create: { width: 90, height: 160, channels: 3,
      background: "blue" } }).png().toBuffer()).toString("base64");
    rpc.mockReset().mockResolvedValue({data:true});
    vi.stubEnv("BACKEND_BASE_URL", "");
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("OPENROUTER_IMAGE_API_KEY", "img-key-fixture");
    vi.stubEnv("OPENROUTER_API_KEY", "");
    vi.stubEnv("OPENROUTER_IMAGE_MODEL", "");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("keeps unmetered images restricted after public launch", async () => {
    vi.stubEnv("EDIT_PUBLIC_LAUNCH", "1");
    vi.stubEnv("EDIT_ALLOWED_EMAILS", "");
    const account = makeUser("public");
    account.data.user.email = "public@example.com";
    getUser.mockResolvedValueOnce(account);
    expect((await POST(makeReq({ frameId: "k1", prompt: "alley" }))).status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("enforces same-origin, auth, allowlist, byo rejection, and missing key 503", async () => {
    expect(
      (await POST(makeReq({ frameId: "k1", prompt: "alley" }, { host: "https://evil.example" }))).status,
    ).toBe(403);
    expect(
      (await POST(makeReq({ frameId: "k1", prompt: "alley" }, { contentType: "text/plain" }))).status,
    ).toBe(403);

    getUser.mockResolvedValueOnce({ data: { user: null } });
    expect((await POST(makeReq({ frameId: "k1", prompt: "alley" }))).status).toBe(403);

    getUser.mockResolvedValue(makeUser("img-validate"));
    expect((await POST(makeReq({ frameId: "x1", prompt: "alley" }))).status).toBe(400);
    expect((await POST(makeReq({ frameId: "k1", prompt: "" }))).status).toBe(400);
    expect((await POST(makeReq({ frameId: "k1", prompt: "ok", imageTier: "byo" }))).status).toBe(400);
    expect(
      (await POST(makeReq({ frameId: "k1", prompt: "ok", model: "unapproved/evil-model" }))).status,
    ).toBe(400);

    vi.stubEnv("OPENROUTER_IMAGE_API_KEY", "");
    vi.stubEnv("OPENROUTER_API_KEY", "");
    expect((await POST(makeReq({ frameId: "k1", prompt: "rainy alley" }))).status).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("calls OpenRouter, validates PNG magic bytes, reads usage.cost, caches hits, and respects forceRefresh", async () => {
    getUser.mockResolvedValue(makeUser("img-cache-user"));
    fetchMock.mockResolvedValueOnce(
      Response.json({
        data: [{ b64_json: PNG_B64 }],
        usage: { cost: 0.0123 },
      }),
    );

    const body = {
      frameId: "k1",
      prompt: "Rainy neon alley with metal locker",
      imageTier: "standard",
      visualBible: {
        styleName: "Noir",
        artDirection: "2D graphic novel",
        palette: {
          bg: "#090D16",
          secondary: "#151D2E",
          accent: "#E6392F",
          highlight: "#F4C95D",
          text: "#F8F6F1",
        },
        lighting: "sodium streetlamp",
        lens: "35mm",
        negativeRules: "no text",
      },
    };

    const first = await POST(makeReq(body));
    expect(first.status).toBe(200);
    expect(first.headers.get("Cache-Control")).toBe("private, no-store");
    const firstJson = await first.json();
    expect(firstJson.model).toBe(FACELESS_IMAGE_MODELS.standard.id);
    expect(firstJson.mimeType).toBe("image/jpeg");
    expect(await sharp(Buffer.from(firstJson.dataUrl.split(",")[1], "base64")).metadata())
      .toMatchObject({ width: 1080, height: 1920, format: "jpeg" });
    expect(firstJson.costUsd).toBe(0.0123);
    expect(firstJson.cached).toBe(false);
    expect(firstJson.fallback).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const reqInit = fetchMock.mock.calls[0][1];
    expect(reqInit.headers.Authorization).toBe("Bearer img-key-fixture");
    expect(JSON.parse(reqInit.body).aspect_ratio).toBe("9:16");

    // Second identical request hits cache
    const second = await POST(makeReq(body));
    expect(second.status).toBe(200);
    const secondJson = await second.json();
    expect(secondJson.cached).toBe(true);
    expect(rpc).toHaveBeenCalledTimes(1);
    expect(secondJson.costUsd).toBe(0);
    expect(secondJson.promptHash).toBe(firstJson.promptHash);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // forceRefresh bypasses cache
    fetchMock.mockResolvedValueOnce(
      Response.json({
        data: [{ b64_json: PNG_B64 }],
      }),
    );
    const third = await POST(makeReq({ ...body, forceRefresh: true }));
    expect(third.status).toBe(200);
    const thirdJson = await third.json();
    expect(thirdJson.cached).toBe(false);
    expect(thirdJson.costUsd).toBe(FACELESS_IMAGE_MODELS.standard.costPerImageUsd);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("rejects non-image magic bytes and private URLs, and handles 404/405 cleanly", async () => {
    getUser.mockResolvedValue(makeUser("img-magic-user"));

    fetchMock.mockResolvedValueOnce(
      Response.json({
        data: [{ b64_json: Buffer.from("<html>not an image</html>").toString("base64") }],
      }),
    );
    expect((await POST(makeReq({ frameId: "k2", prompt: "fake svg" }))).status).toBe(502);

    fetchMock.mockResolvedValueOnce(
      Response.json({
        data: [{ url: "https://127.0.0.1/secret.png" }],
      }),
    );
    expect((await POST(makeReq({ frameId: "k3", prompt: "ssrf test" }))).status).toBe(502);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    fetchMock.mockResolvedValueOnce(new Response("Not found", { status: 404 }));
    expect((await POST(makeReq({ frameId: "k4", prompt: "missing endpoint" }))).status).toBe(502);
  });

  it("never follows external image URLs", async () => {
    getUser.mockResolvedValue(makeUser("img-url-test"));
    fetchMock.mockResolvedValueOnce(Response.json({data:[{url:"https://cdn.example.com/image.png"}]}));
    expect((await POST(makeReq({frameId:"k1",prompt:"test"}))).status).toBe(502);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("uses the authenticated Azure service without an image key and honors its cache", async () => {
    getUser.mockResolvedValue(makeUser("img-azure-test"));
    vi.stubEnv("BACKEND_BASE_URL", "https://example.com/");
    vi.stubEnv("OPENROUTER_IMAGE_API_KEY", "");
    getSession.mockResolvedValue({data:{session:{access_token:"fixture"}}});
    fetchMock.mockResolvedValueOnce(Response.json({frames:[{
      frame_id:"k1", data_url:"data:image/png;base64,"+PNG_B64,
      cached:true, cost_usd:0.0123, fallback:false,
    }]}));
    const req = makeReq({frameId:"k1",prompt:"rain"});
    const res = await POST(req);
    expect(await res.json()).toMatchObject({cached:true, costUsd:0, mimeType:"image/jpeg"});
    expect(rpc).not.toHaveBeenCalled(); // Azure claims the shared quota.
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("https://example.com/api/v1/faceless/images");
    expect(options.headers.Authorization).toBe("Bearer fixture");
    expect(JSON.parse(options.body).keyframes).toEqual([{id:"k1", prompt:"rain"}]);
  });

  it("enforces quota before generation", async () => {
    getUser.mockResolvedValue(makeUser("img-quota-test"));
    rpc.mockResolvedValueOnce({data:false});
    expect((await POST(makeReq({frameId:"k1",prompt:"rain"}))).status).toBe(429);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("caps concurrent in-flight image calls per user at 3", async () => {
    getUser.mockResolvedValue(makeUser("img-concurrency-user"));
    const resolvers: Array<(res: Response) => void> = [];
    fetchMock.mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolvers.push(resolve);
        }),
    );

    const p1 = POST(makeReq({ frameId: "k1", prompt: "unique prompt one" }));
    const p2 = POST(makeReq({ frameId: "k2", prompt: "unique prompt two" }));
    const p3 = POST(makeReq({ frameId: "k3", prompt: "unique prompt three" }));
    await vi.waitFor(() => expect(resolvers).toHaveLength(3));

    const p4 = await POST(makeReq({ frameId: "k4", prompt: "unique prompt four" }));
    expect(p4.status).toBe(429);

    for (const resolve of resolvers) {
      resolve(Response.json({ data: [{ b64_json: PNG_B64 }] }));
    }
    const results = await Promise.all([p1, p2, p3]);
    expect(results.map((r) => r.status)).toEqual([200, 200, 200]);
  });
});
