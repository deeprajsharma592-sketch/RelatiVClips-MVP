import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";
import { cleanReview } from "@/app/edit/studio/review";

async function handle(req: Request) {
  const fail = (status: number) =>
    Response.json({ error: "Could not sync feedback." }, { status });
  if (
    req.method !== "GET" &&
    (req.headers.get("origin") !== new URL(req.url).origin ||
      req.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !==
        "application/json")
  )
    return fail(403);
  const client = await createSupabaseServerClient();
  const {
    data: { user },
  } = await client.auth.getUser();
  if (!user || !playgroundAccess(user)) return fail(403);
  if (req.method === "GET") {
    const { data, error } = await client.from("riv_reviews")
      .select("id,review")
      .eq("owner_id", user.id)
      .order("created_at", { ascending: false })
      .limit(60);
    if (error) return fail(503);
    return Response.json(
      data.flatMap(({ id, review }) => {
        const clean = cleanReview(review);
        return clean ? [{ id, review: clean }] : [];
      }),
      { headers: { "Cache-Control": "private, no-store" } },
    );
  }
  const raw = await req.text();
  if (new TextEncoder().encode(raw).byteLength > 16000) return fail(413);
  const parsed = await new Response(raw).json().catch(() => null);
  const body =
    parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  if (
    !body ||
    typeof body.id !== "string" ||
    !/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(body.id)
  )
    return fail(400);
  if (req.method === "DELETE") {
    const { error } = await client.from("riv_reviews")
      .delete()
      .eq("owner_id", user.id)
      .eq("id", body.id);
    return error ? fail(503) : Response.json({ ok: true });
  }
  const review = cleanReview(body.review);
  if (!review) return fail(400);
  const { error } = await client.from("riv_reviews").insert({ id: body.id, review });
  return error && error.code !== "23505"
    ? fail(503)
    : Response.json({ ok: true });
}
export { handle as POST, handle as DELETE, handle as GET };
