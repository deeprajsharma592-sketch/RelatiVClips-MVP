import { expect, it } from "vitest";
import { diagnosticChips, diagnosticLabel, hiddenDiagnosticCount } from "./jobDiagnostics";

const diagnostics = [
  { slot: 1, stage: "render", reason: "NO_VISUAL_MOMENTS" },
  { slot: -1, stage: "storage", reason: "PUBLISH_FAILED" },
];

it("labels slot, stage and reason without exposing free text", () => {
  expect(diagnosticLabel(diagnostics[0])).toBe("slot 2 · render · NO_VISUAL_MOMENTS");
  expect(diagnosticLabel(diagnostics[1])).toBe("job · storage · PUBLISH_FAILED");
});

it("caps the chips an operator sees and counts the rest", () => {
  const chips = diagnosticChips([
    ...diagnostics,
    { slot: 0, stage: "download", reason: "MEDIA_MISSING" },
    { slot: 2, stage: "qa", reason: "QC_FAILED" },
  ]);
  expect(chips.map((chip) => chip.reason)).toEqual(["NO_VISUAL_MOMENTS", "PUBLISH_FAILED", "MEDIA_MISSING"]);
  expect(chips[2].label).toBe("slot 1 · download");
  expect(hiddenDiagnosticCount([
    ...diagnostics,
    { slot: 0, stage: "download", reason: "MEDIA_MISSING" },
    { slot: 2, stage: "qa", reason: "QC_FAILED" },
  ])).toBe(1);
});

it("tolerates missing and empty diagnostics", () => {
  expect(diagnosticChips(undefined)).toEqual([]);
  expect(hiddenDiagnosticCount(undefined)).toBe(0);
  expect(diagnosticChips([], 3)).toEqual([]);
});
