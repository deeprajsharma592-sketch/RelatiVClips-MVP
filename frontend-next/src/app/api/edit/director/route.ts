import { getVercelOidcTokenSync } from "@vercel/oidc";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";
import { models } from "@/app/edit/playground/plan";
import { revise } from "@/app/edit/studio/cut";
export const maxDuration = 60;
const recent = new Map<string, number>();
const fail = (status: number, error: string) =>
  Response.json({ error }, { status });
export async function POST(req: Request) {
  if (
    req.headers.get("origin") !== new URL(req.url).origin ||
    req.headers.get("content-type") !== "application/json"
  )
    return fail(403, "Same-site requests only.");
  const {
    data: { user },
  } = await (await createSupabaseServerClient()).auth.getUser();
  if (!user || !playgroundAccess(user))
    return fail(403, "Sign in with your tester account.");
  const raw = await req.text();
  if (raw.length > 12000) return fail(413, "Shorten your request.");
  const { prompt, scene, playhead, context } =
    (await new Response(raw).json().catch(() => null)) ?? {};
  if (
    typeof prompt !== "string" ||
    !prompt.trim() ||
    prompt.length > 1200 ||
    typeof context !== "string" ||
    context.length > 6000 ||
    !scene ||
    !Number.isFinite(scene.start) ||
    !Number.isFinite(scene.end) ||
    !Number.isFinite(playhead) ||
    scene.start < 0 ||
    scene.end > 300 ||
    scene.end - scene.start < 0.1
  )
    return fail(400, "Check your scene and request.");
  const key = user.id;
  if (Date.now() - (recent.get(key) ?? 0) < 4000)
    return fail(429, "Wait a few seconds and retry.");
  recent.set(key, Date.now());
  try {
    const response = await fetch(
      "https://ai-gateway.vercel.sh/v1/chat/completions",
      {
        method: "POST",
        headers: {
          Authorization:
            "Bearer " +
            (process.env.AI_GATEWAY_API_KEY || getVercelOidcTokenSync()),
          "Content-Type": "application/json",
        },
        signal: AbortSignal.timeout(50000),
        cache: "no-store",
        body: JSON.stringify({
          model: models.deepseek,
          max_tokens: 500,
          response_format: { type: "json_object" },
          messages: [
            {
              role: "system",
              content:
                'You are Riv GO, an editor. You have scene data and written context only. Never claim to have watched or heard media. Respond to the latest request. Suggest only the requested change to the selected scene. Return JSON {"reply":"short editorial rationale or clarification","change":{}}. Allowed optional fields: trimStart and trimEnd are seconds to REMOVE, zoom absolute 1 to 2, muted boolean, title overlay string up to 80 chars (empty removes), splitAt in seconds relative to scene start. Keep at least 0.1s per piece. No deletion. For unsupported requests or advice return change null and explain. Never say you applied changes.',
            },
            {
              role: "user",
              content: JSON.stringify({ scene, playhead, context, prompt }),
            },
          ],
        }),
      },
    );
    if (!response.ok)
      return fail(
        502,
        "Riv GO is unavailable. Manual editing is still available.",
      );
    const { reply, change } = JSON.parse(
      (await response.json()).choices[0].message.content,
    );
    if (typeof reply !== "string" || !reply.trim()) throw Error();
    if (change != null) revise([scene], 0, change);
    return Response.json({
      reply: reply.slice(0, 600),
      change: change ?? null,
    });
  } catch {
    return fail(
      502,
      "No usable proposal. Try a shorter, more specific request.",
    );
  }
}
