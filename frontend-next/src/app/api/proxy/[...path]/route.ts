import { clipRequest } from "@/lib/clip-request";
import { playgroundAccess } from "@/lib/playground-access";
// Vercel Edge Function — proxies backend calls to Hetzner over the public internet.
//
// Path convention: /api/proxy/<original-path>  →  <BACKEND_BASE>/<original-path>
//
// BACKEND_BASE comes from the BACKEND_BASE_URL env var (set in Vercel dashboard).
// Fallback uses HTTP on the Hetzner IP (Caddy handles HTTPS termination).
import { NextRequest, NextResponse } from "next/server";
import { createServerClient } from "@supabase/ssr";
import { authCookieOptions, getSupabasePublicConfig } from "@/lib/supabase/config";

import { getBackendBase } from "@/lib/backend-base";

const BACKEND_BASE = getBackendBase();
const REQUEST_TIMEOUT_MS = 25_000;

// The Vercel app and its apex domain are the only browser origins allowed to
// read proxied responses. Reflecting arbitrary origins with credentials would
// let any website make credentialed calls through /api/proxy/*.
const ALLOWED_PROXY_ORIGINS = new Set([
  "https://relativclips.com",
  "https://www.relativclips.com",
]);

function corsOrigin(req: NextRequest): string | null {
  const origin = req.headers.get("origin");
  return origin && ALLOWED_PROXY_ORIGINS.has(origin) ? origin : null;
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const pathStr = path.join("/");
  const search = req.nextUrl.search;

  // FastAPI auth, dashboard, billing, campaigns, taste, verification, and clips
  // are all mounted at /api/v1/... on the backend.
  // ONLY strip api/v1/ for un-prefixed backend routers: process, upload, download, status, health.
  let cleanedPath = pathStr;
  const unPrefixed = ["api/v1/process", "api/v1/upload", "api/v1/download", "api/v1/status", "api/v1/health"];
  if (unPrefixed.some((prefix) => cleanedPath === prefix || cleanedPath.startsWith(prefix + "/"))) {
    cleanedPath = cleanedPath.slice("api/v1/".length);
  }

  let clipBody: string | undefined;
  let editBrief = false;
  if (req.method === "POST" && /^process\/local\/?$/.test(cleanedPath)) {
    return NextResponse.json({ detail: "Clipping accepts YouTube links only." }, { status: 422 });
  }
  if (req.method === "POST" && /^process\/youtube(?:\/checked)?\/?$/.test(cleanedPath)) {
    const data = await req.json().catch(() => null);
    editBrief = data?.brief != null && cleanedPath === "process/youtube";
    const validated = editBrief ? data : clipRequest(data);
    if (!validated) return NextResponse.json({detail:"Use one YouTube link and clip settings only."}, {status:422});
    clipBody = JSON.stringify(validated);
  }

  const isMediaRoute = /^(?:download|thumbnail|source-thumbnail)\/[^/]+$/i.test(cleanedPath);
  const download = /^download\/[^/]+$/i.test(cleanedPath) &&
    req.nextUrl.searchParams.has("download");
  const legacyDownload = /^clips\/[^/]+$/i.test(cleanedPath);
  const requiresDownloadSession = download || legacyDownload;

  const targetUrl = `${BACKEND_BASE}/${cleanedPath}${search}`;

  // Forward only clean headers — strip Cloudflare / Vercel CDN loop headers
  const headers = new Headers();
  for (const [key, val] of req.headers.entries()) {
    const k = key.toLowerCase();
    if (
      k.startsWith("cf-") ||
      k === "cdn-loop" ||
      k.startsWith("x-vercel-") ||
      k === "host" ||
      k === "connection" ||
      k === "content-length" ||
      k === "cookie" ||
      k === "authorization"
    ) {
      continue;
    }
    headers.set(key, val);
  }
  // Cloudflare Access service token — injected SERVER-SIDE from Vercel env vars
  // (never forwarded from the browser; the header strip above removes cf-* anyway).
  // Required when the backend hostname is locked behind a Zero Trust Access app
  // with a Service Auth policy. See docs/CLOUDFLARE-ZEROTRUST.md.
  const cfAccessClientId = process.env.CF_ACCESS_CLIENT_ID?.trim();
  const cfAccessClientSecret = process.env.CF_ACCESS_CLIENT_SECRET?.trim();
  if (cfAccessClientId && cfAccessClientSecret) {
    headers.set("CF-Access-Client-Id", cfAccessClientId);
    headers.set("CF-Access-Client-Secret", cfAccessClientSecret);
  }
  try {
    headers.set("host", new URL(BACKEND_BASE).host);
  } catch {
    // ignore
  }
  headers.set("x-forwarded-host", req.headers.get("host") || "relativclips.com");
  headers.set("x-forwarded-proto", "https");
  headers.set("x-relativ-proxy", "vercel-edge-v2");

  // Forward RelatiV's own session/passkey cookies to FastAPI (strip third-party/Supabase cookies).
  const rawCookie = req.headers.get("cookie") || "";
  if (rawCookie) {
    const relativCookies = rawCookie
      .split(";")
      .map((c) => c.trim())
      .filter((c) => c.startsWith("relativ_session=") || c.startsWith("relativ_admin_2fa="));
    if (relativCookies.length > 0) {
      headers.set("cookie", relativCookies.join("; "));
    }
  }

  let maySubmitEdit = false;
  let supabaseCookiesToSet: Array<{ name: string; value: string; options?: Record<string, unknown> }> = [];
  const supabaseConfig = getSupabasePublicConfig();
  if (supabaseConfig) {
    try {
      const supabase = createServerClient(supabaseConfig.url, supabaseConfig.key, {
        cookieOptions: authCookieOptions(req.nextUrl.hostname),
        cookies: {
          getAll: () => req.cookies.getAll(),
          setAll: (cookies) => { supabaseCookiesToSet = cookies; },
        },
      });
      if (editBrief) {
        const {data, error} = await supabase.auth.getUser();
        maySubmitEdit = !error && playgroundAccess(data.user);
      }
      if (requiresDownloadSession) {
        const { data, error } = await supabase.auth.getUser();
        if (error || !data.user) {
          return NextResponse.json({ detail: "Sign in to download this clip." }, { status: 401 });
        }
      }
      const { data } = await supabase.auth.getSession();
      let session = data.session;
      const nowSec = Math.floor(Date.now() / 1000);
      // Refresh proactively if the access token is expired or within 2 minutes of expiry
      if (session && (!session.expires_at || session.expires_at - nowSec < 120)) {
        try {
          const { data: refreshed } = await supabase.auth.refreshSession();
          if (refreshed.session) {
            session = refreshed.session;
          }
        } catch (refreshErr) {
          console.error("[proxy] Supabase refreshSession failed:", refreshErr);
        }
      }
      if (session?.access_token) {
        headers.set("authorization", `Bearer ${session.access_token}`);
      }
    } catch (authErr) {
      console.error("[proxy] Supabase session resolution failed:", authErr);
      if (requiresDownloadSession) {
        return NextResponse.json(
          { detail: "Unable to verify your download session right now. Please try again." },
          { status: 503 },
        );
      }
    }
  }

  if (editBrief && !maySubmitEdit) return NextResponse.json({detail:"Edit is invite-only."}, {status:403});
  if (requiresDownloadSession && !headers.has("authorization")) {
    return NextResponse.json({ detail: "Sign in to download this clip." }, { status: 401 });
  }

  if (!BACKEND_BASE) {
    return NextResponse.json(
      {
        error: "BACKEND_NOT_CONFIGURED",
        detail: "RelatiV’s processing service is not connected yet. Please try again later.",
      },
      { status: 503 },
    );
  }

  const withSupabaseCookies = (response: NextResponse) => {
    for (const cookie of supabaseCookiesToSet) {
      const opts = (cookie.options || {}) as Record<string, unknown>;
      response.cookies.set(cookie.name, cookie.value, {
        ...opts,
        maxAge: opts.maxAge === 0 ? 0 : (opts.maxAge as number | undefined) ?? 60 * 60 * 24 * 365,
      } as never);
    }
    return response;
  };

  const ac = new AbortController();
  // Legacy social servers complete the upload before replying to Publish now.
  const publishing = req.method === "POST" && /^api\/v1\/socials\/schedule(?:\/[^/]+\/publish)?$/.test(pathStr);
  const editing = req.method === "POST" &&
    /^api\/v1\/edit\/unified\/sessions(?:\/[^/]+\/(?:revise|restore-take|export))?$/.test(pathStr);
  const timeoutMs = editing ? 240_000 : publishing ? 120_000 : REQUEST_TIMEOUT_MS;
  const timeoutId = setTimeout(() => ac.abort(), timeoutMs);
  const startTime = Date.now();

  try {
    const body =
      req.method === "GET" || req.method === "HEAD" ? undefined : clipBody ?? await req.arrayBuffer();

    const upstream = await fetch(targetUrl, {
      method: req.method,
      headers,
      body,
      signal: ac.signal,
      cache: "no-store",
      // Forward media 307 redirects straight to the browser so MP4/thumbnail bytes
      // stream directly from Cloudflare R2 instead of tunneling through Vercel.
      redirect: isMediaRoute ? "manual" : "follow",
      // Disable keep-alive to avoid hanging sockets
      keepalive: false,
    });

    clearTimeout(timeoutId);
    const latency = Date.now() - startTime;

    if (isMediaRoute && upstream.status >= 300 && upstream.status < 400) {
      const location = upstream.headers.get("location");
      if (location) {
        const redirectHeaders = new Headers({
          location,
          "x-proxied-by": "vercel-edge-relativclips",
          "x-proxy-latency-ms": String(latency),
          "cache-control": "private, no-store",
        });
        return withSupabaseCookies(new NextResponse(null, {
          status: upstream.status,
          headers: redirectHeaders,
        }));
      }
    }

    // Stream the response back
    const responseHeaders = new Headers();
    responseHeaders.set("content-type", upstream.headers.get("content-type") || "application/json");
    responseHeaders.set("x-proxied-by", "vercel-edge-relativclips");
    responseHeaders.set("x-proxy-latency-ms", String(latency));
    const allowedOrigin = corsOrigin(req);
    responseHeaders.set("vary", "Origin");
    if (allowedOrigin) {
      responseHeaders.set("access-control-allow-origin", allowedOrigin);
      responseHeaders.set("access-control-allow-credentials", "true");
      responseHeaders.set("access-control-allow-methods", "GET,POST,PUT,DELETE,OPTIONS");
      responseHeaders.set("access-control-allow-headers", "content-type,authorization");
    }

    if (requiresDownloadSession) responseHeaders.set("cache-control", "private, no-store");

    // Forward important upstream response headers (media streaming & auth!)
    const headersToForward = [
      "content-length",
      "content-range",
      "accept-ranges",
      "content-disposition",
      "x-request-id",
      "x-rate-limit-limit",
      "x-rate-limit-remaining",
      "x-rate-limit-reset",
    ];
    for (const h of headersToForward) {
      const v = upstream.headers.get(h);
      if (v) responseHeaders.set(h, v);
    }
    const setCookies =
      typeof upstream.headers.getSetCookie === "function"
        ? upstream.headers.getSetCookie()
        : upstream.headers.get("set-cookie")
        ? [upstream.headers.get("set-cookie") as string]
        : [];
    for (const cookieVal of setCookies) {
      responseHeaders.append("set-cookie", cookieVal);
    }

    return withSupabaseCookies(new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    }));
  } catch (err) {
    clearTimeout(timeoutId);
    const latency = Date.now() - startTime;
    const isTimeout = err instanceof Error && err.name === "AbortError";

    // Detailed error for diagnosis
    let detail = err instanceof Error ? err.message : "Unknown proxy error";
    let code = "unknown";

    if (isTimeout) {
      detail = `Backend didn't respond within ${timeoutMs}ms`;
      code = "ETIMEDOUT";
    } else if (err instanceof Error) {
      // Vercel/Node.js fetch errors include a .cause with the underlying error
      const rawCause = err.cause;
      const cause = rawCause && typeof rawCause === "object" ? rawCause as Record<string, unknown> : null;
      if (cause) {
        const causeCode = typeof cause.code === "string" ? cause.code : typeof cause.name === "string" ? cause.name : "fetch_error";
        const causeMessage = typeof cause.message === "string" ? cause.message : "";
        const syscall = typeof cause.syscall === "string" ? cause.syscall : "n/a";
        code = causeCode;
        detail = `${causeCode}: ${causeMessage} (syscall=${syscall})`;
      }
    }

    // Log to Vercel's function logs (visible in dashboard)
    console.error(`[proxy] FAILED ${req.method} ${pathStr}`, {
      code,
      detail,
      latency_ms: latency,
      method: req.method,
      backend_host: (() => { try { return new URL(BACKEND_BASE).host; } catch { return "invalid_backend_url"; } })(),
      host: req.headers.get("host"),
      user_agent: req.headers.get("user-agent")?.slice(0, 80),
    });

    return withSupabaseCookies(NextResponse.json(
      {
        error: code,
        detail: isTimeout
          ? "The RelatiV processing service did not respond in time. Please try again shortly."
          : "The RelatiV processing service could not be reached. The service connection needs attention.",
        latency_ms: latency,
      },
      {
        status: isTimeout ? 504 : 502,
        headers: {
          "x-proxy-error": code,
          "x-proxy-latency-ms": String(latency),
        },
      }
    ));
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;

export async function OPTIONS(req: NextRequest) {
  const allowedOrigin = corsOrigin(req);
  const headers = new Headers();
  headers.set("vary", "Origin");
  if (allowedOrigin) {
    headers.set("access-control-allow-origin", allowedOrigin);
    headers.set("access-control-allow-credentials", "true");
    headers.set("access-control-allow-methods", "GET,POST,PUT,DELETE,OPTIONS");
    headers.set("access-control-allow-headers", "content-type,authorization");
    headers.set("access-control-max-age", "86400");
  }
  return new NextResponse(null, { status: 204, headers });
}
