import { apiPath } from "./apiBase";
import { authCookieOptions } from "./supabase/config";

export const REFERRAL_COOKIE = "relativ-referral";
export const REFERRAL_TTL = 24 * 60 * 60;

export interface ReferralSummary {
  referral_code: string;
  share_url: string;
  reward_credits: number;
  total_referrals: number;
  credits_earned: number;
}

export function normalizeReferral(value?: string | null) {
  const code = value?.trim().toUpperCase() ?? "";
  return /^[A-Z0-9]{1,12}$/.test(code) ? code : "";
}

export function pendingReferral() {
  const entry = document.cookie.split("; ").find(part => part.startsWith(REFERRAL_COOKIE + "="));
  return normalizeReferral(entry?.slice(REFERRAL_COOKIE.length + 1));
}

export function saveReferral(value: string) {
  const code = normalizeReferral(value);
  const { domain, secure } = authCookieOptions(window.location.hostname);
  document.cookie = [
    REFERRAL_COOKIE + "=" + code, "Path=/", "SameSite=Lax",
    "Max-Age=" + (code ? REFERRAL_TTL : 0),
    domain && "Domain=" + domain, secure && "Secure",
  ].filter(Boolean).join("; ");
}

export function captureReferral(search: URLSearchParams) {
  if (search.has("ref")) saveReferral(search.get("ref") ?? "");
  return pendingReferral();
}

let claiming = false;

export async function claimPendingReferral() {
  const code = pendingReferral();
  if (!code || claiming) return;
  claiming = true;
  try {
    const response = await fetch(apiPath("/api/v1/referrals/claim"), {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    if ((response.ok || [400, 409, 422].includes(response.status)) && pendingReferral() === code) {
      saveReferral("");
    }
  } finally {
    claiming = false;
  }
}

export async function getReferralSummary(signal: AbortSignal): Promise<ReferralSummary> {
  const response = await fetch(apiPath("/api/v1/referrals/me"), {
    credentials: "include", cache: "no-store", signal,
  });
  if (!response.ok) throw new Error("Could not load your invitation.");
  return response.json();
}
