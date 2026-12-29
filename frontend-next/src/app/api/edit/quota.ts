import type { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundCohortAccess } from "@/lib/playground-access";

type Client = Awaited<ReturnType<typeof createSupabaseServerClient>>;

// The RPC derives identity from the verified session. No caller-controlled limit.
export async function claimEditRequest(
  client: Client,
  user: Parameters<typeof playgroundCohortAccess>[0],
  premium = false,
): Promise<Response | null> {
  if (playgroundCohortAccess(user)) return null;
  if (premium)
    return Response.json({ error: "This model is in private testing. Choose Riv GO." }, { status: 403 });
  try {
    const { data, error } = await client.rpc("claim_riv_edit_request");
    if (!error && data === true) return null;
    if (!error && data === false)
      return Response.json({ error: "Daily AI request limit reached. Resets at midnight UTC." }, { status: 429 });
  } catch {
    // Provider calls must stay closed if the shared counter is unavailable.
  }
  return Response.json({ error: "Could not check the AI request limit. Try again later." }, { status: 503 });
}
