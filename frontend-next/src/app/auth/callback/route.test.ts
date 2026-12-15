import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { cookies, headers } from "next/headers";
import { middleware } from "@/middleware";
import {
  GOOGLE_AUTH_NEXT_COOKIE,
  safeAuthDestination,
} from "@/lib/auth-destination";
import { GET } from "./route";

vi.mock("next/headers", () => ({ cookies: vi.fn(), headers: vi.fn() }));

const origin = "https://relativclips.com";
const token = "sb-example-auth-token";
const verifier = token + "-code-verifier";

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "https://example.supabase.co");
  vi.stubEnv("NEXT_PUBLIC_ENABLE_STUDIO_SUBDOMAIN", "false");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetAllMocks();
});

describe("Studio sign-in", () => {
  it.each(["/dashboard", "/process?taskId=abc#clip-2"])(
    "finishes a Site URL fallback once and opens %s",
    async (next) => {
      const landing = new NextRequest(origin + "/?code=once&next=/login");
      landing.cookies.set(verifier, JSON.stringify("test-verifier"));
      const hop = await middleware(landing);
      expect(hop.headers.get("location")).toBe(
        origin + "/auth/callback?code=once",
      );

      const callback = new NextRequest(hop.headers.get("location")!);
      callback.cookies.set(verifier, JSON.stringify("test-verifier"));
      callback.cookies.set(GOOGLE_AUTH_NEXT_COOKIE, next);
      callback.cookies.set("relativ-referral", "abc123");
      expect((await middleware(callback)).headers.get("location")).toBeNull();

      const studio = new NextRequest(origin + next);
      const set = vi.fn((name: string, value: string) =>
        studio.cookies.set(name, value),
      );
      vi.mocked(cookies).mockResolvedValue({
        getAll: () => callback.cookies.getAll(),
        set,
      } as unknown as Awaited<ReturnType<typeof cookies>>);
      vi.mocked(headers).mockResolvedValue(
        new Headers({ host: "relativclips.com" }),
      );
      const exchange = vi.fn(async () =>
        Response.json({
          access_token: "test-access",
          refresh_token: "test-refresh",
          token_type: "bearer",
          expires_in: 3600,
          user: { id: "creator" },
        }),
      );
      vi.stubGlobal("fetch", exchange);
      const result = await GET(callback);
      expect(result.headers.get("location")).toBe(origin + next);
      expect(result.cookies.get(GOOGLE_AUTH_NEXT_COOKIE)?.value).toBe("");
      expect(result.cookies.get("relativ-referral")?.value).toBe("ABC123");
      expect(set).toHaveBeenCalledWith(
        token,
        expect.any(String),
        expect.objectContaining({ domain: ".relativclips.com", secure: true }),
      );
      expect((await middleware(studio)).headers.get("location")).toBeNull();
      expect(exchange).toHaveBeenCalledTimes(1);
    },
  );

  it("sends an invalid session to login once and preserves the Studio destination", async () => {
    const request = new NextRequest(origin + "/dashboard?tab=clips");
    request.cookies.set(token, "invalid");
    const response = await middleware(request);
    const login = new NextRequest(response.headers.get("location")!);
    expect(login.nextUrl.pathname).toBe("/login");
    expect(login.nextUrl.searchParams.get("next")).toBe("/dashboard?tab=clips");
    expect((await middleware(login)).headers.get("location")).toBeNull();
  });

  it("leaves unrelated homepage links alone", async () => {
    const response = await middleware(new NextRequest(origin + "/?code=promo"));
    expect(response.headers.get("location")).toBeNull();
  });

  it("keeps a failed exchange on login even with a stale session cookie", async () => {
    const result = await GET(
      new NextRequest(origin + "/auth/callback?error=access_denied"),
    );
    const login = new NextRequest(result.headers.get("location")!);
    login.cookies.set(token, "invalid");
    expect(login.nextUrl.pathname).toBe("/login");
    expect((await middleware(login)).headers.get("location")).toBeNull();
  });

  it("never sends a successful sign-in back to an auth page", () => {
    for (const path of [
      "/login?next=/dashboard",
      "/signup",
      "/auth/callback",
      "/a/../login",
    ]) {
      expect(safeAuthDestination(path)).toBeNull();
    }
  });
});
