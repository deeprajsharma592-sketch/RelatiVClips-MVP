import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { captureReferral, claimPendingReferral, pendingReferral, saveReferral } from "./referrals";

beforeEach(() => {
  vi.stubGlobal("document", { cookie: "" });
  vi.stubGlobal("window", { location: { hostname: "relativclips.com" } });
  vi.stubGlobal("fetch", vi.fn());
});

afterEach(() => { vi.unstubAllGlobals(); });

it("carries a normalized link across auth screens and lets the user clear it", () => {
  expect(captureReferral(new URLSearchParams("?ref=%20ab23CD%20"))).toBe("AB23CD");
  expect(document.cookie).toContain("Domain=.relativclips.com");
  expect(captureReferral(new URLSearchParams())).toBe("AB23CD");
  saveReferral("");
  expect(pendingReferral()).toBe("");
  expect(captureReferral(new URLSearchParams("?ref=bad%3Bcode"))).toBe("");
});

it.each([200, 400, 409, 422])("claims once and clears terminal response %i", async status => {
  saveReferral("ABC123");
  vi.mocked(fetch).mockResolvedValue(new Response(null, { status }));
  await Promise.all([claimPendingReferral(), claimPendingReferral()]);
  await claimPendingReferral();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith("/api/proxy/api/v1/referrals/claim", expect.objectContaining({
    method: "POST", body: JSON.stringify({ code: "ABC123" }),
  }));
  expect(pendingReferral()).toBe("");
});

it("retains the code across session and service failures", async () => {
  saveReferral("ABC123");
  for (const status of [401, 403, 502]) {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status }));
    await claimPendingReferral();
    expect(pendingReferral()).toBe("ABC123");
  }
});
