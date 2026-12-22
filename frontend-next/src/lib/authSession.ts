// Account-scoped auth/credit state for Studio.
//
// On reload the browser hands us two independent identities: the signed-in
// Supabase session and whatever `relativ_session` cookie an earlier admin
// passkey login left behind. Until `/api/v1/auth/me` answers, the app has no
// balance for the signed-in account — and a placeholder `0` there reads as a
// real, empty wallet. These helpers keep "not known yet" separate from "zero"
// and keep one account's credit history from leaking into another's header.

function toFinite(value: number | null | undefined): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function cleanId(value?: string | null): string {
  return typeof value === "string" ? value.trim() : "";
}

export interface CreditBalanceInput {
  /** The auth provider is still resolving who is signed in. */
  authLoading?: boolean;
  userId?: string | null;
  /** Balance carried by the user object (0 while it is only a placeholder). */
  creditBalance?: number | null;
  /** `/auth/me` has not confirmed this account's balance yet. */
  creditsPending?: boolean;
  balanceOffline?: boolean;
  /** Newest balance pushed by a job settlement or a credits refresh. */
  override?: number | null;
  /** Balance reported by `GET /api/v1/credits` for this account. */
  historyBalance?: number | null;
}

export interface CreditBalanceView {
  /** Always null while unknown: never a fabricated 0. */
  balance: number | null;
  /** The header should show a loading placeholder instead of a number. */
  pending: boolean;
  offline: boolean;
}

/**
 * Decide what the header may show for the current account.
 *
 * Precedence is newest-first: a credits event, the credits endpoint, then the
 * user object. A pending user's `credit_balance` is ignored entirely, so an
 * unresolved reload can never flash the placeholder zero.
 */
export function creditBalanceView(input: CreditBalanceInput = {}): CreditBalanceView {
  const accountId = cleanId(input.userId);
  const override = toFinite(input.override);
  const fromHistory = toFinite(input.historyBalance);
  const fromUser = input.creditsPending ? null : toFinite(input.creditBalance);
  const balance = override ?? fromHistory ?? fromUser;
  const syncing = Boolean(input.authLoading) || Boolean(accountId && input.creditsPending);
  // An unreachable backend is not "still loading": report the balance as
  // unavailable (with the offline marker) instead of a spinner that never ends.
  const offline = Boolean(input.balanceOffline) && override === null && fromHistory === null;
  return {
    balance,
    pending: balance === null && syncing && !offline,
    offline,
  };
}

/** `…` while syncing, `—` when the balance is genuinely unavailable. */
export function formatCreditBalance(view: CreditBalanceView): string {
  if (view.pending) return "…";
  if (view.balance === null) return "—";
  return view.balance.toLocaleString();
}

/** An entry tagged with the account that produced it. */
export interface AccountScoped {
  userId: string;
}

/**
 * Read a cached entry only when it belongs to the account on screen. A null
 * result means "no data for this account yet", which the UI shows as loading.
 */
export function scopedToAccount<T extends AccountScoped>(
  entry: T | null | undefined,
  userId?: string | null,
): T | null {
  if (!entry) return null;
  const account = cleanId(userId);
  if (!account || entry.userId !== account) return null;
  return entry;
}

/**
 * The cached verified balance belongs to another account: drop it instead of
 * carrying it across an account switch or a reload into a different sign-in.
 */
export function shouldDropCachedBalance(
  cachedUserId?: string | null,
  signedInUserId?: string | null,
): boolean {
  const cached = cleanId(cachedUserId);
  const signedIn = cleanId(signedInUserId);
  return Boolean(cached && signedIn && cached !== signedIn);
}

/**
 * `/api/v1/auth/me` must describe the identity Supabase just confirmed. A
 * backend answer for another account (a stale cookie outranking the bearer, for
 * example) is discarded instead of replacing the signed-in user.
 */
export function profileMatchesIdentity(
  profileId?: string | null,
  identityId?: string | null,
): boolean {
  const profile = cleanId(profileId);
  const identity = cleanId(identityId);
  return Boolean(profile && identity && profile === identity);
}

/** Stable key for "credits belong to this identity", used to refetch. */
export function creditSyncKey(userId?: string | null): string | null {
  const account = cleanId(userId);
  return account ? `credits:${account}` : null;
}
