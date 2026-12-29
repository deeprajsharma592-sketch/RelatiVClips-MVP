/**
 * Edit brief — the creator's direction, plus the small local store the
 * workspace uses for an instant, offline-tolerant list.
 *
 * The backend stores the canonical brief (`/api/v1/edit/briefs`). This module
 * mirrors the newest ones in localStorage so the workspace still opens with
 * content when the API is slow, and so a tester never loses a half-written
 * direction on refresh.
 */

export type EditTier = "go" | "pro";
export type EditEffort = "low" | "medium" | "high";
export type EditBriefStatus = "draft" | "queued" | "sent";

export interface EditBrief {
  id: string;
  prompt: string;
  tier: EditTier;
  effort: EditEffort;
  source_url?: string | null;
  reference_url?: string | null;
  reference_name?: string | null;
  project_id?: string | null;
  clip_id?: string | null;
  created_at: string;
  status: EditBriefStatus;
}

export interface EditTierInfo {
  id: EditTier;
  label: string;
  available: boolean;
  model_hint: string;
}

export interface EditModelInfo {
  tier: EditTier;
  label: string;
  provider: string;
  model: string;
  max_tokens: number;
  available: boolean;
}

export interface EditAccess {
  remotion_skills?: boolean;
  motion_library?: import("./creative-profile").Reference[];
  allowed: boolean;
  gate_enabled: boolean;
  default_tier: EditTier;
  tiers: EditTierInfo[];
  models?: EditModelInfo[];
  brief_max_chars?: number;
}

export const MAX_BRIEF_CHARS = 2000;
const STORAGE_KEY = "relativ_edit_briefs_v1";
const MAX_STORED = 30;

const TIERS: EditTier[] = ["go", "pro"];
const EFFORTS: EditEffort[] = ["low", "medium", "high"];

export function normalizePrompt(value: string): string {
  return String(value || "").replace(/\s+/g, " ").trim();
}

export function clampPrompt(value: string): string {
  const clean = normalizePrompt(value);
  return clean.length > MAX_BRIEF_CHARS ? clean.slice(0, MAX_BRIEF_CHARS).trimEnd() : clean;
}

export function isEditTier(value: unknown): value is EditTier {
  return typeof value === "string" && TIERS.includes(value as EditTier);
}

export function isEditEffort(value: unknown): value is EditEffort {
  return typeof value === "string" && EFFORTS.includes(value as EditEffort);
}

const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "youtu.be",
  "music.youtube.com",
]);

export function isYouTubeUrl(value: string): boolean {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "https:" && url.protocol !== "http:") return false;
    const host = url.hostname.toLowerCase();
    return YOUTUBE_HOSTS.has(host) || host.endsWith(".youtube.com");
  } catch {
    return false;
  }
}

export function isHttpsUrl(value: string): boolean {
  try {
    return new URL(value.trim()).protocol === "https:";
  } catch {
    return false;
  }
}

function idFromBrowser(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `brief_local_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
  }
  return `brief_local_${Math.random().toString(36).slice(2, 14)}`;
}

export function buildBrief(input: {
  prompt: string;
  tier?: EditTier;
  effort?: EditEffort;
  sourceUrl?: string | null;
  referenceUrl?: string | null;
  referenceName?: string | null;
  projectId?: string | null;
  clipId?: string | null;
}): EditBrief {
  const prompt = clampPrompt(input.prompt);
  return {
    id: idFromBrowser(),
    prompt,
    tier: isEditTier(input.tier) ? input.tier : "go",
    effort: isEditEffort(input.effort) ? input.effort : "medium",
    source_url: input.sourceUrl?.trim() || null,
    reference_url: input.referenceUrl?.trim() || null,
    reference_name: input.referenceName?.trim() || null,
    project_id: input.projectId || null,
    clip_id: input.clipId || null,
    created_at: new Date().toISOString(),
    status: "draft",
  };
}

function coerceBrief(value: unknown): EditBrief | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  const prompt = normalizePrompt(String(record.prompt || ""));
  if (!prompt) return null;
  return {
    id: typeof record.id === "string" && record.id ? record.id : idFromBrowser(),
    prompt: prompt.slice(0, MAX_BRIEF_CHARS),
    tier: isEditTier(record.tier) ? record.tier : "go",
    effort: isEditEffort(record.effort) ? record.effort : "medium",
    source_url: typeof record.source_url === "string" ? record.source_url : null,
    reference_url: typeof record.reference_url === "string" ? record.reference_url : null,
    reference_name: typeof record.reference_name === "string" ? record.reference_name : null,
    project_id: typeof record.project_id === "string" ? record.project_id : null,
    clip_id: typeof record.clip_id === "string" ? record.clip_id : null,
    created_at:
      typeof record.created_at === "string" && record.created_at
        ? record.created_at
        : new Date().toISOString(),
    status:
      record.status === "queued" || record.status === "sent" ? record.status : "draft",
  };
}

export function mergeBriefs(primary: EditBrief[], secondary: EditBrief[]): EditBrief[] {
  const seen = new Set<string>();
  const merged: EditBrief[] = [];
  for (const brief of [...primary, ...secondary]) {
    if (seen.has(brief.id)) continue;
    seen.add(brief.id);
    merged.push(brief);
  }
  return merged
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, MAX_STORED);
}

export function loadLocalBriefs(): EditBrief[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const list = JSON.parse(raw) as unknown;
    if (!Array.isArray(list)) return [];
    return mergeBriefs(
      list.map(coerceBrief).filter((brief): brief is EditBrief => Boolean(brief)),
      [],
    );
  } catch {
    return [];
  }
}

export function saveLocalBrief(brief: EditBrief): EditBrief[] {
  const next = mergeBriefs([brief], loadLocalBriefs());
  if (typeof window === "undefined") return next;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    /* storage full or blocked: the backend copy is still authoritative */
  }
  return next;
}

export function updateLocalBrief(id: string, patch: Partial<EditBrief>): EditBrief[] {
  const next = loadLocalBriefs().map((brief) =>
    brief.id === id ? coerceBrief({ ...brief, ...patch }) ?? brief : brief,
  );
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
  }
  return next;
}

export function relativeTime(iso: string, now = Date.now()): string {
  const then = Date.parse(iso);
  if (!Number.isFinite(then)) return "just now";
  const seconds = Math.max(0, Math.round((now - then) / 1000));
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(then).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function effortLabel(effort: EditEffort): string {
  return effort === "high" ? "High" : effort === "low" ? "Low" : "Normal";
}

export function tierLabel(tier: EditTier): string {
  return tier === "pro" ? "Edit Pro" : "Riv GO";
}

export const MAX_BROLL_CLIPS = 6;

export interface BrollBriefSourceItem {
  assetId?: string;
  label: string;
  mode?: "fullscreen" | "pip";
  t0?: number;
  t1?: number;
}

export interface BrollBriefOutputItem {
  asset_id: string;
  label: string;
  mode: "fullscreen" | "pip";
  t0?: number;
  t1?: number;
}

/**
 * Normalize attached B-roll items with resolved `asset_id`s into the shared
 * `options.brief.broll` payload sent to `/process/local` and `/process/youtube`.
 */
export function buildBrollBriefItems(items: BrollBriefSourceItem[]): BrollBriefOutputItem[] {
  const out: BrollBriefOutputItem[] = [];
  for (const item of items) {
    const assetId = typeof item.assetId === "string" ? item.assetId.trim() : "";
    if (!assetId) continue;
    const label = String(item.label || assetId).trim() || assetId;
    const mode: "fullscreen" | "pip" = item.mode === "pip" ? "pip" : "fullscreen";
    const hasT0 = typeof item.t0 === "number" && Number.isFinite(item.t0) && item.t0 >= 0;
    const hasT1 = typeof item.t1 === "number" && Number.isFinite(item.t1) && item.t1 > 0;
    const validSpan = !hasT0 || !hasT1 || (item.t1 as number) > (item.t0 as number);
    out.push({
      asset_id: assetId,
      label,
      mode,
      ...(validSpan && hasT0 ? { t0: Math.round(item.t0! * 100) / 100 } : {}),
      ...(validSpan && hasT1 ? { t1: Math.round(item.t1! * 100) / 100 } : {}),
    });
  }
  return out;
}

export function isScenePhoto(file?: Pick<File, "name" | "type">): boolean {
  return !!file && /\.(jpe?g|png|webp)$/i.test(file.name) &&
    (!file.type || /^image\/(jpeg|png|webp)$/i.test(file.type));
}

export function photoKeywords(name: string): string {
  return name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").trim().slice(0, 60);
}
