import { claimEditRequest } from "../quota";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess, playgroundCohortAccess } from "@/lib/playground-access";
import { narrate, voices } from "@/lib/riv-speech";
export const runtime = "nodejs";
export const maxDuration = 120;
const active = new Set<string>();
const recent = new Map<string, number>();
const fail = (status: number, error: string) =>
  Response.json({ error }, { status });
export async function POST(req: Request) {
  const mediaType = req.headers
    .get("content-type")
    ?.split(";")[0]
    .trim()
    .toLowerCase();
  if (
    req.headers.get("origin") !== new URL(req.url).origin ||
    mediaType !== "application/json"
  )
    return fail(403, "Same-site requests only.");
  const client = await createSupabaseServerClient();
  const {
    data: { user },
  } = await client.auth.getUser();
  if (!user || !playgroundAccess(user))
    return fail(403, "Sign in with your tester account.");
  const raw = await req.text();
  if (raw.length > 20000) return fail(413, "Shorten the narration.");
  const body = await new Response(raw).json().catch(() => null);
  const { script, voice = "bram" } =
    body && typeof body === "object" && !Array.isArray(body) ? body : {};
  const trimmed = typeof script === "string" ? script.trim() : "";
  if (
    typeof script !== "string" ||
    !trimmed ||
    trimmed.length > 3200 ||
    /\p{Cc}/u.test(script.replace(/[\n\r\t]/g, "")) ||
    typeof voice !== "string" ||
    !voices.includes(voice)
  )
    return fail(
      400,
      "Choose a supported voice and enter up to 3,200 characters.",
    );
  const key =
    process.env.OPENROUTER_TTS_API_KEY?.trim() ||
    process.env.OPENROUTER_API_KEY?.trim();
  if (!key)
    return fail(503, "Free narration is not configured on this server.");
  const now = Date.now();
  for (const [id, timestamp] of recent) {
    if (now - timestamp >= 5000) recent.delete(id);
  }
  if (active.has(user.id) || now - (recent.get(user.id) ?? 0) < 5000)
    return fail(
      429,
      "Wait for the current narration to finish before retrying.",
    );
  active.add(user.id);
  recent.set(user.id, now);
  try {
    const denied = await claimEditRequest(client, user);
    if (denied) return denied;
    // This preview endpoint has no credit settlement. Public users keep
    // access to the free voices even if paid fallback is enabled for testers.
    return await narrate(trimmed, voice, key, req.signal, playgroundCohortAccess(user));
  } finally {
    active.delete(user.id);
  }
}
