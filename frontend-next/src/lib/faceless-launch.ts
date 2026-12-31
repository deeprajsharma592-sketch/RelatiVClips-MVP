import { apiPath } from "./apiBase";
import { clipTaskUrl } from "./clip-launch";

export function facelessTaskUrl(id: string) {
  return clipTaskUrl(id) + "&workflow=faceless&clipCount=1";
}

export async function submitFaceless(brief: string, key: string) {
  const text = brief.trim();
  if (!text || text.length > 3200) throw new Error("Enter a topic or script up to 3,200 characters.");
  const response = await fetch(apiPath("/api/v1/faceless/jobs"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...(text.length <= 500 ? { topic: text } : { script: text }),
      idempotency_key: key,
    }),
    signal: AbortSignal.timeout(30000),
  });
  const data = await response.json().catch(() => null);
  const id = data?.task_id || data?.job_id;
  if (!response.ok || typeof id !== "string" || !id) {
    const detail = data?.detail?.message ?? data?.detail;
    throw new Error(response.status < 500 && typeof detail === "string" ? detail :
      "Couldn’t confirm your video request. Retry with the same text.");
  }
  return id;
}
