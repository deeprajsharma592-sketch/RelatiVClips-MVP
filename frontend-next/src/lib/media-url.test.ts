import { describe, expect, it } from "vitest";
import { normalizeMediaUrl } from "./media-url";

describe("media ticket routing", () => {
  it("routes frontend-hosted tickets through the media proxy", () => {
    expect(normalizeMediaUrl("https://relativclips.com/download/clip?t=token", "https://relativclips.com"))
      .toBe("/api/proxy/download/clip?t=token");
  });
  it("preserves an explicitly separate media origin", () => {
    const url = "https://media.example.com/download/clip?t=token";
    expect(normalizeMediaUrl(url, "https://relativclips.com")).toBe(url);
  });
  it("does not double-prefix the proxy fallback", () => {
    expect(normalizeMediaUrl("/api/proxy/download/clip", "https://relativclips.com"))
      .toBe("/api/proxy/download/clip");
  });
});
