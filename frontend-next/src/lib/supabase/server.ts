import { createServerClient } from "@supabase/ssr";
import { cookies, headers } from "next/headers";
import { authCookieOptions, getSupabasePublicConfig } from "./config";

export async function createSupabaseServerClient() {
  const config = getSupabasePublicConfig();
  if (!config) {
    throw new Error("Supabase is not configured. Add the public project URL and publishable key.");
  }

  const cookieStore = await cookies();
  const hostname = (await headers()).get("host")?.split(":")[0].toLowerCase() ?? "";
  return createServerClient(config.url, config.key, {
    cookieOptions: authCookieOptions(hostname),
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          for (const { name, value, options } of cookiesToSet) {
            cookieStore.set(name, value, {
              ...options,
              maxAge: options?.maxAge === 0 ? 0 : options?.maxAge ?? 60 * 60 * 24 * 365,
            });
          }
        } catch {
          // Server components cannot write cookies; the callback route and
          // API proxy apply refreshed cookies where response writes are legal.
        }
      },
    },
  });
}
