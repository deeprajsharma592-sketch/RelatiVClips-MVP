import { createHash } from "node:crypto";
import { lookup } from "node:dns/promises";
import { isIP } from "node:net";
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
export const maxDuration = 60;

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

function isPrivateOrBlockedIpv4(ip: string): boolean {
  const parts = ip.split(".").map(Number);
  if (
    parts.length !== 4 ||
    parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)
  ) {
    return true;
  }
  const [a, b, c] = parts;
  return (
    a === 0 ||
    a === 10 ||
    a === 127 ||
    (a === 100 && b >= 64 && b <= 127) ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 0 && c === 0) ||
    (a === 192 && b === 168) ||
    (a === 198 && (b === 18 || b === 19)) ||
    a >= 224
  );
}

function parseIpv6Groups(raw: string): number[] | null {
  const addr = raw.toLowerCase();
  if (addr.includes("%")) return null;
  let normalized = addr;
  const lastColon = normalized.lastIndexOf(":");
  const tail = normalized.slice(lastColon + 1);
  if (tail.includes(".")) {
    const octets = tail.split(".").map(Number);
    if (
      octets.length !== 4 ||
      octets.some((n) => !Number.isInteger(n) || n < 0 || n > 255)
    ) {
      return null;
    }
    const hi = ((octets[0] << 8) | octets[1]).toString(16);
    const lo = ((octets[2] << 8) | octets[3]).toString(16);
    normalized = `${normalized.slice(0, lastColon + 1)}${hi}:${lo}`;
  }
  const halves = normalized.split("::");
  if (halves.length > 2) return null;
  const left = halves[0] ? halves[0].split(":") : [];
  const right = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - (left.length + right.length);
  if (
    (halves.length === 1 && missing !== 0) ||
    (halves.length === 2 && missing < 0)
  ) {
    return null;
  }
  const parts =
    halves.length === 2
      ? [...left, ...Array<string>(missing).fill("0"), ...right]
      : left;
  if (parts.length !== 8) return null;
  const groups: number[] = [];
  for (const part of parts) {
    if (!/^[0-9a-f]{1,4}$/.test(part)) return null;
    groups.push(Number.parseInt(part, 16));
  }
  return groups;
}

function isPrivateOrBlockedIp(ip: string): boolean {
  const addr = ip.trim().toLowerCase().replace(/^\[|\]$/g, "");
  const family = isIP(addr);
  if (family === 4) return isPrivateOrBlockedIpv4(addr);
  if (family === 6) {
    const g = parseIpv6Groups(addr);
    if (!g) return true;
    return (
      g.slice(0, 6).every((x) => x === 0) ||
      (g.slice(0, 5).every((x) => x === 0) && g[5] === 0xffff) ||
      (g[0] === 0x0064 &&
        g[1] === 0xff9b &&
        g[2] === 0 &&
        g[3] === 0 &&
        g[4] === 0 &&
        g[5] === 0) ||
      (g[0] === 0x0064 && g[1] === 0xff9b && g[2] === 0x0001) ||
      (g[0] === 0x0100 && g[1] === 0 && g[2] === 0 && g[3] === 0) ||
      (g[0] === 0x2001 && g[1] === 0x0db8) ||
      (g[0] & 0xfe00) === 0xfc00 ||
      (g[0] & 0xffc0) === 0xfe80 ||
      (g[0] & 0xffc0) === 0xfec0 ||
      (g[0] & 0xff00) === 0xff00
    );
  }
  return true;
}

function isPrivateOrBlockedHost(hostname: string): boolean {
  const host = hostname
    .trim()
    .toLowerCase()
    .replace(/^\[|\]$/g, "")
    .replace(/\.+$/, "");
  if (!host) return true;
  if (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    host === "::1" ||
    host.includes(":")
  ) {
    return true;
  }
  if (isIP(host) === 4) {
    return isPrivateOrBlockedIpv4(host);
  }
  return false;
}

async function hasPublicResolvedHost(hostname: string): Promise<boolean> {
  const host = hostname
    .trim()
    .toLowerCase()
    .replace(/^\[|\]$/g, "")
    .replace(/\.+$/, "");
  if (isPrivateOrBlockedHost(host)) return false;
  if (isIP(host) !== 0) {
    return !isPrivateOrBlockedIp(host);
  }
  try {
    const records = await lookup(host, { all: true, verbatim: true });
    if (!Array.isArray(records) || records.length === 0) return false;
    return records.every((record) => !isPrivateOrBlockedIp(record.address));
  } catch {
    return false;
  }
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
  if (!key)
    return fail(503, "OpenRouter image key is not configured on this server.");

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
    const signal = AbortSignal.any([req.signal, AbortSignal.timeout(40_000)]);
    const response = await fetch("https://openrouter.ai/api/v1/images", {
      method: "POST",
      headers: {
        Authorization: "Bearer " + key,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: resolvedModel,
        prompt: fullPrompt,
        size: "768x1344",
        n: 1,
      }),
      signal,
      redirect: "error",
      cache: "no-store",
    });

    if (!response.ok) {
      await response.body?.cancel().catch(() => {});
      return fail(502, "Image generation provider rejected the request.");
    }

    const payload = (await response.json().catch(() => null)) as {
      data?: Array<{ b64_json?: unknown; url?: unknown }>;
      usage?: { cost?: unknown };
    } | null;
    const item = Array.isArray(payload?.data) ? payload.data[0] : null;
    if (!item || typeof item !== "object")
      return fail(502, "Image provider returned an empty response.");

    let bytes: Buffer | null = null;
    if (typeof item.b64_json === "string") {
      bytes = decodeBase64Image(item.b64_json);
    } else if (typeof item.url === "string") {
      let parsedUrl: URL;
      try {
        parsedUrl = new URL(item.url);
      } catch {
        return fail(502, "Image provider returned an invalid URL.");
      }
      if (
        parsedUrl.protocol !== "https:" ||
        Boolean(parsedUrl.username || parsedUrl.password) ||
        (parsedUrl.port !== "" && parsedUrl.port !== "443") ||
        !(await hasPublicResolvedHost(parsedUrl.hostname))
      ) {
        return fail(502, "Image provider returned an unapproved URL.");
      }
      const imgRes = await fetch(parsedUrl.toString(), {
        method: "GET",
        signal,
        redirect: "manual",
        cache: "no-store",
      });
      if (imgRes.status >= 300 && imgRes.status < 400) {
        await imgRes.body?.cancel().catch(() => {});
        return fail(502, "Image provider returned an unapproved redirect.");
      }
      if (!imgRes.ok) {
        await imgRes.body?.cancel().catch(() => {});
        return fail(502, "Could not download generated image.");
      }
      bytes = await readBytesWithCap(imgRes, MAX_IMAGE_BYTES);
    }

    if (!bytes || bytes.length === 0 || bytes.length > MAX_IMAGE_BYTES)
      return fail(502, "Generated image was missing or exceeded the size limit.");

    const mimeType = detectImageMime(bytes);
    if (!mimeType)
      return fail(502, "Generated image failed format validation.");

    const rawCost = payload?.usage?.cost;
    const costUsd =
      typeof rawCost === "number" && Number.isFinite(rawCost) && rawCost >= 0
        ? rawCost
        : fallbackCostForModel(resolvedModel, resolvedTier);

    const dataUrl = `data:${mimeType};base64,${bytes.toString("base64")}`;
    cacheSet(cacheKey, { dataUrl, mimeType, model: resolvedModel, promptHash });

    return Response.json(
      {
        frameId,
        dataUrl,
        mimeType,
        model: resolvedModel,
        promptHash,
        costUsd,
        cached: false,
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
