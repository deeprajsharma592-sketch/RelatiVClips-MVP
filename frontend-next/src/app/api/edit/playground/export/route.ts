import { exportDeadline } from "@/app/edit/playground/window";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";
import { styles, bands, validPlan } from "@/app/edit/playground/plan";

export const maxDuration = 60;
const partSize = 3 * 1024 * 1024;
const fail = (status: number, error: string) =>
  Response.json({ error }, { status });
const fields = "id,bytes,phase,detail,submitted,download,updated_at,transcript";
async function access() {
  const client = await createSupabaseServerClient();
  const {
    data: { user },
  } = await client.auth.getUser();
  return user && playgroundAccess(user) ? { client, owner: user.id } : null;
}
export async function GET() {
  if (Date.now() >= exportDeadline) return fail(410, "Export test ended.");
  const a = await access();
  if (!a) return fail(403, "Sign in with a playground account.");
  const { data, error } = await a.client
    .from("playground_exports")
    .select(fields)
    .eq("owner_id", a.owner)
    .order("created_at", { ascending: false })
    .limit(4);
  if (error) return fail(503, "Export queue unavailable.");
  return Response.json(
    { jobs: data },
    { headers: { "Cache-Control": "private, no-store" } },
  );
}
export async function POST(req: Request) {
  if (req.headers.get("origin") !== new URL(req.url).origin)
    return fail(403, "Same-site requests only.");
  if (Date.now() >= exportDeadline) return fail(410, "Export test ended.");
  const a = await access();
  if (!a) return fail(403, "Sign in with a playground account.");
  const type = req.headers.get("content-type");
  const params = new URL(req.url).searchParams;
  if (type === "application/octet-stream" || (type === "application/json" && params.has("part"))) {
    const id = params.get("id"),
      i = Number(params.get("part"));
    if (!id || !params.get("part") || !Number.isInteger(i) || i < 0) return fail(400, "Invalid part.");
    const { data, error } = await a.client
      .from("playground_exports")
      .select("uploads,bytes")
      .eq("owner_id", a.owner)
      .eq("id", id)
      .eq("phase", "uploading")
      .eq("submitted", false)
      .maybeSingle();
    if (error) return fail(503, "Could not read upload session. Retry upload.");
    const target = data?.uploads?.[i];
    if (!target) return fail(409, "Upload is not ready.");
    const url = new URL(target);
    if (
      url.protocol !== "https:" ||
      !url.hostname.endsWith(".r2.cloudflarestorage.com") ||
      !url.pathname.endsWith("/playground-v1/" + id + "/" + i)
    )
      return fail(400, "Invalid upload destination.");
    let body: ArrayBuffer;
    if (type === "application/json") {
      const encoded = (await req.json().catch(() => null))?.base64;
      if (typeof encoded !== "string" || encoded.length > 4 * 1024 * 1024)
        return fail(400, "Invalid encoded part.");
      const decoded = Buffer.from(encoded, "base64");
      if (decoded.toString("base64") !== encoded) return fail(400, "Invalid encoded part.");
      body = new Uint8Array(decoded).buffer;
    } else {
      body = await req.arrayBuffer();
    }
    if (body.byteLength !== Math.min(partSize, data.bytes - i * partSize))
      return fail(400, "Incorrect part size.");
    const response = await fetch(url, {
      method: "PUT",
      body,
      redirect: "error",
      signal: AbortSignal.timeout(50000),
    }).catch(() => null);
    if (!response) return fail(504, "Storage transfer timed out. Retry upload.");
    return response.ok
      ? Response.json({ ok: true })
      : fail(502, `Storage rejected part ${i + 1} (HTTP ${response.status}).`);
  }
  if (type !== "application/json") return fail(415, "Expected JSON.");
  const body = await req.json().catch(() => null);
  if (typeof body?.submit === "string") {
    const { data, error } = await a.client
      .from("playground_exports")
      .update({ submitted: true })
      .eq("owner_id", a.owner)
      .eq("id", body.submit)
      .eq("phase", "uploading")
      .select(fields)
      .single();
    return error ? fail(409, "Could not start render.") : Response.json(data);
  }
  const { spec, bytes } = body ?? {};
  if (
    !Number.isSafeInteger(bytes) ||
    bytes < 1 ||
    bytes > 268435456 ||
    !spec ||
    typeof spec.style !== "string" ||
    !Object.hasOwn(styles, spec.style) ||
    !bands.includes(spec.band) ||
    typeof spec.calm !== "boolean" ||
    !["9:16", "16:9", "1:1"].includes(spec.format) ||
    typeof spec.auto !== "boolean"
  )
    return fail(400, "Invalid export settings.");
  const { style, band, calm, format, auto } = spec;
  const riv = spec.riv;
  if (
    riv !== undefined &&
    (!auto ||
      !(
        (riv === "choose" && ["th1", "th2", "th3"].includes(style)) ||
        (riv === "narrate" && !style.startsWith("th") && bytes <= 16000) ||
        (riv === "fixed" && style.startsWith("th"))
      ))
  )
    return fail(400, "Invalid Riv GO direction.");
  const lines = auto ? [] : spec.lines;
  if (
    !auto &&
    (!Array.isArray(lines) ||
      !lines.length ||
      lines.length > 24 ||
      lines.some(
        (l) =>
          !l ||
          typeof l.text !== "string" ||
          !l.text.trim() ||
          l.text.length > 100 ||
          !Number.isFinite(l.start),
      ) ||
      (spec.plan != null &&
        !validPlan(
          spec.plan,
          lines.map((l) => l.text),
        )))
  )
    return fail(400, "Review your caption timings and director plan.");
  const { data, error } = await a.client
    .from("playground_exports")
    .insert({
      bytes,
      spec: {
        ...(riv ? { riv } : {}),
        ...(riv === "choose" && typeof spec.direction === "string"
          ? { direction: spec.direction.slice(0, 2000) }
          : {}),
        style,
        band,
        calm,
        format,
        auto,
        lines,
        plan: auto ? null : (spec.plan ?? null),
      },
    })
    .select(fields)
    .single();
  if (error)
    return fail(
      409,
      error.code === "23505"
        ? "An export is already active."
        : "Could not queue export.",
    );
  return Response.json(data, { status: 201 });
}
