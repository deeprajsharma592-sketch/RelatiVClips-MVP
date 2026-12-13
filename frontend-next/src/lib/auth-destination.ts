export const GOOGLE_AUTH_NEXT_COOKIE = "relativ-google-auth-next";

export function safeAuthDestination(value: string | null | undefined): string | null {
  if (!value?.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u001f\u007f]/.test(value)) return null;
  const path = new URL(value, "https://relativclips.com").pathname;
  if (/^\/(login|signup|auth\/callback)(\/|$)/.test(path)) return null;
  if (value === "/creators/dashboard") return "/dashboard";
  if (value.startsWith("/creators/dashboard?")) {
    return `/dashboard?${value.slice("/creators/dashboard?".length)}`;
  }
  return value;
}

export function authPageHref(page: "/login" | "/signup", next: string | null): string {
  return next ? `${page}?${new URLSearchParams({ next })}` : page;
}
