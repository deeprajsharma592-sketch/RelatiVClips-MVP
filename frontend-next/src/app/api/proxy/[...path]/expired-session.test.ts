import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const {
  mockGetUser,
  mockGetSession,
  mockRefreshSession,
  mockCreateServerClient,
  mockAuthCookieOptions,
} = vi.hoisted(() => ({
  mockGetUser: vi.fn(),
  mockGetSession: vi.fn(),
  mockRefreshSession: vi.fn(),
  mockCreateServerClient: vi.fn(),
  mockAuthCookieOptions: vi.fn((hostname: string) => ({
    domain: hostname === "relativclips.com" ? ".relativclips.com" : undefined,
    path: "/",
    sameSite: "lax" as const,
    secure: hostname === "relativclips.com",
  })),
}));

vi.mock("@supabase/ssr", () => ({
  createServerClient: mockCreateServerClient,
}));

vi.mock("@/lib/supabase/config", () => ({
  authCookieOptions: mockAuthCookieOptions,
  getSupabasePublicConfig: () => ({
    url: "https://supabase.example.test",
    key: "synthetic-publishable-key",
  }),
}));

vi.mock("@/lib/backend-base", () => ({
  getBackendBase: () => "https://api.example.test",
}));

import { GET, POST } from "./route";

const FIXED_NOW_MS = Date.parse("2027-01-02T10:00:00Z");
const NOW_SEC = Math.floor(FIXED_NOW_MS / 1000);

type CapturedCookie = { name: string; value: string; options?: Record<string, unknown> };

function installSupabaseClient(cookiesToWrite: CapturedCookie[] = []) {
  let capturedCookieOpts: Record<string, unknown> | undefined;
  let capturedRequestCookies: Array<{ name: string; value: string }> = [];

  mockCreateServerClient.mockImplementation(
    (
      _url: string,
      _key: string,
      options: {
        cookieOptions: Record<string, unknown>;
        cookies: {
          getAll: () => Array<{ name: string; value: string }>;
          setAll: (cookies: CapturedCookie[]) => void;
        };
      },
    ) => {
      capturedCookieOpts = options.cookieOptions;
      capturedRequestCookies = options.cookies.getAll();
      return {
        auth: {
          getUser: async () => mockGetUser(),
          getSession: async () => mockGetSession(),
          refreshSession: async () => {
            const result = await mockRefreshSession();
            if (cookiesToWrite.length > 0) {
              options.cookies.setAll(cookiesToWrite);
            }
            return result;
          },
        },
      };
    },
  );

  return {
    get cookieOptions() {
      return capturedCookieOpts;
    },
    get requestCookies() {
      return capturedRequestCookies;
    },
  };
}

function makeUpstream(status = 200, body: unknown = { ok: true }, extraHeaders?: HeadersInit) {
  const headers = new Headers({ "content-type": "application/json" });
  if (extraHeaders) {
    new Headers(extraHeaders).forEach((value, key) => headers.set(key, value));
  }
  return vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers }));
}

function makeParams(pathStr: string) {
  return { params: Promise.resolve({ path: pathStr.split("/") }) };
}

describe("/api/proxy expired Supabase session regressions", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(FIXED_NOW_MS);
    mockGetUser.mockReset();
    mockGetSession.mockReset();
    mockRefreshSession.mockReset();
    mockCreateServerClient.mockReset();
    mockAuthCookieOptions.mockClear();
    installSupabaseClient();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("refreshes an expired session, forwards only the fresh bearer, and persists refreshed cookies", async () => {
    const clientCapture = installSupabaseClient([
      {
        name: "sb-project-auth-token",
        value: "refreshed-cookie-payload",
        options: { path: "/", sameSite: "lax", httpOnly: true },
      },
    ]);
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "expired-jwt", expires_at: NOW_SEC - 30 } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: { access_token: "fresh-jwt", expires_at: NOW_SEC + 3600 } },
      error: null,
    });

    const upstreamFetch = makeUpstream(200, { user: { id: "u1" } });
    vi.stubGlobal("fetch", upstreamFetch);

    const req = new NextRequest("https://relativclips.com/api/proxy/api/v1/auth/me", {
      method: "GET",
      headers: {
        authorization: "Bearer browser-spoofed-jwt",
        cookie:
          "sb-project-auth-token=stale; third_party=dropme; relativ_session=passkey-tok; relativ_admin_2fa=twofa-tok",
      },
    });

    const res = await GET(req, makeParams("api/v1/auth/me"));
    expect(res.status).toBe(200);
    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    expect(mockAuthCookieOptions).toHaveBeenCalledWith("relativclips.com");
    expect(clientCapture.cookieOptions).toMatchObject({ domain: ".relativclips.com", secure: true });
    expect(clientCapture.requestCookies.some((c) => c.name === "sb-project-auth-token")).toBe(true);

    const [url, init] = upstreamFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.example.test/api/v1/auth/me");
    const sentHeaders = init.headers as Headers;
    expect(sentHeaders.get("authorization")).toBe("Bearer fresh-jwt");
    expect(sentHeaders.get("cookie")).toBe("relativ_session=passkey-tok; relativ_admin_2fa=twofa-tok");

    const setCookie = res.headers.getSetCookie().join("; ");
    expect(setCookie).toContain("sb-project-auth-token=refreshed-cookie-payload");
    expect(setCookie).toContain(`Max-Age=${60 * 60 * 24 * 365}`);
  });

  it("refreshes proactively when strictly under the 120s expiry window and skips refresh at 120s", async () => {
    const upstreamFetch = makeUpstream(200, { ok: true });
    vi.stubGlobal("fetch", upstreamFetch);

    // 119 seconds left -> proactive refresh
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "near-expiry-jwt", expires_at: NOW_SEC + 119 } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: { access_token: "rotated-jwt", expires_at: NOW_SEC + 3600 } },
      error: null,
    });
    const nearRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/credits"),
      makeParams("api/v1/credits"),
    );
    expect(nearRes.status).toBe(200);
    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    expect(((upstreamFetch.mock.calls[0] as [string, RequestInit])[1].headers as Headers).get("authorization"))
      .toBe("Bearer rotated-jwt");

    // Exactly 120 seconds left -> still outside refresh threshold
    mockRefreshSession.mockClear();
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "boundary-jwt", expires_at: NOW_SEC + 120 } },
    });
    const boundaryRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/credits"),
      makeParams("api/v1/credits"),
    );
    expect(boundaryRes.status).toBe(200);
    expect(mockRefreshSession).not.toHaveBeenCalled();
    expect(((upstreamFetch.mock.calls[1] as [string, RequestInit])[1].headers as Headers).get("authorization"))
      .toBe("Bearer boundary-jwt");
  });

  it("refreshes when expires_at is missing on a stored session", async () => {
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "no-expiry-jwt" } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: { access_token: "fresh-after-missing-exp", expires_at: NOW_SEC + 3600 } },
      error: null,
    });
    const upstreamFetch = makeUpstream(200, { ok: true });
    vi.stubGlobal("fetch", upstreamFetch);

    const res = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/auth/me"),
      makeParams("api/v1/auth/me"),
    );
    expect(res.status).toBe(200);
    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    expect(((upstreamFetch.mock.calls[0] as [string, RequestInit])[1].headers as Headers).get("authorization"))
      .toBe("Bearer fresh-after-missing-exp");
  });

  it("preserves maxAge=0 cookie clears and passes through 401 when refresh returns no session", async () => {
    installSupabaseClient([
      {
        name: "sb-project-auth-token",
        value: "",
        options: { path: "/", maxAge: 0 },
      },
    ]);
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "dead-expired-jwt", expires_at: NOW_SEC - 600 } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: null },
      error: { message: "Invalid Refresh Token: Refresh Token Not Found" },
    });
    const upstreamFetch = makeUpstream(401, { detail: "Your session is invalid or expired" });
    vi.stubGlobal("fetch", upstreamFetch);

    const res = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/auth/me"),
      makeParams("api/v1/auth/me"),
    );
    expect(res.status).toBe(401);
    expect(await res.json()).toEqual({ detail: "Your session is invalid or expired" });
    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    // Current proxy behavior keeps the old token when refresh resolves { session: null },
    // relying on FastAPI to reject with 401 while clearing the dead cookie on the response.
    expect(((upstreamFetch.mock.calls[0] as [string, RequestInit])[1].headers as Headers).get("authorization"))
      .toBe("Bearer dead-expired-jwt");
    const setCookie = res.headers.getSetCookie().join("; ");
    expect(setCookie).toContain("sb-project-auth-token=");
    expect(setCookie).toContain("Max-Age=0");
  });

  it("never forwards a browser-spoofed Authorization header when no Supabase session exists", async () => {
    mockGetSession.mockResolvedValue({ data: { session: null } });
    const upstreamFetch = makeUpstream(401, { detail: "Not authenticated" });
    vi.stubGlobal("fetch", upstreamFetch);

    const res = await POST(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/campaigns", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          authorization: "Bearer forged-client-token",
          cookie: "sb-project-auth-token=stale-dead-cookie",
        },
        body: JSON.stringify({ name: "Spoofed" }),
      }),
      makeParams("api/v1/campaigns"),
    );

    expect(res.status).toBe(401);
    const [, init] = upstreamFetch.mock.calls[0] as [string, RequestInit];
    const sentHeaders = init.headers as Headers;
    expect(sentHeaders.get("authorization")).toBeNull();
    expect(sentHeaders.get("cookie")).toBeNull();
  });

  it("fails closed with 401 on download and legacy clip routes when getUser rejects an expired session", async () => {
    const upstreamFetch = makeUpstream(200, { leaked: true });
    vi.stubGlobal("fetch", upstreamFetch);

    for (const [rawUrl, pathStr] of [
      ["https://relativclips.com/api/proxy/api/v1/download/clip-1?download=1", "api/v1/download/clip-1"],
      ["https://relativclips.com/api/proxy/clips/clip-1", "clips/clip-1"],
    ] as const) {
      mockGetUser.mockResolvedValue({
        data: { user: null },
        error: { message: "JWT expired" },
      });
      mockGetSession.mockClear();
      mockRefreshSession.mockClear();

      const res = await GET(
        new NextRequest(rawUrl, {
          headers: { authorization: "Bearer attacker-spoofed-token" },
        }),
        makeParams(pathStr),
      );
      expect(res.status).toBe(401);
      expect(await res.json()).toEqual({ detail: "Sign in to download this clip." });
      expect(mockGetSession).not.toHaveBeenCalled();
      expect(mockRefreshSession).not.toHaveBeenCalled();
      expect(upstreamFetch).not.toHaveBeenCalled();
    }
  });

  it("fails closed with 401 on download routes when getUser returns null user or no access token remains", async () => {
    const upstreamFetch = makeUpstream(200, { leaked: true });
    vi.stubGlobal("fetch", upstreamFetch);

    mockGetUser.mockResolvedValue({ data: { user: null }, error: null });
    const nullUserRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/download/clip-2?download=1"),
      makeParams("api/v1/download/clip-2"),
    );
    expect(nullUserRes.status).toBe(401);
    expect(upstreamFetch).not.toHaveBeenCalled();

    mockGetUser.mockResolvedValue({ data: { user: { id: "u1" } }, error: null });
    mockGetSession.mockResolvedValue({ data: { session: null } });
    const noTokenRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/clips/clip-2"),
      makeParams("clips/clip-2"),
    );
    expect(noTokenRes.status).toBe(401);
    expect(await noTokenRes.json()).toEqual({ detail: "Sign in to download this clip." });
    expect(upstreamFetch).not.toHaveBeenCalled();
  });

  it("refreshes a near-expiry download session after getUser succeeds and disables caching", async () => {
    installSupabaseClient([
      {
        name: "sb-project-auth-token",
        value: "dl-rotated",
        options: { path: "/" },
      },
    ]);
    mockGetUser.mockResolvedValue({ data: { user: { id: "u1" } }, error: null });
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "dl-old", expires_at: NOW_SEC + 30 } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: { access_token: "dl-fresh", expires_at: NOW_SEC + 3600 } },
      error: null,
    });
    const upstreamFetch = vi.fn().mockResolvedValue(
      new Response(new Uint8Array([1, 2, 3]), {
        status: 200,
        headers: { "content-type": "video/mp4" },
      }),
    );
    vi.stubGlobal("fetch", upstreamFetch);

    const res = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/download/clip-3?download=1"),
      makeParams("api/v1/download/clip-3"),
    );
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("private, no-store");
    expect(res.headers.getSetCookie().join("; ")).toContain("sb-project-auth-token=dl-rotated");
    const [url, init] = upstreamFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.example.test/download/clip-3?download=1");
    expect((init.headers as Headers).get("authorization")).toBe("Bearer dl-fresh");
  });

  it("preserves refreshed or cleared Supabase cookies on media redirects and upstream 502 errors", async () => {
    installSupabaseClient([
      { name: "sb-project-auth-token", value: "kept-on-redirect", options: { path: "/" } },
    ]);
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "old", expires_at: NOW_SEC - 1 } },
    });
    mockRefreshSession.mockResolvedValue({
      data: { session: { access_token: "new", expires_at: NOW_SEC + 3600 } },
      error: null,
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(null, {
          status: 307,
          headers: { location: "https://r2.example.test/preview.mp4?sig=ok" },
        }),
      ),
    );

    const redirectRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/download/clip-4"),
      makeParams("api/v1/download/clip-4"),
    );
    expect(redirectRes.status).toBe(307);
    expect(redirectRes.headers.get("cache-control")).toBe("private, no-store");
    expect(redirectRes.headers.getSetCookie().join("; ")).toContain("kept-on-redirect");

    installSupabaseClient([
      { name: "sb-project-auth-token", value: "", options: { path: "/", maxAge: 0 } },
    ]);
    mockRefreshSession.mockResolvedValue({ data: { session: null }, error: { message: "expired" } });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("connection reset")));

    const errorRes = await GET(
      new NextRequest("https://relativclips.com/api/proxy/api/v1/auth/me"),
      makeParams("api/v1/auth/me"),
    );
    expect(errorRes.status).toBe(502);
    const setCookie = errorRes.headers.getSetCookie().join("; ");
    expect(setCookie).toContain("sb-project-auth-token=");
    expect(setCookie).toContain("Max-Age=0");
  });
});
