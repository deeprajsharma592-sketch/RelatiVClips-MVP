import { describe, expect, it } from "vitest";
import type { User as SupabaseUser } from "@supabase/supabase-js";

import { toAppUser, type CachedVerifiedCreditState } from "./auth";
import {
  creditBalanceView,
  creditSyncKey,
  formatCreditBalance,
  profileMatchesIdentity,
  scopedToAccount,
  shouldDropCachedBalance,
} from "./authSession";

const STUDIO_ACCOUNT = "0f1b0007-1111-4a4a-8a8a-aaaaaaaaaaaa";
const RELOADED_ACCOUNT = "563ef26a-2222-4b4b-9b9b-bbbbbbbbbbbb";

function supabaseUser(id: string, email: string): SupabaseUser {
  return {
    id,
    email,
    created_at: "2026-12-01T00:00:00Z",
    email_confirmed_at: "2026-12-01T00:05:00Z",
    last_sign_in_at: "2026-12-22T08:00:00Z",
    user_metadata: { name: "Creator" },
    app_metadata: {},
    aud: "authenticated",
  } as unknown as SupabaseUser;
}

function cachedBalance(userId: string, creditBalance: number): CachedVerifiedCreditState {
  return { userId, creditBalance, planTier: "pro", updatedAt: Date.now() };
}

describe("uncached credits on reload", () => {
  it("never presents the unresolved placeholder as a real zero balance", () => {
    const user = toAppUser(supabaseUser(RELOADED_ACCOUNT, "free@example.com"), null);

    expect(user.credit_balance).toBe(0);
    expect(user.credits_pending).toBe(true);
    expect(user.profile_pending).toBe(true);

    const view = creditBalanceView({
      userId: user.id,
      creditBalance: user.credit_balance,
      creditsPending: user.credits_pending,
    });
    expect(view.balance).toBeNull();
    expect(view.pending).toBe(true);
    expect(formatCreditBalance(view)).toBe("…");
  });

  it("shows the verified balance immediately when this account has one cached", () => {
    const user = toAppUser(
      supabaseUser(STUDIO_ACCOUNT, "paid@example.com"),
      cachedBalance(STUDIO_ACCOUNT, 15400),
    );

    expect(user.credits_pending).toBe(false);
    expect(user.credit_balance).toBe(15400);
    const view = creditBalanceView({
      userId: user.id,
      creditBalance: user.credit_balance,
      creditsPending: user.credits_pending,
    });
    expect(view.balance).toBe(15400);
    expect(view.pending).toBe(false);
    expect(formatCreditBalance(view)).toBe((15400).toLocaleString());
  });

  it("resolves the header from the credits endpoint before /auth/me answers", () => {
    const view = creditBalanceView({
      userId: RELOADED_ACCOUNT,
      creditBalance: 0,
      creditsPending: true,
      historyBalance: 1200,
    });
    expect(view.balance).toBe(1200);
    expect(view.pending).toBe(false);
    expect(formatCreditBalance(view)).toBe((1200).toLocaleString());
  });

  it("still reports a confirmed zero balance as zero", () => {
    const view = creditBalanceView({
      userId: RELOADED_ACCOUNT,
      creditBalance: 0,
      creditsPending: false,
    });
    expect(view.balance).toBe(0);
    expect(view.pending).toBe(false);
    expect(formatCreditBalance(view)).toBe("0");
  });

  it("marks an unreachable backend instead of inventing a balance", () => {
    const offline = creditBalanceView({
      userId: RELOADED_ACCOUNT,
      creditBalance: 0,
      creditsPending: true,
      balanceOffline: true,
    });
    expect(offline.balance).toBeNull();
    expect(offline.offline).toBe(true);
    expect(formatCreditBalance(offline)).toBe("—");
  });
});

describe("account switches", () => {
  it("drops a verified balance cached for the account that signed out", () => {
    expect(shouldDropCachedBalance(STUDIO_ACCOUNT, RELOADED_ACCOUNT)).toBe(true);
    expect(shouldDropCachedBalance(STUDIO_ACCOUNT, STUDIO_ACCOUNT)).toBe(false);
    expect(shouldDropCachedBalance(null, STUDIO_ACCOUNT)).toBe(false);
    expect(shouldDropCachedBalance(STUDIO_ACCOUNT, null)).toBe(false);
  });

  it("does not attribute the signed-out account's balance to the new one", () => {
    // The reload resolved a different Supabase identity (563ef26a) while the
    // cache still held 0f1b0007's 15,400 credits.
    const user = toAppUser(supabaseUser(RELOADED_ACCOUNT, "free@example.com"), null);
    expect(user.credit_balance).not.toBe(15400);
    expect(user.credits_pending).toBe(true);
  });

  it("ignores credit history and errors tagged with another account", () => {
    const history = {
      userId: STUDIO_ACCOUNT,
      summary: { balance: 15400, used: 200, transactions: [] },
    };
    expect(scopedToAccount(history, STUDIO_ACCOUNT)).toBe(history);
    expect(scopedToAccount(history, RELOADED_ACCOUNT)).toBeNull();
    expect(scopedToAccount(history, null)).toBeNull();
    expect(scopedToAccount(undefined, STUDIO_ACCOUNT)).toBeNull();
  });

  it("discards an /auth/me profile that describes another account", () => {
    // The reload confirmed 0f1b0007 with Supabase but /auth/me answered for
    // 563ef26a; that profile must not replace the signed-in identity.
    expect(profileMatchesIdentity(STUDIO_ACCOUNT, STUDIO_ACCOUNT)).toBe(true);
    expect(profileMatchesIdentity(STUDIO_ACCOUNT, RELOADED_ACCOUNT)).toBe(false);
    expect(profileMatchesIdentity(null, STUDIO_ACCOUNT)).toBe(false);
    expect(profileMatchesIdentity(STUDIO_ACCOUNT, null)).toBe(false);
  });

  it("keys the credits refetch on the signed-in account", () => {
    expect(creditSyncKey(STUDIO_ACCOUNT)).toBe(`credits:${STUDIO_ACCOUNT}`);
    expect(creditSyncKey(RELOADED_ACCOUNT)).not.toBe(creditSyncKey(STUDIO_ACCOUNT));
    expect(creditSyncKey(null)).toBeNull();
    expect(creditSyncKey("  ")).toBeNull();
  });
});
