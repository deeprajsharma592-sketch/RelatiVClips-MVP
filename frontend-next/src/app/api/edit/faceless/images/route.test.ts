import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FACELESS_IMAGE_MODELS } from "@/app/edit/studio/faceless-story";

const getUser = vi.hoisted(() => vi.fn());
const lookupMock = vi.hoisted(() => vi.fn());
vi.mock("node:dns/promises", () => ({
  lookup: lookupMock,
}));
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser } }),
}));

import { POST } from "./route";

const origin = "https://www.relativclips.com";
const fetchMock = vi.fn();

// Valid 1x1 PNG header + body bytes
const PNG_BYTES = Buffer.from([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
  0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
]);
const PNG_B64 = PNG_BYTES.toString("base64");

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
  beforeEach(() => {
    fetchMock.mockReset();
    lookupMock.mockReset();
    lookupMock.mockResolvedValue([{ address: "93.184.216.34", family: 4 }]);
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
    expect(firstJson.mimeType).toBe("image/png");
    expect(firstJson.dataUrl).toBe(`data:image/png;base64,${PNG_B64}`);
    expect(firstJson.costUsd).toBe(0.0123);
    expect(firstJson.cached).toBe(false);
    expect(firstJson.fallback).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const reqInit = fetchMock.mock.calls[0][1];
    expect(reqInit.headers.Authorization).toBe("Bearer img-key-fixture");
    expect(JSON.parse(reqInit.body).size).toBe("768x1344");

    // Second identical request hits cache
    const second = await POST(makeReq(body));
    expect(second.status).toBe(200);
    const secondJson = await second.json();
    expect(secondJson.cached).toBe(true);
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
    expect(lookupMock).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    fetchMock.mockResolvedValueOnce(new Response("Not found", { status: 404 }));
    expect((await POST(makeReq({ frameId: "k4", prompt: "missing endpoint" }))).status).toBe(502);
  });

  it("blocks non-443 ports, credential URLs, reserved IPv4 ranges, private DNS targets, and redirects", async () => {
    getUser.mockResolvedValue(makeUser("img-ssrf-hardened-user"));

    const blockedUrls = [
      "https://cdn.example.com:8443/img.png",
      "https://user:pass@cdn.example.com/img.png",
      "https://user@cdn.example.com/img.png",
      "https://198.18.0.1/img.png",
      "https://192.0.0.1/img.png",
      "https://224.0.0.1/img.png",
      "https://240.0.0.1/img.png",
    ];
    for (const [idx, url] of blockedUrls.entries()) {
      fetchMock.mockResolvedValueOnce(Response.json({ data: [{ url }] }));
      const res = await POST(makeReq({ frameId: `k${idx + 1}`, prompt: `blocked url ${idx}` }));
      expect(res.status).toBe(502);
    }
    expect(lookupMock).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(blockedUrls.length);

    lookupMock.mockResolvedValueOnce([
      { address: "93.184.216.34", family: 4 },
      { address: "198.18.1.5", family: 4 },
    ]);
    fetchMock.mockResolvedValueOnce(
      Response.json({ data: [{ url: "https://rebind.example.com/img.png" }] }),
    );
    expect(
      (await POST(makeReq({ frameId: "k8", prompt: "dns rebind private ip" }))).status,
    ).toBe(502);
    expect(lookupMock).toHaveBeenCalledWith("rebind.example.com", {
      all: true,
      verbatim: true,
    });
    expect(fetchMock).toHaveBeenCalledTimes(blockedUrls.length + 1);

    lookupMock.mockResolvedValueOnce([{ address: "93.184.216.34", family: 4 }]);
    fetchMock
      .mockResolvedValueOnce(
        Response.json({ data: [{ url: "https://cdn.example.com/redirect.png" }] }),
      )
      .mockResolvedValueOnce(
        new Response(null, {
          status: 302,
          headers: { location: "https://127.0.0.1/internal.png" },
        }),
      );
    const redirRes = await POST(makeReq({ frameId: "k9", prompt: "redirect image" }));
    expect(redirRes.status).toBe(502);
    expect(fetchMock.mock.calls.at(-1)?.[1]?.redirect).toBe("manual");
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
