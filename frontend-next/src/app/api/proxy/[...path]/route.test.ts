import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { mockGetUser, mockGetSession, mockRefreshSession } = vi.hoisted(() => ({
  mockGetUser: vi.fn(),
  mockGetSession: vi.fn(),
  mockRefreshSession: vi.fn(),
}));

vi.mock("@supabase/ssr", () => ({
  createServerClient: () => ({
    auth: {
      getUser: mockGetUser,
      getSession: mockGetSession,
      refreshSession: mockRefreshSession,
    },
  }),
}));

vi.mock("@/lib/supabase/config", () => ({
  authCookieOptions: () => ({}),
  getSupabasePublicConfig: () => ({
    url: "https://example.supabase.co",
    key: "anon-key",
  }),
}));

vi.mock("@/lib/backend-base", () => ({
  getBackendBase: () => "https://api.example.test",
}));

import { GET, OPTIONS, POST } from "./route";

function preflight(origin?: string) {
  return new NextRequest("https://www.relativclips.com/api/proxy/health", {
    method: "OPTIONS",
    headers: origin ? { origin } : undefined,
  });
}

describe("/api/proxy CORS preflight", () => {
  it("allows the two production origins with credentials", async () => {
    for (const origin of ["https://relativclips.com", "https://www.relativclips.com"]) {
      const res = await OPTIONS(preflight(origin));
      expect(res.status).toBe(204);
      expect(res.headers.get("access-control-allow-origin")).toBe(origin);
      expect(res.headers.get("access-control-allow-credentials")).toBe("true");
      expect(res.headers.get("vary")).toBe("Origin");
    }
  });

  it("does not reflect arbitrary or null origins", async () => {
    for (const origin of ["https://evil.example", "null"]) {
      const res = await OPTIONS(preflight(origin));
      expect(res.status).toBe(204);
      expect(res.headers.get("access-control-allow-origin")).toBeNull();
      expect(res.headers.get("access-control-allow-credentials")).toBeNull();
      expect(res.headers.get("vary")).toBe("Origin");
    }
  });
});

describe("/api/proxy Supabase auth error resilience", () => {
  beforeEach(() => {
    mockGetUser.mockReset();
    mockGetSession.mockReset();
    mockRefreshSession.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("still forwards the existing access token when refreshSession throws", async () => {
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "token-123", expires_at: 1 } },
    });
    mockRefreshSession.mockRejectedValue(new Error("supabase transient outage"));

    const upstreamFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ task_id: "t1", status: "queued" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", upstreamFetch);

    const req = new NextRequest("https://www.relativclips.com/api/proxy/api/v1/process/youtube", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" }),
    });

    const res = await POST(req, { params: Promise.resolve({ path: ["api", "v1", "process", "youtube"] }) });
    expect(res.status).toBe(200);
    const [, init] = upstreamFetch.mock.calls[0] as [string, RequestInit];
    expect((init.headers as Headers).get("authorization")).toBe("Bearer token-123");
  });

  it("forwards cleanly instead of crashing 500 when getSession throws on non-download routes", async () => {
    mockGetSession.mockRejectedValue(new Error("corrupt session store"));

    const upstreamFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not authenticated" }), {
        status: 401,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", upstreamFetch);

    const req = new NextRequest("https://www.relativclips.com/api/proxy/api/v1/process/youtube", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" }),
    });

    const res = await POST(req, { params: Promise.resolve({ path: ["api", "v1", "process", "youtube"] }) });
    expect(res.status).toBe(401);
  });

  it("fails closed with structured 503 JSON when download verification throws", async () => {
    mockGetUser.mockRejectedValue(new Error("auth check timeout"));
    const upstreamFetch = vi.fn();
    vi.stubGlobal("fetch", upstreamFetch);

    const req = new NextRequest("https://www.relativclips.com/api/proxy/api/v1/download/c1?download=1", {
      method: "GET",
    });

    const res = await GET(req, { params: Promise.resolve({ path: ["api", "v1", "download", "c1"] }) });
    expect(res.status).toBe(503);
    const body = await res.json();
    expect(body.detail).toContain("download session");
    expect(upstreamFetch).not.toHaveBeenCalled();
  });

  it("passes media 307 redirects straight to the browser instead of tunneling bytes through Vercel", async () => {
    mockGetSession.mockResolvedValue({
      data: { session: { access_token: "token-123", expires_at: 9999999999 } },
    });
    const upstreamFetch = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 307,
        headers: { location: "https://r2.example.test/clips/c1.mp4?sig=abc" },
      }),
    );
    vi.stubGlobal("fetch", upstreamFetch);

    const req = new NextRequest("https://www.relativclips.com/api/proxy/download/c1", {
      method: "GET",
    });

    const res = await GET(req, { params: Promise.resolve({ path: ["download", "c1"] }) });
    expect(res.status).toBe(307);
    expect(res.headers.get("location")).toBe("https://r2.example.test/clips/c1.mp4?sig=abc");
    const [, init] = upstreamFetch.mock.calls[0] as [string, RequestInit];
    expect(init.redirect).toBe("manual");
  });
});

describe("unified editing timeouts", () => {
  it.each([
    ["sessions", 240_000],
    ["sessions/ue_test/export", 240_000],
    ["sessions/ue_test/revise", 240_000],
    ["sessions/ue_test/restore-take", 240_000],
    ["sessions/ue_test/undo", 25_000],
    ["sessions/ue_test/export/extra", 25_000],
  ])("applies the expected deadline to POST %s", async (route, deadline) => {
    vi.useFakeTimers();
    try {
      mockGetSession.mockResolvedValue({ data: { session: null } });
      const path = "api/v1/edit/unified/" + route;
      let signal: AbortSignal | undefined;
      vi.stubGlobal("fetch", (_url: string, init: RequestInit) => {
        signal = init.signal!;
        return new Promise<Response>((resolve) => {
          signal!.addEventListener("abort", () => resolve(new Response(null, { status: 504 })));
        });
      });
      const result = POST(new NextRequest("https://relativclips.com/api/proxy/" + path, {
        method: "POST",
      }), { params: Promise.resolve({ path: path.split("/") }) });
      await vi.advanceTimersByTimeAsync(deadline - 1);
      expect(signal?.aborted).toBe(false);
      await vi.advanceTimersByTimeAsync(1);
      expect(signal?.aborted).toBe(true);
      await result;
    } finally {
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });
});
