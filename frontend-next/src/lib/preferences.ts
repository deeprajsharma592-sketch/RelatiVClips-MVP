/**
 * Preference signals for editor toggles.
 *
 * Every layer toggle and style change is one signal. Signals are queued in
 * localStorage first so a missing endpoint never loses them, then flushed to
 * POST /api/v1/edit/{clip}/preferences. A 404 keeps the queue for a later
 * deploy; a 2xx removes the delivered signal.
 */

import { apiPath } from "./apiBase";

export interface PreferenceSignal {
  id: string;
  clip_id: string;
  kind: "layer_toggle" | "style_change";
  target: string;
  enabled?: boolean;
  value?: string;
  at: number;
  source: "editor";
}

const QUEUE_KEY = "relativ:edit-preferences:v1";
const MAX_QUEUE = 200;
let memoryQueue: PreferenceSignal[] = [];

function hasStorage(): boolean {
  return typeof window !== "undefined" && typeof window.localStorage !== "undefined";
}

export function readPreferenceQueue(): PreferenceSignal[] {
  if (!hasStorage()) return [...memoryQueue];
  try {
    const raw = window.localStorage.getItem(QUEUE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed)
      ? parsed.filter(
          (item): item is PreferenceSignal =>
            Boolean(item && typeof item === "object" && typeof item.id === "string" && typeof item.clip_id === "string"),
        )
      : [];
  } catch {
    return [];
  }
}

export function writePreferenceQueue(queue: PreferenceSignal[]): void {
  const bounded = queue.slice(-MAX_QUEUE);
  if (!hasStorage()) {
    memoryQueue = bounded;
    return;
  }
  try {
    window.localStorage.setItem(QUEUE_KEY, JSON.stringify(bounded));
  } catch {
    memoryQueue = bounded;
  }
}

export function clearPreferenceQueue(): void {
  memoryQueue = [];
  if (!hasStorage()) return;
  try {
    window.localStorage.removeItem(QUEUE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function appendPreference(
  queue: PreferenceSignal[],
  signal: PreferenceSignal,
): PreferenceSignal[] {
  const withoutDuplicate = queue.filter((item) => item.id !== signal.id);
  return [...withoutDuplicate, signal].slice(-MAX_QUEUE);
}

export function dropDelivered(
  queue: PreferenceSignal[],
  deliveredIds: Iterable<string>,
): PreferenceSignal[] {
  const delivered = new Set(deliveredIds);
  return queue.filter((item) => !delivered.has(item.id));
}

let preferenceCounter = 0;

function makeId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  preferenceCounter += 1;
  return `${Date.now().toString(36)}-${preferenceCounter.toString(36)}`;
}

export function enqueuePreference(
  signal: Omit<PreferenceSignal, "id" | "at" | "source">,
): PreferenceSignal {
  const next: PreferenceSignal = {
    ...signal,
    id: makeId(),
    at: Date.now(),
    source: "editor",
  };
  writePreferenceQueue(appendPreference(readPreferenceQueue(), next));
  return next;
}

export interface FlushResult {
  delivered: number;
  remaining: number;
  endpointAvailable: boolean;
}

/**
 * Best-effort flush. Each signal is POSTed independently so one bad clip id
 * cannot block the rest of the queue. On 404/405 the endpoint is recorded as
 * unavailable and the entire queue is kept.
 */
export async function flushPreferenceQueue(): Promise<FlushResult> {
  const queue = readPreferenceQueue();
  if (queue.length === 0) return { delivered: 0, remaining: 0, endpointAvailable: true };

  const delivered: string[] = [];
  let endpointAvailable = true;
  for (const signal of queue) {
    try {
      const response = await fetch(
        apiPath(`/api/v1/edit/${encodeURIComponent(signal.clip_id)}/preferences`),
        {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ signals: [signal] }),
          signal: AbortSignal.timeout(8_000),
        },
      );
      if (response.ok) {
        delivered.push(signal.id);
        continue;
      }
      if (response.status === 404 || response.status === 405) {
        endpointAvailable = false;
        break;
      }
      // 5xx / 429: keep the signal and try the next one.
    } catch {
      endpointAvailable = false;
      break;
    }
  }
  writePreferenceQueue(dropDelivered(queue, delivered));
  return {
    delivered: delivered.length,
    remaining: readPreferenceQueue().length,
    endpointAvailable,
  };
}
