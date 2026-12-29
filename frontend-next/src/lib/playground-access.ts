// Imported only from server components and route handlers. Independent of Edit beta.
// Default mode stays locked to the two founder accounts when env vars are unset.
// Optional server env vars:
//   EDIT_PUBLIC_LAUNCH=1        -> allow any confirmed, non-anonymous user
//   EDIT_ALLOWED_EMAILS=a,b     -> add cohort emails alongside the founders
const FOUNDER_EMAILS = new Set([
  "deeprajsharma592@gmail.com",
  "siddharthc050505@gmail.com",
]);

function allowedEmails(): Set<string> {
  const configured = process.env.EDIT_BETA_EMAILS;
  const allowed = configured === undefined
    ? new Set(FOUNDER_EMAILS)
    : new Set(configured.split(",").map((v) => v.trim().toLowerCase()).filter(Boolean));
  const raw = process.env.EDIT_ALLOWED_EMAILS;
  if (raw) {
    for (const part of raw.split(",")) {
      const email = part.trim().toLowerCase();
      if (email) allowed.add(email);
    }
  }
  return allowed;
}

export function playgroundCohortAccess(
  user?: {
    email?: string;
    email_confirmed_at?: string;
    is_anonymous?: boolean;
  } | null,
) {
  if (!user?.email_confirmed_at || user.is_anonymous) {
    return false;
  }
  const email = user.email?.trim().toLowerCase() ?? "";
  return Boolean(email) && allowedEmails().has(email);
}

export function playgroundAccess(user?: Parameters<typeof playgroundCohortAccess>[0]) {
  if (!user?.email_confirmed_at || user.is_anonymous || !user.email?.trim()) return false;
  return process.env.EDIT_PUBLIC_LAUNCH?.trim() === "1" || playgroundCohortAccess(user);
}
