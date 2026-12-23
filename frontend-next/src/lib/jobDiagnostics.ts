import type { AdminOverview } from "./admin";

export type JobDiagnostic = NonNullable<AdminOverview["recent_jobs"][number]["diagnostics"]>[number];

const STAGE_LABELS: Record<string, string> = {
  selection: "selection",
  download: "download",
  translation: "translation",
  render: "render",
  qa: "QA",
  storage: "storage",
  dedupe: "dedupe",
};

const MAX_CHIPS = 3;

function stageLabel(stage: string) {
  return STAGE_LABELS[stage] ?? stage;
}

function slotLabel(slot: number) {
  // -1 is a job-wide code (for example a failed batch upload), not a slot.
  return slot < 0 ? "job" : `slot ${slot + 1}`;
}

export function diagnosticLabel(diagnostic: JobDiagnostic) {
  return `${slotLabel(diagnostic.slot)} · ${stageLabel(diagnostic.stage)} · ${diagnostic.reason}`;
}

export function diagnosticChips(diagnostics: JobDiagnostic[] | undefined, limit = MAX_CHIPS) {
  return (diagnostics ?? []).slice(0, Math.max(0, limit)).map((diagnostic, index) => ({
    key: `${diagnostic.slot}-${diagnostic.stage}-${diagnostic.reason}-${index}`,
    label: `${slotLabel(diagnostic.slot)} · ${stageLabel(diagnostic.stage)}`,
    reason: diagnostic.reason,
    title: diagnosticLabel(diagnostic),
  }));
}

export function hiddenDiagnosticCount(diagnostics: JobDiagnostic[] | undefined, limit = MAX_CHIPS) {
  const total = diagnostics?.length ?? 0;
  return total > limit ? total - limit : 0;
}
