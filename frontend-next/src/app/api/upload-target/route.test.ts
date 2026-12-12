import { afterEach, describe, expect, it, vi } from "vitest";
import { GET } from "./route";

describe("/api/upload-target", () => {
  const originalEnv = { ...process.env };

  afterEach(() => {
    process.env = { ...originalEnv };
    vi.restoreAllMocks();
  });

  it("falls back to proxy for loopback or private backend origins", async () => {
    delete process.env.NEXT_PUBLIC_DIRECT_UPLOAD_URL;
    for (const candidate of [
      "http://127.0.0.1:9000",
      "https://127.0.0.1:9000",
      "https://localhost:9000",
      "https://10.0.0.5:9000",
      "https://192.168.1.2:9000",
      "http://api.relativ.video",
    ]) {
      process.env.BACKEND_BASE_URL = candidate;
      const res = await GET();
      expect(await res.json()).toEqual({ uploadUrl: "/api/proxy/upload" });
    }
  });

  it("allows a public HTTPS backend origin", async () => {
    delete process.env.NEXT_PUBLIC_DIRECT_UPLOAD_URL;
    process.env.BACKEND_BASE_URL = "https://api.relativ.video/";
    const res = await GET();
    expect(await res.json()).toEqual({ uploadUrl: "https://api.relativ.video/upload" });
  });

  it("routes Access-protected loq uploads to the public API origin", async () => {
    delete process.env.NEXT_PUBLIC_DIRECT_UPLOAD_URL;
    process.env.BACKEND_BASE_URL = "https://loq.relativclips.com";
    const res = await GET();
    expect(await res.json()).toEqual({ uploadUrl: "https://api.relativclips.com/upload" });
  });

  it("honors explicit NEXT_PUBLIC_DIRECT_UPLOAD_URL override", async () => {
    process.env.NEXT_PUBLIC_DIRECT_UPLOAD_URL = "https://uploads.relativ.video/direct";
    const res = await GET();
    expect(await res.json()).toEqual({ uploadUrl: "https://uploads.relativ.video/direct" });
  });
});
