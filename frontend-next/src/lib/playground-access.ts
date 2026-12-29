// Imported only from server components and route handlers. Independent of Edit beta.
const testers = new Set([
  "deeprajsharma592@gmail.com",
  "siddharthc050505@gmail.com",
]);
export function playgroundAccess(
  user?: {
    email?: string;
    email_confirmed_at?: string;
    is_anonymous?: boolean;
  } | null,
) {
  return Boolean(
    user?.email_confirmed_at &&
    !user.is_anonymous &&
    testers.has(user.email?.toLowerCase() ?? ""),
  );
}
export const playgroundCohortAccess = playgroundAccess;
