/**
 * Server-side route protection.
 *
 * The HttpOnly session cookie lives in the browser and reaches the Vercel
 * proxy. We can't decode JWTs here (the JWT secret is server-side), but we
 * can check for *presence* of the cookie and bounce anonymous users away
 * from protected routes. The protected pages still call /me on mount to
 * confirm the session is real — this middleware is the first line of defense,
 * not the only one.
 *
 * Protected surfaces (workspace only — top-level /brands, /creators, /clippers
 * are public marketing pages):
 *   /account           — every logged-in user
 *   /brands/dashboard  — brand role only
 *   /brands/campaigns  — brand role only
 *   /clippers/*        — clipper role only (workspace only)
 *   /dashboard          — creator studio
 *   /onboarding/*      — every logged-in user
 *
 * Why cookie-presence, not role-aware? The role lives inside the encrypted
 * JWT; we don't have the key in middleware. So we allow any logged-in user
 * to land on a role-specific page, then the page-level useAuth() does the
 * role gate. Belt + suspenders.
 */
import { NextResponse, type NextRequest } from "next/server";
import { createServerClient } from "@supabase/ssr";
import { authPageHref, safeAuthDestination } from "@/lib/auth-destination";
import { authCookieOptions, getSupabasePublicConfig } from "@/lib/supabase/config";

// Workspace routes that REQUIRE auth. Note: /brands, /creators, /clippers
// at the TOP level are public marketing pages — only the workspace subpaths
// (dashboard, campaigns, etc.) are protected.
const PROTECTED_PREFIXES = [
  "/account",
  "/brands/dashboard",
  "/brands/campaigns",
  "/creators/dashboard",
  "/clippers/dashboard",
  "/clippers/clips",
  "/clippers/campaigns",
  "/onboarding",
];

// Public auth pages — logged-in users get bounced away from these
const AUTH_PAGES = ["/login", "/signup"];

const COOKIE_NAMES = [
  "relativ_session",       // canonical name (current)
  "relativ_access_token",  // legacy / dev
  "session",               // alt dev name
];

function hasSessionCookie(req: NextRequest): boolean {
  const config = getSupabasePublicConfig();
  if (!config) return COOKIE_NAMES.some((name) => req.cookies.get(name)?.value);
  try {
    const projectRef = new URL(config.url).hostname.split(".")[0];
    const authCookie = `sb-${projectRef}-auth-token`;
    return req.cookies.getAll().some(({ name, value }) => value && (name === authCookie || name.startsWith(`${authCookie}.`)));
  } catch {
    return false;
  }
}

export async function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  // Supabase can fall back to its configured Site URL instead of /auth/callback.
  // Finish PKCE before the homepage can consume the single-use code client-side.
  if (pathname === "/auth/callback") return NextResponse.next();
  const code = req.nextUrl.searchParams.get("code");
  const supabaseConfig = getSupabasePublicConfig();
  if (pathname === "/" && code && supabaseConfig) {
    const project = new URL(supabaseConfig.url).hostname.split(".")[0];
    const prefix = `sb-${project}-auth-token`;
    const pending = req.cookies.getAll().some(({ name, value }) =>
      value && (name === `${prefix}-code-verifier` ||
        (name.startsWith(`${prefix}-flow-`) && name.endsWith("-code-verifier")))
    );
    if (pending) {
      const callback = new URL("/auth/callback", req.url);
      callback.searchParams.set("code", code);
      const flow = req.nextUrl.searchParams.get("sb_flow_id");
      if (flow) callback.searchParams.set("sb_flow_id", flow);
      const response = NextResponse.redirect(callback);
      response.headers.set("Cache-Control", "private, no-store");
      return response;
    }
  }
  let isAuthed = hasSessionCookie(req);

  const refreshedCookies: Array<{ name: string; value: string; options?: Record<string, unknown> }> = [];
  if (supabaseConfig && isAuthed) {
    try {
      const supabase = createServerClient(supabaseConfig.url, supabaseConfig.key, {
        cookieOptions: authCookieOptions(req.nextUrl.hostname),
        cookies: {
          getAll: () => req.cookies.getAll(),
          setAll: (cookiesToSet) => {
            for (const c of cookiesToSet) {
              refreshedCookies.push(c);
            }
          },
        },
      });
      // Read cookie session locally in Edge middleware to avoid hammering
      // Supabase /auth/v1/user (429 over_request_rate_limit) on every navigation;
      // protected views verify via /api/v1/auth/me and downloads still call getUser().
      const { data, error } = await supabase.auth.getSession();
      if (!error || refreshedCookies.some((cookie) => cookie.options?.maxAge === 0)) {
        isAuthed = Boolean(data.session);
      }
    } catch {
      // Transient auth/network error: keep existing cookie state and let client recover.
    }
  }

  const withRefreshedCookies = (res: NextResponse) => {
    for (const cookie of refreshedCookies) {
      const opts = (cookie.options || {}) as Record<string, unknown>;
      res.cookies.set(cookie.name, cookie.value, {
        ...opts,
        maxAge: opts.maxAge === 0 ? 0 : (opts.maxAge as number | undefined) ?? 60 * 60 * 24 * 365,
      } as never);
    }
    return res;
  };

  // 0. Hostname-Aware Subdomain Routing
  const rawHost = req.headers.get("host")?.toLowerCase() || req.nextUrl.hostname.toLowerCase();
  const host = rawHost.split(":")[0];
  const isStudioHost =
    host === "studio.relativclips.com" ||
    host.startsWith("studio.") ||
    host === "dash.relativclips.com" ||
    host.startsWith("dash.") ||
    host === "app.relativclips.com" ||
    host.startsWith("app.");
  const isMarketingHost = host === "relativclips.com" || host === "www.relativclips.com";

  const isStudioRoute = pathname === "/dashboard" ||
    pathname.startsWith("/dashboard/") || (isStudioHost && pathname === "/");
  if (!isAuthed && isStudioRoute) {
    const nextPath = `${pathname}${req.nextUrl.search}`;
    return withRefreshedCookies(NextResponse.redirect(new URL(authPageHref("/login", nextPath), req.url)));
  }

  // Case A: studio.relativclips.com (or studio.localhost / dash. / app.) -> Creator Studio Workspace
  if (isStudioHost) {
    // If root path on studio subdomain, rewrite to /dashboard
    if (pathname === "/") {
      const url = req.nextUrl.clone();
      url.pathname = "/dashboard";
      return withRefreshedCookies(NextResponse.rewrite(url));
    }
    // If user accesses /dashboard on studio subdomain, redirect to root for clean URL while preserving search params
    if (pathname === "/dashboard") {
      const url = req.nextUrl.clone();
      url.pathname = "/";
      return withRefreshedCookies(NextResponse.redirect(url));
    }
  }

  // Case B: Production marketing domain (relativclips.com) accessing /dashboard
  // Only redirect if NEXT_PUBLIC_ENABLE_STUDIO_SUBDOMAIN is explicitly enabled,
  // otherwise serve /dashboard on the current domain so missing DNS never drops users!
  if (
    process.env.NEXT_PUBLIC_ENABLE_STUDIO_SUBDOMAIN === "true" &&
    isMarketingHost &&
    (pathname === "/dashboard" || pathname.startsWith("/dashboard/"))
  ) {
    const target = new URL(
      `https://studio.relativclips.com${pathname === "/dashboard" ? "/" : pathname.replace(/^\/dashboard/, "")}`
    );
    req.nextUrl.searchParams.forEach((val, key) => target.searchParams.set(key, val));
    return withRefreshedCookies(NextResponse.redirect(target, 307));
  }

  // Let the workspace request a fresh login when its session check fails.
  const needsFreshSession = req.nextUrl.searchParams.has("auth_error");
  if (isAuthed && !needsFreshSession && (pathname === "/" || pathname === "/landing")) {
    const target = req.nextUrl.clone();
    target.pathname = "/dashboard";
    const response = withRefreshedCookies(NextResponse.redirect(target));
    response.headers.set("Cache-Control", "private, no-store");
    return response;
  }
  if (isAuthed && !needsFreshSession && AUTH_PAGES.some((p) => pathname === p || pathname.startsWith(p + "/"))) {
    const next = safeAuthDestination(req.nextUrl.searchParams.get("next"));
    return withRefreshedCookies(NextResponse.redirect(new URL(next || "/dashboard", req.url)));
  }

  // 2. Anonymous users hitting protected routes → /signup (with a hint)
  const isProtected = PROTECTED_PREFIXES.some(
    (p) => pathname === p || pathname.startsWith(p + "/")
  );
  if (!isAuthed && isProtected) {
    const url = req.nextUrl.clone();
    url.pathname = "/signup";
    url.searchParams.set("next", pathname);
    return withRefreshedCookies(NextResponse.redirect(url));
  }

  return withRefreshedCookies(NextResponse.next());
}

/**
 * Skip middleware on static assets, API routes, and the proxy itself.
 * The matcher also runs for the proxy route — but it returns
 * NextResponse.next() for /api/* anyway, so the cost is a cookie check.
 */
export const config = {
  matcher: [
    /*
     * Match all request paths except:
     *  - _next/static (build assets)
     *  - _next/image (image optimizer)
     *  - favicon, robots, sitemap, manifest
     *  - public files in /public
     */
    "/((?!_next/static|_next/image|favicon\\.ico|robots\\.txt|sitemap\\.xml|manifest\\.json|.*\\.png$|.*\\.svg$|.*\\.jpg$|.*\\.webp$|.*\\.ico$|api/).*)",
  ],
};
