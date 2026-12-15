import { NextRequest, NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { authCookieOptions } from "@/lib/supabase/config";
import { normalizeReferral, REFERRAL_COOKIE, REFERRAL_TTL } from "@/lib/referrals";

import { GOOGLE_AUTH_NEXT_COOKIE, safeAuthDestination } from "@/lib/auth-destination";

export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  const next = safeAuthDestination(url.searchParams.get("next"))
    ?? safeAuthDestination(request.cookies.get(GOOGLE_AUTH_NEXT_COOKIE)?.value);

  const redirect = (destination: URL) => {
    const response = NextResponse.redirect(destination);
    response.headers.set("Cache-Control", "private, no-store");
    response.cookies.set(GOOGLE_AUTH_NEXT_COOKIE, "", {
      path: "/auth/callback",
      maxAge: 0,
      sameSite: "lax",
      secure: url.protocol === "https:",
    });
    return response;
  };

  const loginError = (reason: string) => {
    const destination = new URL("/login", request.url);
    destination.searchParams.set("auth_error", reason);
    if (next) destination.searchParams.set("next", next);
    return redirect(destination);
  };

  if (!code) {
    return loginError("confirmation");
  }

  try {
    const supabase = await createSupabaseServerClient();
    const flowId = url.searchParams.get("sb_flow_id");
    const { data, error } = await supabase.auth.exchangeCodeForSession(code, flowId ? { flowId } : undefined);
    if (error || !data.session) {
      return loginError("confirmation");
    }
  } catch {
    return loginError("configuration");
  }

  const response = redirect(new URL(next || "/dashboard", request.url));
  const referral = normalizeReferral(request.cookies.get(REFERRAL_COOKIE)?.value ?? url.searchParams.get("ref"));
  if (referral) {
    response.cookies.set(REFERRAL_COOKIE, referral, {
      ...authCookieOptions(url.hostname), maxAge: REFERRAL_TTL,
    });
  }
  return response;
}
