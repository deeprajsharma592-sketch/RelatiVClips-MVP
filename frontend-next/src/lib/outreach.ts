import { apiPath } from "@/lib/apiBase";

export class OutreachApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiPath(path), {
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status}).`;
    try {
      const body = await response.json();
      message = body.detail || body.error || message;
    } catch {}
    throw new OutreachApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export interface OutreachKeyState {
  masked: string;
  available: boolean;
  cooldown_seconds: number;
  failures: number;
  successes: number;
  last_error: string;
}

export interface OutreachKeysStatus {
  configured: boolean;
  base_url: string;
  model: string;
  keys: OutreachKeyState[];
  expires_in_seconds: number;
}

export interface OutreachCampaign {
  id: string;
  name: string;
  goal: string;
  ideal_customer: string;
  offer: string;
  tone: string;
  message_format: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface OutreachLead {
  id: string;
  campaign_id: string;
  name: string;
  email: string;
  platform: string;
  channel_url: string;
  subscriber_count: number | null;
  recent_video_title: string;
  recent_video_url: string;
  niche: string;
  notes: string;
  fit_score: number | null;
  fit_reasons: string[];
  status: string;
  created_at: string;
  updated_at: string;
}

export interface OutreachDraft {
  id: string;
  lead_id: string;
  campaign_id: string;
  subject: string;
  body: string;
  model: string;
  provider: string;
  prompt_version: string;
  risk_flags: string[];
  confidence: number | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface OutreachOverview {
  counts: {
    campaigns: number;
    leads: number;
    drafts_pending: number;
    drafts_approved: number;
    feedback_sent: number;
    feedback_responses: number;
  };
  keys: OutreachKeysStatus;
  recent_leads: OutreachLead[];
  recent_drafts: OutreachDraft[];
}

export interface FeedbackRequestRow {
  id: string;
  email: string;
  status: string;
  score: number | null;
  comments: string;
  responses: Record<string, string>;
  context: Record<string, string | number>;
  sent_at: string | null;
  responded_at: string | null;
  created_at: string;
}

export const fetchOutreachOverview = () => request<OutreachOverview>("/api/v1/admin/outreach/overview");
export const fetchOutreachKeys = () => request<OutreachKeysStatus>("/api/v1/admin/outreach/keys");
export const saveOutreachKeys = (payload: { api_keys: string[]; base_url?: string; model?: string }) =>
  request<OutreachKeysStatus>("/api/v1/admin/outreach/keys", { method: "POST", body: JSON.stringify(payload) });
export const clearOutreachKeys = () =>
  request<{ ok: boolean }>("/api/v1/admin/outreach/keys", { method: "DELETE" });
export const testOutreachKeys = () =>
  request<{ ok: boolean; key: string; model: string }>("/api/v1/admin/outreach/keys/test", { method: "POST" });

export const fetchCampaigns = () => request<{ campaigns: OutreachCampaign[] }>("/api/v1/admin/outreach/campaigns");
export const createCampaign = (payload: Partial<OutreachCampaign> & { name: string }) =>
  request<{ campaign: OutreachCampaign }>("/api/v1/admin/outreach/campaigns", { method: "POST", body: JSON.stringify(payload) });
export const updateCampaign = (id: string, payload: Partial<OutreachCampaign>) =>
  request<{ campaign: OutreachCampaign }>(`/api/v1/admin/outreach/campaigns/${id}`, { method: "PATCH", body: JSON.stringify(payload) });

export const fetchLeads = (campaignId?: string) =>
  request<{ leads: OutreachLead[] }>(`/api/v1/admin/outreach/leads${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`);
export const importLeads = (campaign_id: string, rows: Array<Record<string, unknown>>) =>
  request<{ created: number; skipped: number }>("/api/v1/admin/outreach/leads/import", {
    method: "POST",
    body: JSON.stringify({ campaign_id, rows }),
  });
export const deleteLead = (id: string) =>
  request<void>(`/api/v1/admin/outreach/leads/${id}`, { method: "DELETE" });

export const fetchDrafts = (campaignId?: string, status?: string) => {
  const params = new URLSearchParams();
  if (campaignId) params.set("campaign_id", campaignId);
  if (status) params.set("status", status);
  return request<{ drafts: OutreachDraft[] }>(`/api/v1/admin/outreach/drafts${params.size ? `?${params}` : ""}`);
};
export const generateDrafts = (campaign_id: string, lead_ids: string[] = [], limit = 3) =>
  request<{ drafts: OutreachDraft[]; errors: Array<{ email: string; error: string }> }>(
    "/api/v1/admin/outreach/drafts/generate",
    { method: "POST", body: JSON.stringify({ campaign_id, lead_ids, limit }) },
  );
export const updateDraft = (id: string, payload: { subject?: string; body?: string; status?: string }) =>
  request<{ draft: OutreachDraft }>(`/api/v1/admin/outreach/drafts/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
export const exportDraftsUrl = (campaignId: string) =>
  apiPath(`/api/v1/admin/outreach/drafts/export.csv?status=approved&campaign_id=${encodeURIComponent(campaignId)}`);

export const sendFeedbackRequests = (payload: {
  user_ids?: string[];
  emails?: string[];
  all_users?: boolean;
  limit?: number;
  custom_note?: string;
  resend?: boolean;
}) =>
  request<{ sent: Array<{ email: string; backend: string }>; failed: Array<{ email: string; error: string }> }>(
    "/api/v1/admin/outreach/feedback/requests",
    { method: "POST", body: JSON.stringify(payload) },
  );
export const fetchFeedbackRequests = () =>
  request<{ requests: FeedbackRequestRow[] }>("/api/v1/admin/outreach/feedback/requests");

export async function fetchPublicFeedback(token: string): Promise<{
  email: string;
  name: string;
  status: string;
  score: number | null;
  submitted: boolean;
}> {
  const response = await fetch(apiPath(`/api/v1/feedback/request/${encodeURIComponent(token)}`), {
    credentials: "include",
    cache: "no-store",
  });
  if (!response.ok) {
    let message = "This feedback link is not valid.";
    try { message = (await response.json()).detail || message; } catch {}
    throw new OutreachApiError(message, response.status);
  }
  return response.json();
}

export async function submitPublicFeedback(token: string, payload: {
  score: number;
  what_broken: string;
  most_useful: string;
  improve: string;
  comments: string;
}): Promise<{ ok: boolean }> {
  const response = await fetch(apiPath(`/api/v1/feedback/request/${encodeURIComponent(token)}`), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    let message = "Could not submit feedback.";
    try { message = (await response.json()).detail || message; } catch {}
    throw new OutreachApiError(message, response.status);
  }
  return response.json();
}
