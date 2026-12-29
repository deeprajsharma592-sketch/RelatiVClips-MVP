import { createHash } from "node:crypto";
import sharp from "sharp";
import { getBackendBase } from "@/lib/backend-base";
import { claimEditRequest } from "../../quota";
import {
  FACELESS_IMAGE_MODELS,
  buildKeyframePrompt,
  defaultVisualBible,
  type FacelessImageTier,
  type VisualBible,
} from "@/app/edit/studio/faceless-story";
import { playgroundCohortAccess } from "@/lib/playground-access";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const runtime = "nodejs";
export const maxDuration = 90;

const MAX_BODY_BYTES = 12_000;
const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const MAX_CACHE = 40;
const MAX_CACHE_BYTES = 24 * 1024 * 1024;
const MAX_IN_FLIGHT_PER_USER = 3;

const inFlight = new Map<string, number>();
type CachedImage = {
  dataUrl: string;
  mimeType: string;
  model: string;
  promptHash: string;
  byteSize: number;
};
const cache = new Map<string, CachedImage>();
let cacheBytes = 0;

const fail = (status: number, error: string) =>
  Response.json({ error }, { status });

function cacheGet(key: string): CachedImage | undefined {
  const hit = cache.get(key);
  if (!hit) return undefined;
  cache.delete(key);
  cache.set(key, hit);
  return hit;
}

function cacheSet(key: string, value: Omit<CachedImage, "byteSize">) {
  const existing = cache.get(key);
  if (existing) {
    cacheBytes -= existing.byteSize;
    cache.delete(key);
  }
  const byteSize = Buffer.byteLength(value.dataUrl, "utf8");
  if (byteSize > MAX_CACHE_BYTES) {
    if (cacheBytes < 0) cacheBytes = 0;
    return;
  }
  while (
    (cache.size >= MAX_CACHE || cacheBytes + byteSize > MAX_CACHE_BYTES) &&
    cache.size > 0
  ) {
    const oldest = cache.keys().next().value;
    if (!oldest) break;
    const entry = cache.get(oldest);
    if (entry) cacheBytes -= entry.byteSize;
    cache.delete(oldest);
  }
  if (cacheBytes < 0) cacheBytes = 0;
  cache.set(key, { ...value, byteSize });
  cacheBytes += byteSize;
}

function hasNullByte(value: unknown): boolean {
  return typeof value === "string" && value.includes("\0");
}

function sanitizeVisualBible(raw: unknown): Partial<VisualBible> | null {
  if (raw === undefined) return {};
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const obj = raw as Record<string, unknown>;
  const strFields = [
    "styleName",
    "artDirection",
    "lighting",
    "characterAnchor",
    "lens",
    "negativeRules",
  ] as const;
  for (const field of strFields) {
    if (obj[field] !== undefined && (typeof obj[field] !== "string" || hasNullByte(obj[field]))) {
      return null;
    }
  }
  const paletteRaw = obj.palette;
  let palette: VisualBible["palette"] | undefined;
  if (paletteRaw !== undefined) {
    if (!paletteRaw || typeof paletteRaw !== "object" || Array.isArray(paletteRaw)) {
      return null;
    }
    const p = paletteRaw as Record<string, unknown>;
    palette = {
      bg: typeof p.bg === "string" ? p.bg : "",
      secondary: typeof p.secondary === "string" ? p.secondary : "",
      accent: typeof p.accent === "string" ? p.accent : "",
      highlight: typeof p.highlight === "string" ? p.highlight : "",
      text: typeof p.text === "string" ? p.text : "",
    };
  }
  return {
    styleName: typeof obj.styleName === "string" ? obj.styleName.slice(0, 80) : undefined,
    artDirection: typeof obj.artDirection === "string" ? obj.artDirection.slice(0, 400) : undefined,
    lighting: typeof obj.lighting === "string" ? obj.lighting.slice(0, 200) : undefined,
    characterAnchor:
      typeof obj.characterAnchor === "string" ? obj.characterAnchor.slice(0, 240) : undefined,
    lens: typeof obj.lens === "string" ? obj.lens.slice(0, 200) : undefined,
    negativeRules:
      typeof obj.negativeRules === "string" ? obj.negativeRules.slice(0, 240) : undefined,
    palette,
  };
}

function detectImageMime(bytes: Buffer): "image/png" | "image/jpeg" | "image/webp" | null {
  if (
    bytes.length >= 8 &&
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a
  ) {
    return "image/png";
  }
  if (
    bytes.length >= 3 &&
    bytes[0] === 0xff &&
    bytes[1] === 0xd8 &&
    bytes[2] === 0xff
  ) {
    return "image/jpeg";
  }
  if (
    bytes.length >= 12 &&
    bytes.toString("ascii", 0, 4) === "RIFF" &&
    bytes.toString("ascii", 8, 12) === "WEBP"
  ) {
    return "image/webp";
  }
  return null;
}

async function readBytesWithCap(res: Response, capBytes: number): Promise<Buffer | null> {
  const declared = Number(res.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > capBytes) {
    await res.body?.cancel().catch(() => {});
    return null;
  }
  if (!res.body) return null;
  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.length;
    if (total > capBytes) {
      await reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks);
}

function decodeBase64Image(raw: string): Buffer | null {
  const cleaned = raw.replace(/\s+/g, "");
  if (!cleaned || cleaned.length % 4 !== 0 || !/^[a-zA-Z0-9+/]+={0,2}$/.test(cleaned)) {
    return null;
  }
  const estimatedBytes = Math.floor((cleaned.length * 3) / 4);
  if (estimatedBytes > MAX_IMAGE_BYTES + 2) return null;
  const bytes = Buffer.from(cleaned, "base64");
  if (bytes.length === 0 || bytes.length > MAX_IMAGE_BYTES) return null;
  return bytes;
}

function fallbackCostForModel(model: string, tier: Exclude<FacelessImageTier, "byo">): number {
  if (model === FACELESS_IMAGE_MODELS.budget.id) {
    return FACELESS_IMAGE_MODELS.budget.costPerImageUsd;
  }
  if (model === FACELESS_IMAGE_MODELS.standard.id) {
    return FACELESS_IMAGE_MODELS.standard.costPerImageUsd;
  }
  return FACELESS_IMAGE_MODELS[tier].costPerImageUsd;
}

export async function POST(req: Request) {
  const contentType = req.headers
    .get("content-type")
    ?.split(";")[0]
    .trim()
    .toLowerCase();
  if (
    req.headers.get("origin") !== new URL(req.url).origin ||
    contentType !== "application/json"
  )
    return fail(403, "Same-site requests only.");

  const client = await createSupabaseServerClient();
  const {
    data: { user },
  } = await client.auth.getUser();
  // Individual redraws do not reserve credits. Keep this path cohort-only
  // even when public users can plan stories and queue metered jobs.
  if (!user || !playgroundCohortAccess(user))
    return fail(403, "AI still previews are in private beta. Use graphic cards or queue a cloud render.");

  const raw = await req.text();
  if (Buffer.byteLength(raw, "utf8") > MAX_BODY_BYTES)
    return fail(413, "Image prompt payload is too large.");
  const body = await new Response(raw).json().catch(() => null);
  if (!body || typeof body !== "object" || Array.isArray(body))
    return fail(400, "Invalid image request payload.");

  const {
    frameId,
    prompt,
    visualBible: rawBible,
    model: requestedModel,
    imageTier: rawTier,
    forceRefresh = false,
  } = body as Record<string, unknown>;

  if (
    typeof frameId !== "string" ||
    !/^k[1-9]\d?$/.test(frameId) ||
    typeof prompt !== "string" ||
    !prompt.trim() ||
    prompt.length > 1200 ||
    hasNullByte(prompt) ||
    typeof forceRefresh !== "boolean"
  )
    return fail(400, "Check the frame ID and image prompt.");

  if (rawTier === "byo")
    return fail(400, "Graphic cards tier does not generate AI images.");
  if (rawTier !== undefined && rawTier !== "standard" && rawTier !== "budget")
    return fail(400, "Unsupported image tier.");
  const resolvedTier: Exclude<FacelessImageTier, "byo"> =
    rawTier === "budget" ? "budget" : "standard";

  const sanitizedBible = sanitizeVisualBible(rawBible);
  if (sanitizedBible === null)
    return fail(400, "Invalid visual bible settings.");

  const envModel = process.env.OPENROUTER_IMAGE_MODEL?.trim() || "";
  const allowlist = new Set<string>([
    FACELESS_IMAGE_MODELS.standard.id,
    FACELESS_IMAGE_MODELS.budget.id,
    ...(envModel ? [envModel] : []),
  ]);

  let resolvedModel: string;
  if (requestedModel !== undefined) {
    if (typeof requestedModel !== "string" || !allowlist.has(requestedModel.trim()))
      return fail(400, "Image model is not in the approved allowlist.");
    resolvedModel = requestedModel.trim();
  } else if (rawTier === "budget") {
    resolvedModel = FACELESS_IMAGE_MODELS.budget.id;
  } else if (rawTier === "standard") {
    resolvedModel = FACELESS_IMAGE_MODELS.standard.id;
  } else {
    resolvedModel = envModel || FACELESS_IMAGE_MODELS.standard.id;
  }

  const key =
    process.env.OPENROUTER_IMAGE_API_KEY?.trim() ||
    process.env.OPENROUTER_API_KEY?.trim();
  // Schnell is served by LOQ through Azure, not in the OpenRouter image catalog.
  const backend = !key || resolvedModel === FACELESS_IMAGE_MODELS.budget.id;
  const base = backend ? getBackendBase() : "";
  if (backend && (!base || (process.env.NODE_ENV === "production" && !base.startsWith("https://"))))
    return fail(503, "Illustration generation is unavailable.");

  const fullPrompt =
    rawBible !== undefined
      ? buildKeyframePrompt(defaultVisualBible("noir_thriller", sanitizedBible), {
          id: frameId,
          label: frameId,
          prompt: prompt.trim(),
          subject: "",
          mood: "cohesive story still",
        })
      : prompt.trim();

  const promptHash = createHash("sha256")
    .update(`${resolvedModel}|9:16|${fullPrompt}`)
    .digest("hex");
  const cacheKey = `${user.id}:${promptHash}`;

  if (!forceRefresh) {
    const cached = cacheGet(cacheKey);
    if (cached) {
      return Response.json(
        {
          frameId,
          dataUrl: cached.dataUrl,
          mimeType: cached.mimeType,
          model: cached.model,
          promptHash: cached.promptHash,
          costUsd: 0,
          cached: true,
          fallback: false,
        },
        { headers: { "Cache-Control": "private, no-store" } },
      );
    }
  }

  const activeCount = inFlight.get(user.id) ?? 0;
  if (activeCount >= MAX_IN_FLIGHT_PER_USER)
    return fail(429, "Too many image generations in flight. Wait a moment.");
  inFlight.set(user.id, activeCount + 1);

  try {
    const token = backend
      ? (await client.auth.getSession()).data.session?.access_token
      : key;
    if (!token) return fail(403, "Sign in again to generate illustrations.");
    if (req.signal.aborted) return fail(400, "Request cancelled.");
    const denied = backend ? null : await claimEditRequest(client, user);
    if (denied) return denied;
    const signal = AbortSignal.any([req.signal, AbortSignal.timeout(75_000)]);
    const response = await fetch(backend
      ? base + "/api/v1/faceless/images"
      : "https://openrouter.ai/api/v1/images", {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(backend ? {
        model: resolvedModel,
        keyframes: [{ id: frameId, prompt: prompt.trim() }],
        visual_bible: rawBible === undefined ? undefined : sanitizedBible,
        aspect_ratio: "9:16",
        force_refresh: forceRefresh,
      } : {
        model: resolvedModel,
        prompt: fullPrompt,
        aspect_ratio: "9:16",
        response_format: "b64_json",
        output_format: "jpeg",
        n: 1,
      }),
      signal,
      redirect: "error",
      cache: "no-store",
    });

    if (!response.ok) {
      await response.body?.cancel().catch(() => {});
      if (response.status === 429) return fail(429, "Image limit reached. Try later or use your own stills.");
      return fail(502, "Image generation provider rejected the request.");
    }

    // Only inline bytes are accepted. Never follow a provider-supplied URL.
    const rawPayload = await readBytesWithCap(response, 12 * 1024 * 1024);
    if (!rawPayload) return fail(502, "Image response exceeded the size limit.");
    const payload = JSON.parse(rawPayload.toString("utf8"));
    const frame = backend ? payload?.frames?.[0] : undefined;
    if (backend && (!frame || frame.frame_id !== frameId || frame.fallback ||
        typeof frame.data_url !== "string" || !/^data:image\/(jpeg|png|webp);base64,/.test(frame.data_url)))
      return fail(502, "This illustration is unavailable. Try graphic cards.");
    const encoded = backend ? frame.data_url.split(",")[1] : payload?.data?.[0]?.b64_json;
    const bytes = typeof encoded === "string" ? decodeBase64Image(encoded) : null;
    if (!bytes || !detectImageMime(bytes))
      return fail(502, "Generated image failed format validation.");

    const image = sharp(bytes, { limitInputPixels: 5_000_000 });
    const { width, height } = await image.metadata();
    if (width >= height) return fail(502, "Expected a vertical illustration.");
    const jpeg = await image.resize(1080, 1920, { fit: "cover" })
      .jpeg({ quality: 88 }).toBuffer();
    if (jpeg.length > 3_000_000) return fail(502, "Image exceeded the size limit.");
    const mimeType = "image/jpeg";
    const cached = frame?.cached === true;
    const rawCost = backend ? frame.cost_usd : payload?.usage?.cost;
    const reported = typeof rawCost === "number" && Number.isFinite(rawCost) && rawCost >= 0;
    const costUsd = cached ? 0 : reported ? rawCost : fallbackCostForModel(resolvedModel, resolvedTier);
    const costEstimated = !cached && !reported;
    const dataUrl = `data:${mimeType};base64,${jpeg.toString("base64")}`;
    cacheSet(cacheKey, { dataUrl, mimeType, model: resolvedModel, promptHash });

    return Response.json(
      {
        frameId,
        dataUrl,
        mimeType,
        model: resolvedModel,
        promptHash,
        costUsd,
        costEstimated,
        cached,
        fallback: false,
      },
      { headers: { "Cache-Control": "private, no-store" } },
    );
  } catch {
    return fail(502, "Image generation failed. Try redrawing this frame.");
  } finally {
    const next = (inFlight.get(user.id) ?? 1) - 1;
    if (next <= 0) inFlight.delete(user.id);
    else inFlight.set(user.id, next);
  }
}
