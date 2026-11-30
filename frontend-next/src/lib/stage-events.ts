/**
 * Stage event parsing for the editor feed.
 *
 * Only names that appear in docs/AGENTIC_EDIT.md §4 are accepted as stages;
 * anything else is ignored. The UI can therefore show "real stage names only"
 * by rendering this list verbatim.
 */

import {
  STAGE_NAMES,
  isStageName,
  type EditLayer,
  type StageName,
  layersForStage,
} from "./edit-document";

export type FeedTransport = "connecting" | "sse" | "polling" | "offline";

export interface StageSample {
  name: StageName;
  /** Client receive time (ms). Server `at` is used when it is a number/ISO. */
  at: number;
  source: "sse" | "poll" | "initial";
}

export interface ObservedStep {
  /** Raw backend step name, shown exactly as received. */
  name: string;
  at: number;
  source: "poll";
}

export interface StagePayload {
  stage: StageName;
  edit: unknown;
  at: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asAt(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value < 10_000_000_000 ? value * 1000 : value;
  }
  if (typeof value === "string") {
    const parsed = Date.parse(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

/**
 * Parse one SSE message. Supports both shapes the backend may use:
 *   event: layout_ready  data: {"layout_segments": [...]}
 *   event: message       data: {"stage": "layout_ready", "edit": {...}}
 */
export function parseStagePayload(eventName: string, raw: unknown, receivedAt = Date.now()): StagePayload | null {
  let data: unknown = raw;
  if (typeof raw === "string") {
    if (!raw.trim()) return null;
    try {
      data = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  if (!isRecord(data)) return null;
  const named = isStageName(eventName) ? eventName : null;
  const embedded = isStageName(data.stage) ? (data.stage as StageName) : null;
  const stage = named || embedded;
  if (!stage) return null;
  const edit = "edit" in data ? data.edit : data;
  return { stage, edit, at: asAt(data.at) ?? receivedAt };
}

export function mergeStageSample(existing: StageSample[], sample: StageSample): StageSample[] {
  if (existing.some((item) => item.name === sample.name)) return existing;
  const next = [...existing, sample];
  next.sort((a, b) => STAGE_NAMES.indexOf(a.name) - STAGE_NAMES.indexOf(b.name));
  return next;
}

export function mergeObservedStep(existing: ObservedStep[], step: ObservedStep): ObservedStep[] {
  if (!step.name.trim()) return existing;
  const without = existing.filter((item) => item.name !== step.name);
  return [...without, step].slice(-12);
}

export function layersFromStages(stages: StageSample[]): EditLayer[] {
  const layers = new Set<EditLayer>();
  for (const sample of stages) {
    for (const layer of layersForStage(sample.name)) layers.add(layer);
  }
  return [...layers];
}

/** Backend step names that happen to be canonical stages unlock layers too. */
export function canonicalStage(stepName: string | null | undefined): StageName | null {
  if (!stepName) return null;
  const normalized = stepName.trim().toLowerCase().replace(/[\s-]+/g, "_");
  return isStageName(normalized) ? normalized : null;
}

export function transportLabel(transport: FeedTransport): string {
  switch (transport) {
    case "sse":
      return "SSE live";
    case "polling":
      return "Polling (SSE unavailable)";
    case "connecting":
      return "Connecting";
    default:
      return "Offline";
  }
}

export function stageNeedsLayer(stage: StageName, layer: EditLayer): boolean {
  return layersForStage(stage).includes(layer);
}
