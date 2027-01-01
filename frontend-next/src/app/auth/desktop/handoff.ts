import { apiPath } from "@/lib/apiBase";
import { authPageHref } from "@/lib/auth-destination";

export type DesktopRequest = { port: string; state: string };
export type Profile = { id: string; name: string; email: string };

export function parseRequest({ port, state }: Record<string, unknown>): DesktopRequest | null {
  if (typeof port !== "string" || !/^[1-9]\d{3,4}$/.test(port) ||
      Number(port) < 1024 || Number(port) > 65535 ||
      typeof state !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(state)) return null;
  return { port, state };
}

export function loginUrl({ port, state }: DesktopRequest) {
  return authPageHref("/login", `/auth/desktop?port=${port}&state=${state}`);
}

export async function loadProfile(signal: AbortSignal): Promise<Profile | null> {
  const response = await fetch(apiPath("/api/v1/auth/me"), {
    credentials: "include", cache: "no-store", redirect: "error", referrerPolicy: "origin", signal,
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("Profile unavailable");
  const { id, name, email } = (await response.json()).user;
  if (![id, name, email].every(value => typeof value === "string" && value.trim())) {
    throw new Error("Incomplete profile");
  }
  return { id, name, email };
}
