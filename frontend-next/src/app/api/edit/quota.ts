import type { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";

type Client = Awaited<ReturnType<typeof createSupabaseServerClient>>;

// The database derives auth.uid() and serializes concurrent attempts across regions.
export async function claimEditRequest(
  client: Client,
  user: Parameters<typeof playgroundAccess>[0],
): Promise<Response | null> {
  if (!playgroundAccess(user))
    return Response.json({ error: "Sign in with your tester account." }, { status: 403 });
  try {
    const { data, error } = await client.rpc("claim_riv_faceless_request");
    if (!error && data === true) return null;
    if (!error && data === false)
      return Response.json({ error: "Daily generation limit reached. Resets at midnight UTC. You can still use local files." }, { status: 429 });
  } catch {
    // Keep provider calls closed when the counter cannot be reached.
  }
  return Response.json({ error: "Could not check the generation limit. Try again later." }, { status: 503 });
}
