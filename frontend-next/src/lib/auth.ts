import type { User as SupabaseUser } from "@supabase/supabase-js";
import { apiPath } from "./apiBase";
import { getSupabaseBrowserClient } from "./supabase/client";

import { GOOGLE_AUTH_NEXT_COOKIE, safeAuthDestination } from "./auth-destination";
import { pendingReferral } from "./referrals";
import { clearUserClientStorage, reconcileClientStorageForUser } from "./accountStorage";
import { profileMatchesIdentity, shouldDropCachedBalance } from "./authSession";

export type UserRole = "creator" | "brand" | "clipper";

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  can_access_creator_workspace?: boolean;
  is_verified: boolean;
  credit_balance: number;
  /**
   * true until the backend confirms this account's balance. While set, the
   * placeholder `credit_balance` must never be shown as a real 0 — use
   * `creditBalanceView()`/`formatCreditBalance()` from `authSession`.
   */
  credits_pending?: boolean;
  profile_pending?: boolean;
  balance_offline?: boolean;
  subscription_notice?: string | null;
  plan_tier: string;
  is_admin: boolean;
  created_at: string;
  last_login_at: string | null;
  profile: Record<string, unknown>;
}

export interface AuthResponse {
  user: User;
  needsEmailVerification?: boolean;
}

const VERIFIED_BALANCE_STORAGE_KEY = "relativ:verified-credit-state:v1";

export interface CachedVerifiedCreditState {
  userId: string;
  creditBalance: number;
  planTier?: string;
  role?: UserRole;
  canAccessCreatorWorkspace?: boolean;
  isAdmin?: boolean;
  updatedAt: number;
}

function readCachedVerifiedUserState(userId: string): CachedVerifiedCreditState | null {
  if (typeof window === "undefined" || !userId) return null;
  for (const store of [window.sessionStorage, window.localStorage]) {
    try {
      const raw = store.getItem(VERIFIED_BALANCE_STORAGE_KEY);
      if (!raw) continue;
      const parsed = JSON.parse(raw) as Partial<CachedVerifiedCreditState> | null;
      if (
        parsed &&
        parsed.userId === userId &&
        typeof parsed.creditBalance === "number" &&
        Number.isFinite(parsed.creditBalance)
      ) {
        return parsed as CachedVerifiedCreditState;
      }
    } catch {
      // Ignore storage access or JSON parse errors.
    }
  }
  return null;
}

function writeCachedVerifiedUserState(state: CachedVerifiedCreditState): void {
  if (typeof window === "undefined") return;
  const serialized = JSON.stringify(state);
  for (const store of [window.sessionStorage, window.localStorage]) {
    try {
      store.setItem(VERIFIED_BALANCE_STORAGE_KEY, serialized);
    } catch {
      // Ignore quota / private browsing storage errors.
    }
  }
}

function persistVerifiedUserState(user: User): void {
  if (!user.id || typeof user.credit_balance !== "number" || !Number.isFinite(user.credit_balance)) {
    return;
  }
  writeCachedVerifiedUserState({
    userId: user.id,
    creditBalance: user.credit_balance,
    planTier: user.plan_tier,
    role: user.role,
    canAccessCreatorWorkspace: user.can_access_creator_workspace,
    isAdmin: user.is_admin,
    updatedAt: Date.now(),
  });
}

function clearCachedVerifiedUserState(): void {
  if (typeof window === "undefined") return;
  for (const store of [window.sessionStorage, window.localStorage]) {
    try {
      store.removeItem(VERIFIED_BALANCE_STORAGE_KEY);
    } catch {
      // Ignore storage errors.
    }
  }
}

/**
 * Drop a verified balance that was cached for a different account.
 *
 * `readCachedVerifiedUserState` ignores foreign rows, but leaving them in place
 * means a later switch back to that account can resurrect an old balance in the
 * header before `/auth/me` answers.
 */
function dropForeignCachedVerifiedState(userId: string): void {
  if (typeof window === "undefined" || !userId) return;
  for (const store of [window.sessionStorage, window.localStorage]) {
    try {
      const raw = store.getItem(VERIFIED_BALANCE_STORAGE_KEY);
      if (!raw) continue;
      const parsed = JSON.parse(raw) as Partial<CachedVerifiedCreditState> | null;
      if (shouldDropCachedBalance(parsed?.userId, userId)) {
        store.removeItem(VERIFIED_BALANCE_STORAGE_KEY);
      }
    } catch {
      // Ignore storage access or JSON parse errors.
    }
  }
}

export function updateCachedCreditBalance(balance: number, userId?: string): void {
  if (typeof window === "undefined" || typeof balance !== "number" || !Number.isFinite(balance)) {
    return;
  }
  let existing: Partial<CachedVerifiedCreditState> | null = null;
  for (const store of [window.sessionStorage, window.localStorage]) {
    try {
      const raw = store.getItem(VERIFIED_BALANCE_STORAGE_KEY);
      if (!raw) continue;
      const parsed = JSON.parse(raw) as Partial<CachedVerifiedCreditState> | null;
      if (parsed?.userId && (!userId || parsed.userId === userId)) {
        existing = parsed;
        break;
      }
    } catch {
      // Ignore storage errors.
    }
  }
  const targetUserId = userId || existing?.userId;
  if (!targetUserId) return;
  writeCachedVerifiedUserState({
    ...(existing || {}),
    userId: targetUserId,
    creditBalance: balance,
    updatedAt: Date.now(),
  });
}

/**
 * Shape a Supabase identity for the app.
 *
 * Without a cached verified balance the account has no known credits yet, so
 * the balance is only a placeholder and `credits_pending` stays true: the
 * header renders `…` instead of claiming the account is empty.
 */
export function toAppUser(user: SupabaseUser, cached?: CachedVerifiedCreditState | null): User {
  const metadata = user.user_metadata || {};
  const hasCachedBalance = Boolean(
    cached && cached.userId === user.id && typeof cached.creditBalance === "number",
  );
  return {
    id: user.id,
    email: user.email || "",
    name: String(metadata.name || metadata.full_name || user.email?.split("@")[0] || "Creator"),
    // Roles and workspace access come from the backend profile, never from
    // editable Supabase user_metadata. The backend profile replaces this after
    // login; until then we use the least-privileged new-account default.
    role: cached?.role || "creator",
    can_access_creator_workspace: cached?.canAccessCreatorWorkspace ?? true,
    is_verified: Boolean(user.email_confirmed_at),
    credit_balance: hasCachedBalance ? cached!.creditBalance : 0,
    credits_pending: !hasCachedBalance,
    profile_pending: !hasCachedBalance,
    balance_offline: false,
    plan_tier: cached?.planTier || "free",
    is_admin: cached?.isAdmin ?? false,
    created_at: user.created_at,
    last_login_at: user.last_sign_in_at || null,
    profile: {},
  };
}

async function fetchApplicationProfile(): Promise<User | null> {
  const response = await fetch(apiPath("/api/v1/auth/me"), {
    credentials: "include",
    cache: "no-store",
  });
  if (response.status === 401) return null;
  if (!response.ok) {
    let detail = `Application profile unavailable (HTTP ${response.status}).`;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {}
    throw new Error(detail);
  }
  const body = await response.json() as { user: User };
  return body.user;
}

export async function login(payload: { email: string; password: string }): Promise<AuthResponse> {
  const { data, error } = await getSupabaseBrowserClient().auth.signInWithPassword({
    email: payload.email.trim().toLowerCase(),
    password: payload.password,
  });
  if (error) throw new Error(error.message);
  if (!data.user) throw new Error("Supabase did not return a signed-in user.");

  reconcileClientStorageForUser(data.user.id);
  dropForeignCachedVerifiedState(data.user.id);
  const cached = readCachedVerifiedUserState(data.user.id);
  let user = toAppUser(data.user, cached);
  try {
    const profile = await fetchApplicationProfile();
    if (profile && profileMatchesIdentity(profile.id, data.user.id)) {
      persistVerifiedUserState(profile);
      user = { ...profile, profile_pending: false, credits_pending: false, balance_offline: false };
    }
  } catch {
    // Preserve last known verified balance while the app backend is unreachable.
    user = { ...user, balance_offline: true };
  }
  return { user };
}

export async function signup(payload: {
  email: string;
  password: string;
  name: string;
  role: UserRole;
  company_name?: string;
  handle?: string;
  specialty?: string;
  primary_platform?: string;
  channel_url?: string;
  industry?: string;
  website?: string;
  accept_tos: boolean;
  redirectTo?: string;
}): Promise<AuthResponse> {
  if (!payload.accept_tos) throw new Error("Please accept the Terms of Service to continue.");
  const origin = typeof window === "undefined" ? "https://relativclips.com" : window.location.origin;
  const next = payload.redirectTo?.startsWith("/") ? payload.redirectTo : "/dashboard";
  const callback = new URL("/auth/callback", origin);
  callback.searchParams.set("next", next);
  const referral = typeof document !== "undefined" && pendingReferral();
  if (referral) callback.searchParams.set("ref", referral);
  const { data, error } = await getSupabaseBrowserClient().auth.signUp({
    email: payload.email.trim().toLowerCase(),
    password: payload.password,
    options: {
      data: { name: payload.name.trim(), role: "creator" },
      emailRedirectTo: callback.href,
    },
  });
  if (error) throw new Error(error.message);
  if (!data.user) throw new Error("Could not create your account. Please try again.");
  if (data.session) {
    reconcileClientStorageForUser(data.user.id);
  }
  return { user: toAppUser(data.user), needsEmailVerification: !data.session };
}

export async function signInWithGoogle(redirectTo = "/dashboard") {
  const next = safeAuthDestination(redirectTo) || "/dashboard";
  const callback = new URL("/auth/callback", window.location.origin);
  const { data, error } = await getSupabaseBrowserClient().auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: callback.href, skipBrowserRedirect: true },
  });
  if (error) throw new Error(error.message);
  if (!data.url) throw new Error("Google sign-in is unavailable right now.");

  const secure = callback.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${GOOGLE_AUTH_NEXT_COOKIE}=${encodeURIComponent(next)}; Path=${callback.pathname}; Max-Age=600; SameSite=Lax${secure}`;
  window.location.assign(data.url);
}

export async function requestPasswordReset(email: string) {
  const origin = typeof window === "undefined" ? "https://relativclips.com" : window.location.origin;
  const { error } = await getSupabaseBrowserClient().auth.resetPasswordForEmail(email.trim().toLowerCase(), {
    redirectTo: `${origin}/auth/callback?next=/reset-password`,
  });
  if (error) throw new Error(error.message);
}

export async function setNewPassword(password: string) {
  const { error } = await getSupabaseBrowserClient().auth.updateUser({ password });
  if (error) throw new Error(error.message);
}

export async function resendSignupVerification(email: string) {
  const origin = typeof window === "undefined" ? "https://relativclips.com" : window.location.origin;
  const { error } = await getSupabaseBrowserClient().auth.resend({
    type: "signup",
    email: email.trim().toLowerCase(),
    options: { emailRedirectTo: `${origin}/auth/callback?next=/dashboard` },
  });
  if (error) throw new Error(error.message);
}

export async function logout(): Promise<void> {
  clearCachedVerifiedUserState();
  clearUserClientStorage();
  // Clear the server-issued session too (admin passkey / recovery sessions are
  // HttpOnly cookies that Supabase sign-out cannot remove).
  try {
    await fetch(apiPath("/api/v1/auth/logout"), { method: "POST", credentials: "include" });
  } catch {
    // Non-fatal: Supabase sign-out below still clears the identity session.
  }
  const { error } = await getSupabaseBrowserClient().auth.signOut();
  if (error) throw new Error(error.message);
}

export async function me(): Promise<AuthResponse | null> {
  const supabase = getSupabaseBrowserClient();
  let { data, error } = await supabase.auth.getUser();
  if (error) {
    if (error.name === "AuthSessionMissingError") return null;
    // If access token expired while tab was idle, attempt one refresh before failing.
    const { data: refreshed, error: refreshErr } = await supabase.auth.refreshSession();
    if (!refreshErr && refreshed.user) {
      data = { user: refreshed.user };
      error = null;
    } else {
      if (refreshErr?.name === "AuthSessionMissingError") return null;
      throw new Error(error.message);
    }
  }
  if (!data.user) return null;

  reconcileClientStorageForUser(data.user.id);
  dropForeignCachedVerifiedState(data.user.id);
  const cached = readCachedVerifiedUserState(data.user.id);
  let user = toAppUser(data.user, cached);
  try {
    const profile = await fetchApplicationProfile();
    if (profile && profileMatchesIdentity(profile.id, data.user.id)) {
      persistVerifiedUserState(profile);
      user = { ...profile, profile_pending: false, credits_pending: false, balance_offline: false };
    }
  } catch {
    // Preserve the verified Auth identity and last verified balance while /me retries.
    user = { ...user, balance_offline: true };
  }
  return { user };
}

export const ROLE_LABEL: Record<UserRole, string> = {
  creator: "Creator",
  brand: "D2C Brand",
  clipper: "Paying Clipper",
};

export const ROLE_DESCRIPTION: Record<UserRole, string> = {
  creator: "You make long-form content. We help you publish clips more consistently.",
  brand: "Post campaigns, set a budget, and review creator submissions.",
  clipper: "Create clips for brand campaigns and track your earnings.",
};
