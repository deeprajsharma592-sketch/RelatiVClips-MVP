import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import MetricCardPreview, {
  computeLiveMeterState,
  computeMetricDelta,
  computeScopedComparisonState,
  computeStackedAbPayoffState,
  contrastRatio,
  formatMetricValue,
  isMetricCardDiagramKind,
  resolveMetricPalette,
  validateMetricCardParams,
} from "./MetricCards";

const BASE_PROVENANCE = {
  evidence_kind: "illustrative",
  workload: "Example 30s 1080p clip (synthetic)",
  hardware: "Reference laptop CPU (synthetic)",
  preset: "1080x1920 30fps preview",
};

describe("MetricCards parity and honesty guards", () => {
  it("detects metric card kinds and rejects missing or placeholder benchmark metadata", () => {
    expect(isMetricCardDiagramKind("scoped_comparison")).toBe(true);
    expect(isMetricCardDiagramKind("LIVE_METER")).toBe(true);
    expect(isMetricCardDiagramKind("stacked_ab_payoff")).toBe(true);
    expect(isMetricCardDiagramKind("arc_flow")).toBe(false);

    const valid = {
      diagram_kind: "scoped_comparison",
      scope: "Export stage",
      ...BASE_PROVENANCE,
      rows: [
        {
          label: "Render time",
          baseline_value: 12,
          candidate_value: 8,
          unit: "s",
          better_direction: "lower",
        },
      ],
    };
    expect(validateMetricCardParams("scoped_comparison", valid, 4)).toEqual([]);

    for (const key of ["evidence_kind", "workload", "hardware", "preset"] as const) {
      const missing: Record<string, unknown> = { ...valid };
      delete missing[key];
      const errs = validateMetricCardParams("scoped_comparison", missing, 4);
      expect(errs.some((e) => e.includes(key))).toBe(true);

      // Fail-closed UI renders diagnostic error card instead of invented defaults.
      const html = renderToStaticMarkup(
        <MetricCardPreview rel={1.5} dur={4} params={missing} />,
      );
      expect(html).toContain('data-testid="metric-card-error"');
      expect(html).toContain("MISSING REQUIRED METRIC METADATA");
      expect(html).not.toContain("MEASURED");
      expect(html).not.toContain("ILLUSTRATIVE");
    }

    expect(
      validateMetricCardParams(
        "scoped_comparison",
        { ...valid, evidence_kind: "estimated" },
        4,
      ).length,
    ).toBeGreaterThan(0);
    expect(
      validateMetricCardParams(
        "scoped_comparison",
        { ...valid, workload: "TBD" },
        4,
      ).length,
    ).toBeGreaterThan(0);
  });

  it("matches Python number formatting and delta polarity exactly", () => {
    expect(formatMetricValue(null, "s")).toBe("N/A");
    expect(formatMetricValue(Number.NaN, "s")).toBe("N/A");
    expect(formatMetricValue(-0, "s")).toBe("0 s");
    expect(formatMetricValue(4.2, "s")).toBe("4.2 s");
    expect(formatMetricValue(75, "%")).toBe("75%");
    expect(formatMetricValue(0.07, "$")).toBe("$0.07");
    expect(formatMetricValue(1200, "ms")).toBe("1,200 ms");

    expect(
      computeMetricDelta(10, null, { unit: "s", betterDirection: "lower" }),
    ).toEqual({
      text: "Unmeasured",
      tone: "neutral",
      diff: null,
      pct: null,
      ratio: null,
    });
    expect(
      computeMetricDelta(10, 5, { unit: "s", betterDirection: "lower" }),
    ).toMatchObject({ text: "−5 s", tone: "improved" });
    expect(
      computeMetricDelta(10, 5, {
        unit: "s",
        betterDirection: "lower",
        deltaFormat: "ratio",
      }).text,
    ).toBe("2.00× faster");
    expect(
      computeMetricDelta(0.1, 0.05, {
        unit: "$",
        betterDirection: "lower",
        deltaFormat: "ratio",
      }).text,
    ).toBe("2.00× lower");
    expect(
      computeMetricDelta(80, 92, { unit: "%", betterDirection: "higher" }),
    ).toMatchObject({ text: "+12 pp", tone: "improved" });
    expect(
      computeMetricDelta(0, 5, {
        unit: "ms",
        betterDirection: "lower",
        deltaFormat: "percent",
      }).text,
    ).toBe("+5 ms");
  });

  it("maintains WCAG contrast across surfaces and bright accents", () => {
    const brightYellowPalette = {
      primary: "#113ABD",
      paper: "#F4EFDF",
      ink: "#161721",
      accent: "#FFDA68",
      dark: "#0C101C",
      light_text: "#F4EFDF",
      muted_text: "#C4CEE8",
    };
    for (const surface of ["primary", "paper", "dark"]) {
      const mp = resolveMetricPalette(surface, brightYellowPalette);
      expect(contrastRatio(mp.ink, mp.cardBg)).toBeGreaterThanOrEqual(7.0);
      expect(contrastRatio(mp.mutedInk, mp.cardBg)).toBeGreaterThanOrEqual(4.8);
      expect(contrastRatio(mp.accentText, mp.cardBg)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(mp.accentBar, mp.cardBg)).toBeGreaterThanOrEqual(3.0);
      expect(contrastRatio(mp.accentFg, mp.accentBar)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(mp.scopeFg, mp.scopeBg)).toBeGreaterThanOrEqual(4.8);
    }
  });

  it("renders scoped_comparison with provenance, unmeasured row, and Reels safe bounds", () => {
    const params = {
      diagram_kind: "scoped_comparison",
      scope: "Pipeline run",
      title: "Before vs after",
      baseline_label: "v1 baseline",
      candidate_label: "v2 candidate",
      source_note: "Synthetic demo",
      ...BASE_PROVENANCE,
      rows: [
        {
          label: "Plan stage",
          scope: "LLM only",
          baseline_value: 10,
          candidate_value: 7.5,
          unit: "s",
          better_direction: "lower",
        },
        {
          label: "Cold start",
          scope: "First run",
          baseline_value: 4.2,
          candidate_value: null,
          unit: "s",
          better_direction: "lower",
        },
      ],
    };

    const st = computeScopedComparisonState(2.5, 4, params);
    expect(st.frame.y0).toBeGreaterThanOrEqual(620);
    expect(st.frame.y1).toBeLessThanOrEqual(1560);
    expect(st.rows[1].candidateText).toBe("N/A");
    expect(st.rows[1].candidateFrac).toBeNull();

    const html = renderToStaticMarkup(
      <MetricCardPreview rel={2.5} dur={4} params={params} includeSurface />,
    );
    expect(html).toContain('data-testid="metric-card-scoped-comparison"');
    expect(html).toContain('data-testid="metric-card-evidence-badge"');
    expect(html).toContain("ILLUSTRATIVE");
    expect(html).toContain('data-testid="metric-card-provenance"');
    expect(html).toContain("WORKLOAD");
    expect(html).toContain("HARDWARE");
    expect(html).toContain("PRESET");
    expect(html).toContain("Unmeasured");
    expect(html).toContain("LLM only");
  });

  it("renders live_meter synced to clock with speed disclosure and checkpoints", () => {
    const params = {
      diagram_kind: "live_meter",
      scope: "Export stage",
      label: "Elapsed render time",
      start_value: 0,
      end_value: 4,
      unit: "s",
      meter_start_rel: 0.5,
      meter_end_rel: 2.5,
      playback_rate: 2,
      target_value: 3,
      target_label: "Target 3 s",
      checkpoints: [
        { value: 1, label: "Prep" },
        { value: 3, label: "Encode" },
      ],
      ...BASE_PROVENANCE,
      evidence_kind: "measured",
    };

    const mid = computeLiveMeterState(1.5, 4, params);
    expect(mid.currentValue).toBeCloseTo(2.0, 5);
    expect(mid.rateWarn).toBe(true);
    expect(mid.rateLabel).toBe("2× SPEED");
    expect(mid.checkpoints[0].reached).toBe(true);
    expect(mid.checkpoints[1].reached).toBe(false);

    const html = renderToStaticMarkup(
      <MetricCardPreview rel={1.5} dur={4} params={params} surface="dark" />,
    );
    expect(html).toContain('data-testid="metric-card-live-meter"');
    expect(html).toContain('data-testid="live-meter-value"');
    expect(html).toContain("2 s");
    expect(html).toContain("2× SPEED");
    expect(html).toContain("MEASURED");
    expect(html).toContain("Target 3 s");
  });

  it("renders stacked_ab_payoff qualitatively or enforces benchmark metadata when numeric", () => {
    const qual = {
      diagram_kind: "stacked_ab_payoff",
      scope: "Hook framing",
      panel_a: { label: "Raw cut", title: "Starts with dead air" },
      panel_b: { label: "Edited cut", title: "Opens on the payoff" },
      payoff_label: "Tighter opening",
    };
    expect(validateMetricCardParams("stacked_ab_payoff", qual, 4)).toEqual([]);
    const qualHtml = renderToStaticMarkup(
      <MetricCardPreview rel={2.0} dur={4} params={qual} />,
    );
    expect(qualHtml).toContain('data-testid="metric-card-stacked-ab"');
    expect(qualHtml).toContain('data-testid="stacked-ab-panel-a"');
    expect(qualHtml).toContain('data-testid="stacked-ab-panel-b"');
    expect(qualHtml).toContain("Tighter opening");

    const numMissing = {
      diagram_kind: "stacked_ab_payoff",
      scope: "Export stage",
      panel_a: { label: "Before", title: "Full render", value: 18, unit: "s" },
      panel_b: { label: "After", title: "Pickup splice", value: 6, unit: "s" },
      better_direction: "lower",
    };
    expect(
      validateMetricCardParams("stacked_ab_payoff", numMissing, 4).length,
    ).toBe(4);

    const numValid = { ...numMissing, ...BASE_PROVENANCE };
    const stLate = computeStackedAbPayoffState(2.0, 4, numValid);
    expect(stLate.payoffLabel).toBe("−12 s");
    expect(stLate.payoffTone).toBe("improved");
    expect(stLate.panelB.y0).toBeGreaterThanOrEqual(
      stLate.panelA.y0 + stLate.panelA.h + stLate.connector.h,
    );
    const numHtml = renderToStaticMarkup(
      <MetricCardPreview rel={2.0} dur={4} params={numValid} />,
    );
    expect(numHtml).toContain("−12 s");
    expect(numHtml).toContain("ILLUSTRATIVE");
    expect(numHtml).toContain('data-testid="metric-card-provenance"');
  });
});
