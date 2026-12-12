import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { OPTIONS } from "./route";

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
