/**
 * Live browser API client matching `origin/RelatiVEdits` (`04d428c8`) D1–D4
 * routes in `backend/routers/edit_router.py`.
 *
 * Uses `apiPath()` from `@/lib/apiBase` and `credentials: "include"` so every
 * request flows through the same-origin Next.js proxy with the Supabase token.
 */

import { apiPath } from "@/lib/apiBase";
import type { EditDocumentInput, MeasurementSidecar } from "./renderer/types";

export class EditApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "EditApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class EditRevisionConflictError extends EditApiError {
  constructor(message = "This project was updated in another session.", detail?: unknown) {
    super(409, message, detail);
    this.name = "EditRevisionConflictError";
  }
}

export class EditTargetLockedError extends EditApiError {
  constructor(message = "This target is locked; unlock it before editing.", detail?: unknown) {
    super(423, message, detail);
    this.name = "EditTargetLockedError";
  }
}

export class EditValidationFailedError extends EditApiError {
  constructor(message = "Edit document or patch failed validation.", detail?: unknown) {
    super(422, message, detail);
    this.name = "EditValidationFailedError";
  }
}

export class EditAccessDeniedError extends EditApiError {
  constructor(message = "Access denied for this Edit resource.", detail?: unknown) {
    super(403, message, detail);
    this.name = "EditAccessDeniedError";
  }
}

export type EditActor = "user" | "model" | "system";

export interface EditProjectPayload {
  id: string;
  clip_id: string;
  title: string;
  look_version: string;
  latest_revision_id: string | null;
  latest_revision_number: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface EditRevisionPayload {
  id: string;
  project_id: string;
  revision_number: number;
  parent_revision_id: string | null;
  operation_id: string | null;
  doc_hash: string;
  schema_version: string;
  qc_verdict: string | null;
  actor: EditActor;
  created_at: string | null;
  document?: EditDocumentInput;
  qc_report?: Record<string, unknown>;
}

export interface EditPatchOp {
  kind:
    | "lock_target"
    | "unlock_target"
    | "move_caption"
    | "simplify_to_speaker"
    | "replace_graphic"
    | "update_node";
  target_id: string;
  params?: Record<string, unknown>;
  unlock?: boolean;
}

export interface EditRunTicket {
  run_id: string;
  status: string;
  event_url: string;
  snapshot_url: string;
  poll_url: string;
}

export interface EditCancelResult {
  success: boolean;
  run_id: string;
  status: string;
  charges: number;
}

export interface EditTasteRule {
  id?: string;
  rule_key?: string;
  predicate?: Record<string, unknown>;
  support?: number;
  confidence?: number;
  basis?: string;
  human_text?: string;
  version?: string;
}

function detailMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const rec = body as Record<string, unknown>;
    if (typeof rec.detail === "string" && rec.detail.trim()) return rec.detail.trim();
    if (rec.detail && typeof rec.detail === "object") {
      const d = rec.detail as Record<string, unknown>;
      if (Array.isArray(d.errors) && d.errors.length > 0) {
        return d.errors.map(String).join("; ");
      }
      if (typeof d.message === "string" && d.message.trim()) return d.message.trim();
    }
    if (typeof rec.error === "string" && rec.error.trim()) return rec.error.trim();
  }
  return fallback;
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 20_000,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(apiPath(path), {
    credentials: "include",
    cache: "no-store",
    signal: init.signal ?? AbortSignal.timeout(timeoutMs),
    ...init,
    headers,
  });

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const msg = detailMessage(body, `Edit API request failed (HTTP ${response.status})`);
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as Record<string, unknown>).detail
        : body;
    if (response.status === 409) throw new EditRevisionConflictError(msg, detail);
    if (response.status === 423) throw new EditTargetLockedError(msg, detail);
    if (response.status === 422) throw new EditValidationFailedError(msg, detail);
    if (response.status === 403) throw new EditAccessDeniedError(msg, detail);
    throw new EditApiError(response.status, msg, detail);
  }
  return body as T;
}

export async function createEditProject(input: {
  clip_id: string;
  title?: string;
  look_version?: string;
  document?: EditDocumentInput | null;
  operation_id?: string;
  actor?: EditActor;
}): Promise<{ success: boolean; project: EditProjectPayload; revision: EditRevisionPayload | null }> {
  return requestJson("/api/v1/edit/projects", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getEditProject(
  projectId: string,
): Promise<{ success: boolean; project: EditProjectPayload }> {
  return requestJson(`/api/v1/edit/projects/${encodeURIComponent(projectId)}`);
}

export async function listEditRevisions(
  projectId: string,
  limit = 50,
): Promise<{ success: boolean; project_id: string; revisions: EditRevisionPayload[] }> {
  return requestJson(
    `/api/v1/edit/projects/${encodeURIComponent(projectId)}/revisions?limit=${encodeURIComponent(String(limit))}`,
  );
}

export async function commitEditRevision(
  projectId: string,
  input: {
    document: EditDocumentInput;
    base_revision_id?: string | null;
    operation_id?: string | null;
    actor?: EditActor;
    model_id?: string | null;
    run_id?: string | null;
  },
): Promise<{
  success: boolean;
  replayed: boolean;
  correction_count: number;
  revision: EditRevisionPayload;
}> {
  return requestJson(`/api/v1/edit/projects/${encodeURIComponent(projectId)}/revisions`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function applyEditPatch(
  projectId: string,
  input: {
    op: EditPatchOp;
    base_revision_id: string;
    operation_id: string;
    actor?: EditActor;
  },
): Promise<{
  success: boolean;
  replayed: boolean;
  correction_count: number;
  scene_hashes: Record<string, string>;
  revision: EditRevisionPayload;
}> {
  return requestJson(`/api/v1/edit/projects/${encodeURIComponent(projectId)}/patches`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function undoEditRevision(
  projectId: string,
  input: {
    base_revision_id: string;
    operation_id: string;
    target_revision_id?: string | null;
  },
): Promise<{
  success: boolean;
  replayed: boolean;
  revision: EditRevisionPayload;
}> {
  return requestJson(`/api/v1/edit/projects/${encodeURIComponent(projectId)}/undo`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function ingestEditSidecar(
  projectId: string,
  revisionId: string,
  sidecar: MeasurementSidecar,
): Promise<{
  success: boolean;
  verdict: string;
  report: Record<string, unknown>;
  revision: EditRevisionPayload;
}> {
  return requestJson(
    `/api/v1/edit/projects/${encodeURIComponent(projectId)}/revisions/${encodeURIComponent(revisionId)}/sidecar`,
    {
      method: "POST",
      body: JSON.stringify({ sidecar }),
    },
  );
}

export async function startEditRun(input: {
  clip_id: string;
  source_path: string;
  start?: number;
  end: number;
  style?: string;
  style_overrides?: Record<string, unknown> | null;
  brief?: Record<string, unknown> | null;
}): Promise<EditRunTicket> {
  return requestJson("/api/v1/edit/runs", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getEditRun(runId: string): Promise<Record<string, unknown>> {
  return requestJson(`/api/v1/edit/runs/${encodeURIComponent(runId)}`);
}

export async function cancelEditRun(runId: string): Promise<EditCancelResult> {
  return requestJson(`/api/v1/edit/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });
}

export async function approveEditRun(
  runId: string,
  input: { trigger?: "approve" | "download"; require_remotion?: boolean } = {},
): Promise<Record<string, unknown>> {
  return requestJson(`/api/v1/edit/runs/${encodeURIComponent(runId)}/approve`, {
    method: "POST",
    body: JSON.stringify({
      trigger: input.trigger ?? "approve",
      require_remotion: Boolean(input.require_remotion),
    }),
  });
}

export async function recordEditCorrections(
  clipId: string,
  input: {
    before?: EditDocumentInput;
    after?: EditDocumentInput;
    events?: Array<Record<string, unknown>>;
    actor?: EditActor;
    model_id?: string | null;
    run_id?: string | null;
  },
): Promise<{ success: boolean; clip_id: string; count: number; kinds: Record<string, number> }> {
  return requestJson(`/api/v1/edit/${encodeURIComponent(clipId)}/corrections`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function fetchTasteRules(): Promise<{
  success: boolean;
  rules: EditTasteRule[];
  count: number;
}> {
  return requestJson("/api/v1/edit/taste/rules");
}

export async function applyTasteRules(document: EditDocumentInput): Promise<{
  success: boolean;
  document: EditDocumentInput;
  rule_count: number;
}> {
  return requestJson("/api/v1/edit/taste/rules/apply", {
    method: "POST",
    body: JSON.stringify({ document }),
  });
}

export async function deleteTasteRule(
  ruleKey: string,
): Promise<{ success: boolean; removed: boolean }> {
  return requestJson(`/api/v1/edit/taste/rules/${encodeURIComponent(ruleKey)}`, {
    method: "DELETE",
  });
}
