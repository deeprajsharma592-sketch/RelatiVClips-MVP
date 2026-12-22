import type { AdminOverview } from "./admin";

export function jobDelivery(job: Pick<AdminOverview["recent_jobs"][number],
  "status" | "attempts" | "clips_saved" | "clips_requested">) {
  const { status, clips_saved: saved, clips_requested: requested } = job;
  if (status !== "complete" || saved === undefined) {
    return { label: status === "processing" && job.attempts > 1 ? "retrying" : status, count: null };
  }
  const label = saved === 0 ? "no clips" : requested && saved < requested ? "partial" : "complete";
  const count = requested ? `${saved} of ${requested} saved` : `${saved} saved`;
  return { label, count };
}
