const DEFAULT_SUPABASE_URL = "https://avyfsbbzdahfbcdhzoxv.supabase.co";
const DEFAULT_SUPABASE_KEY = "sb_publishable_92hUQKytRADNih6pWij9dw_S6rcY031";

export function getSupabasePublicConfig() {
  const url = (
    process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() ||
    DEFAULT_SUPABASE_URL
  );
  const key = (
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ||
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
    DEFAULT_SUPABASE_KEY
  )?.trim();

  if (!url || !key) return null;
  return { url, key };
}


// The browser writes the PKCE verifier and the callback writes the session.
// Both must use the same cookie scope, including after a token refresh.
export function authCookieOptions(hostname: string) {
  const shared = hostname === "relativclips.com" || hostname.endsWith(".relativclips.com");
  return {
    domain: shared ? ".relativclips.com" : undefined,
    path: "/",
    sameSite: "lax" as const,
    secure: shared,
    maxAge: 60 * 60 * 24 * 365,
  };
}
