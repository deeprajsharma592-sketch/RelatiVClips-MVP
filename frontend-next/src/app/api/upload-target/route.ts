import { NextResponse } from "next/server";
import { isIP } from "node:net";
import { getBackendBase } from "@/lib/backend-base";

export const dynamic = "force-dynamic";

function publicHttpsOrigin(value: string): string | null {
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase().replace(/^\[|\]$/g, "");
    if (url.protocol !== "https:" || url.username || url.password || host === "localhost" || host.endsWith(".localhost") || host.endsWith(".local")) return null;
    const ip = isIP(host);
    if (ip === 6) return null; // Avoid exposing private, mapped or link-local IPv6 addresses.
    if (ip === 4) {
      const [a, b] = host.split(".").map(Number);
      if (a === 0 || a === 10 || a === 127 || a >= 224 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 100 && b >= 64 && b <= 127)) return null;
    }
    return url.origin;
  } catch { return null; }
}

export async function GET() {
  const direct = process.env.NEXT_PUBLIC_DIRECT_UPLOAD_URL?.trim();
  const origin = publicHttpsOrigin(getBackendBase() || "");

  let uploadUrl = direct || "";
  if (uploadUrl.includes("loq.relativclips.com")) {
    // loq is behind Cloudflare Access; browsers cannot authenticate to it.
    // Uploads go to the public API origin instead (same backend, no Access app).
    uploadUrl = "https://api.relativclips.com/upload";
  }
  if (!uploadUrl && origin) {
    const host = new URL(origin).hostname;
    const publicOrigin = host === "loq.relativclips.com" ? "https://api.relativclips.com" : origin;
    uploadUrl = `${publicOrigin}/upload`;
  }
  return NextResponse.json({ uploadUrl: uploadUrl || "/api/proxy/upload" });
}
