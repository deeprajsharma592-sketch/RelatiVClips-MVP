import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import UnifiedTalkingHeadWorkspace, {
  findSpanAtCutTime,
  mapCutTimeToSourceTime,
} from "./UnifiedTalkingHeadWorkspace";
import TalkingHeadEntry from "./TalkingHeadEntry";
import type {
  UnifiedExportResult,
  UnifiedSessionState,
  UnifiedSourceSpan,
} from "@/lib/unified-edit-api";

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/components/BrandLogo", () => ({
  default: () => <span>RelatiV</span>,
}));

vi.mock("../studio/Studio", () => ({
  default: () => <div>Legacy Studio</div>,
}));

function sampleSession(
  overrides: Partial<UnifiedSessionState> = {},
): UnifiedSessionState {
  return {
    session_id: "ue_demo_001",
    version_id: "v2",
    timeline_hash: "aaaa1111bbbb2222",
    source_map_hash: "deadbeef1234",
    approved_version_id: null,
    model_mode: "live_deepseek",
    model_used: "deepseek-v4.1-flash-1214",
    source_url: "/api/v1/edit/unified/sessions/ue_demo_001/media/med_1",
    media_urls: {
      med_1: "/api/v1/edit/unified/sessions/ue_demo_001/media/med_1",
      med_2: "/api/v1/edit/unified/sessions/ue_demo_001/media/med_2",
    },
    locked_scene_ids: ["scene_1"],
    can_undo: true,
    can_redo: false,
    rendered_full_mp4: false,
    semantic_vision: {
      available: true,
      status: "live_vlm",
      model: "qwen3-vl:4b",
    },
    timeline: {
      version: "1.0",
      title: "Paper Boat Product Cut",
      width: 1080,
      height: 1920,
      fps: 30,
      duration: 9.3,
      surface_default: "dark",
      camera_tracks: [
        {
          start: 0.0,
          end: 9.3,
          crop_x: 0.42,
          crop_y: 0.5,
          flip_x: false,
          motion: "push_in",
          zoom_amount: 0.04,
          fit_mode: "fit_width",
          caption_y: 0.72,
        },
      ],
      captions: [
        {
          start: 0.0,
          end: 4.5,
          lead: "Paper Boat Zero",
          hero: "75 mg",
        },
      ],
      scenes: [
        {
          id: "scene_1",
          primitive: "split_overlay",
          start: 0.0,
          end: 4.5,
          surface: "dark",
          params: {
            kicker: "CAFFEINE",
            hero: "75 mg",
          },
        },
        {
          id: "scene_2",
          primitive: "kinetic_typo",
          start: 4.5,
          end: 9.3,
          surface: "paper",
          params: {
            kicker: "ENERGY",
            hero: "ZERO SUGAR",
          },
        },
      ],
    },
    story_plan: {
      core_message: "Highlight 75 mg caffeine while keeping the can visible.",
      desired_viewer_feeling: "curious",
    },
    source_map: {
      cut_duration: 9.3,
      spans: [
        {
          span_id: "span_1",
          source_id: "med_1",
          source_start: 1.2,
          source_end: 5.7,
          cut_start: 0.0,
          cut_end: 4.5,
          media_url: "/api/v1/edit/unified/sessions/ue_demo_001/media/med_1",
        },
        {
          span_id: "span_2",
          source_id: "med_2",
          source_start: 0.5,
          source_end: 5.3,
          cut_start: 4.5,
          cut_end: 9.3,
          media_url: "/api/v1/edit/unified/sessions/ue_demo_001/media/med_2",
        },
      ],
    },
    alternate_takes: [
      {
        take_id: "alt_1",
        span_id: "span_1",
        source_id: "med_2",
        source_start: 0.5,
        source_end: 5.3,
        duration: 4.8,
        text: "Alternate intro take",
      },
    ],
    history: [
      {
        version_id: "v1",
        timeline_hash: "0000111122223333",
        reason: "initial_plan",
      },
      {
        version_id: "v2",
        timeline_hash: "aaaa1111bbbb2222",
        reason: "conversational_revision",
        is_current: true,
      },
    ],
    qa_report: {
      passed: true,
      error_count: 0,
      warning_count: 0,
      checks: [],
    },
    cost_ledger: {
      actual_spend_usd: 0,
      commercial_cost_usd: 0.002,
      unknown_items: [],
    },
    ...overrides,
  };
}

describe("UnifiedTalkingHeadWorkspace & TalkingHeadEntry (Phase 5 Milestone 1 + 2)", () => {
  it("fits a mixed-case kinetic kicker at its exported vertical position", () => {
    const session = sampleSession();
    session.timeline.scenes[0] = {
      ...session.timeline.scenes[0],
      primitive: "kinetic_typo",
      params: { kicker: "Paper Boat Zero Dark Roast", kicker_y_norm: 0.3, hero: "75 mg" },
    };
    const html = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace owner="owner-1" initialSession={session} />,
    );
    expect(html).toMatch(/top:30%[^>]*text-transform:none[^>]*><span[^>]*><span>Paper Boat Zero Dark Roast/);
  });

  it("maps cut timestamps accurately across multi-take source spans", () => {
    const spans: UnifiedSourceSpan[] = [
      {
        span_id: "span_1",
        source_id: "med_1",
        source_start: 1.5,
        source_end: 4.5,
        cut_start: 0.0,
        cut_end: 3.0,
      },
      {
        span_id: "span_2",
        source_id: "med_2",
        source_start: 0.8,
        source_end: 5.8,
        cut_start: 3.0,
        cut_end: 8.0,
      },
    ];
    const sp1 = findSpanAtCutTime(spans, 1.0);
    expect(sp1?.source_id).toBe("med_1");
    expect(mapCutTimeToSourceTime(sp1, 1.0)).toBeCloseTo(2.5, 3);

    const sp2 = findSpanAtCutTime(spans, 4.2);
    expect(sp2?.source_id).toBe("med_2");
    expect(mapCutTimeToSourceTime(sp2, 4.2)).toBeCloseTo(2.0, 3);
  });

  it("renders TalkingHeadEntry defaulting to raw-upload 'Just edit it' with no manual transcript required", () => {
    const html = renderToStaticMarkup(<TalkingHeadEntry owner="owner-1" />);
    expect(html).toContain("Edit a talking-head video");
    expect(html).toContain("Just edit it");
    expect(html).toContain("Choose video(s)");
    expect(html).toContain("Classic Studio");
  });

  it("keeps <video> mounted for continuous narration audio even during full-screen kinetic_typo cards", () => {
    const cardFirstSession = sampleSession({
      timeline: {
        ...sampleSession().timeline,
        scenes: [
          {
            id: "scene_card",
            primitive: "kinetic_typo",
            start: 0.0,
            end: 9.3,
            surface: "paper",
            params: { kicker: "HOOK", hero: "Continuous Audio" },
          },
        ],
      },
    });
    const html = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace
        owner="owner-1"
        initialSession={cardFirstSession}
      />,
    );
    expect(html).toContain('data-audio-continuous="true"');
    expect(html).toContain('aria-label="Show original footage"');
    expect(html).toContain('data-view="edit"');
    expect(html.match(/<video /g)).toHaveLength(Object.keys(cardFirstSession.media_urls ?? {}).length);
    expect(html).toContain("Continuous Audio");
  });

  it("renders live browser preview with editorial captions, VLM status, locked scene, alternate take, and separated parity readout", () => {
    const exportRes: UnifiedExportResult = {
      ok: true,
      export_id: "exp_v2_aaaa1111",
      download_url:
        "/api/v1/edit/unified/sessions/ue_demo_001/export/exp_v2_aaaa1111",
      contact_sheet_url:
        "/api/v1/edit/unified/sessions/ue_demo_001/export/exp_v2_aaaa1111/sheet",
      exported_version_id: "v2",
      timeline_hash: "aaaa1111bbbb2222",
      source_map_hash: "deadbeef1234",
      parity_check: {
        approved_version_match: true,
        approved_hash_match: true,
        scene_count: 2,
        expected_duration_sec: 9.3,
        rendered_duration_sec: 9.3,
        duration_match: true,
        resolution_match: true,
        av_sync_delta_ms: 0.33,
        av_sync_ok: true,
        font_manifest_locked: true,
        parity_passed: true,
      },
      qa_report: {
        passed: true,
        error_count: 0,
        warning_count: 0,
        checks: [],
      },
      cost_ledger: {
        actual_spend_usd: 0,
        commercial_cost_usd: 0.004,
      },
      font_manifest: { "Inter-Bold.ttf": "9bbf527de5c8" },
    };

    const html = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace
        owner="owner-1"
        initialStatus={{
          planner_model: "deepseek-v4.1-flash-1214",
          live_planner_configured: true,
          silent_fixture_fallback: false,
          gateway_base_url: "https://models.jarvislabs.net/v1",
        }}
        initialSession={sampleSession()}
        initialExportResult={exportRes}
      />,
    );

    expect(html).toContain("Paper Boat Product Cut");
    expect(html).toContain("Paper Boat Zero");
    expect(html).toContain("VLM · live_vlm");
    expect(html).toContain("CAFFEINE");
    expect(html).toContain("75 mg");
    expect(html).toContain("1 locked");
    expect(html).toContain("Unlock scene scene_1");
    expect(html).toContain("Alternate intro take");
    expect(html).toContain("Metadata parity");
    expect(html).toContain("Verified");
    expect(html).toContain("0.33 ms");
    expect(html).toContain("Download approved MP4");
  });

  it("renders concept_diagram counter, step_cards, and comparison overlays using compositor-parity math", () => {
    const counterSession = sampleSession({
      timeline: {
        ...sampleSession().timeline,
        scenes: [
          {
            id: "scene_counter",
            primitive: "concept_diagram",
            start: 0,
            end: 2.0,
            surface: "dark",
            params: {
              diagram_kind: "counter",
              kicker: "CAFFEINE",
              hero: "Real kick",
              start_value: 1000,
              end_value: 2500,
              prefix: "$",
              suffix: " saved",
              label: "Annual value",
            },
          },
        ],
      },
    });
    const counterHtml = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace owner="owner-1" initialSession={counterSession} />,
    );
    expect(counterHtml).toContain('data-testid="preview-counter-value"');
    expect(counterHtml).toContain("$1,000 saved");
    expect(counterHtml).toContain("Annual value");

    const stepSession = sampleSession({
      timeline: {
        ...sampleSession().timeline,
        scenes: [
          {
            id: "scene_steps",
            primitive: "concept_diagram",
            start: 0,
            end: 2.0,
            surface: "primary",
            params: {
              diagram_kind: "step_cards",
              nodes: ["Hook", "Proof", "Payoff"],
            },
          },
        ],
      },
    });
    const stepHtml = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace owner="owner-1" initialSession={stepSession} />,
    );
    expect(stepHtml).toContain('data-testid="preview-step-cards"');
    expect(stepHtml).toContain("01");
    expect(stepHtml).toContain("Hook");
  });
});
