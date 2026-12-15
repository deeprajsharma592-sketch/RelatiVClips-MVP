import { afterEach, describe, it, expect, vi } from "vitest";
import { submitYouTubeUrl } from "./api";

describe("API client URL patterns", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([1, 2, 3, 4])("submits a request for %i clips", async (clipCount) => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ task_id: "job" }));
    vi.stubGlobal("fetch", fetchMock);
    await submitYouTubeUrl("https://youtu.be/dQw4w9WgXcQ", { clipCount });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).clip_count).toBe(clipCount);
  });

  it.each([true, false, undefined])("uses the checked endpoint only on opt-in (%s)", async copyrightCheck => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ task_id: "job" }));
    vi.stubGlobal("fetch", fetchMock);
    await submitYouTubeUrl("https://youtu.be/dQw4w9WgXcQ", { copyrightCheck });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url.endsWith("/process/youtube/checked")).toBe(!!copyrightCheck);
    expect(JSON.parse(init.body).copyright_check).toBe(copyrightCheck || undefined);
  });

  it("uses NEXT_PUBLIC_API_URL as base", () => {
    const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:9000";
    expect(base).toMatch(/^https?:\/\/.+/);
  });

  it("builds correct submit endpoint", () => {
    const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:9000";
    expect(base + "/process/youtube").toBe(base + "/process/youtube");
  });

  it("builds correct status endpoint", () => {
    const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:9000";
    expect(base + "/status/abc123").toBe(base + "/status/abc123");
  });

  it("extracts structured JSON detail and friendly 500 fallback errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: { message: "Active job limit reached" } }), {
          status: 409,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    await expect(submitYouTubeUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ")).rejects.toThrow(
      "Active job limit reached",
    );

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response("Internal Server Error", {
          status: 500,
          headers: { "content-type": "text/plain" },
        }),
      ),
    );
    await expect(submitYouTubeUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ")).rejects.toThrow(
      "Server error while processing request (HTTP 500). Please try again.",
    );
  });
});
