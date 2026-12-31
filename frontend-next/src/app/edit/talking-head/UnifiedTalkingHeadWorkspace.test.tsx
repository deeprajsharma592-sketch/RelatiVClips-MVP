import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import UnifiedTalkingHeadWorkspace from "./UnifiedTalkingHeadWorkspace";
import TalkingHeadEntry from "./TalkingHeadEntry";
import type {
  UnifiedExportResult,
  UnifiedSessionState,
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
    approved_version_id: null,
    model_mode: "live_llm",
    model_used: "deepseek-v4.1-flash-1214",
    source_url: "/api/v1/edit/unified/sessions/ue_demo_001/source",
    locked_scene_ids: ["scene_1"],
    can_undo: true,
    can_redo: false,
    rendered_full_mp4: false,
    timeline: {
      version: "1.0",
      title: "Paper Boat Product Cut",
      width: 1080,
      height: 1920,
      fps: 30,
      duration: 9.3,
      surface_default: "dark",
      scenes: [
        {
          id: "scene_1",
          primitive: "split_overlay",
          start: 0.0,
          end: 4.5,
          surface: "dark",
          caption_text: "Paper Boat Zero has 75 mg caffeine",
          params: {
            card_title: "CAFFEINE",
            card_metric: "75 mg",
            caption_y: "lower_third",
          },
        },
        {
          id: "scene_2",
          primitive: "kinetic_typo",
          start: 4.5,
          end: 9.3,
          surface: "paper",
          caption_text: "Zero sugar energy",
          params: {
            lines: [{ text: "ZERO SUGAR", accent: true }],
          },
        },
      ],
    },
    story_plan: {
      core_message: "Highlight 75 mg caffeine while keeping the can visible.",
      desired_viewer_feeling: "curious",
    },
    source_map: null,
    alternate_takes: [
      {
        take_id: "alt_1",
        span_id: "span_1",
        source_id: "take_2",
        source_start: 1.0,
        source_end: 5.0,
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

describe("UnifiedTalkingHeadWorkspace & TalkingHeadEntry (Phase 5 Milestone 1)", () => {
  it("renders TalkingHeadEntry defaulting to the unified 'Just edit it' intake without silent fixture fallback", () => {
    const html = renderToStaticMarkup(<TalkingHeadEntry owner="owner-1" />);
    expect(html).toContain("Edit a talking-head video");
    expect(html).toContain("Just edit it");
    expect(html).toContain("Classic Studio");
  });

  it("displays honest live-planner-pending warning when DeepSeek key is unconfigured", () => {
    const html = renderToStaticMarkup(
      <UnifiedTalkingHeadWorkspace
        owner="owner-1"
        initialStatus={{
          planner_model: "deepseek-v4.1-flash-1214",
          live_planner_configured: false,
          silent_fixture_fallback: false,
          gateway_base_url: "https://models.jarvislabs.net/v1",
        }}
      />,
    );
    expect(html).toContain("Live DeepSeek planner is not configured yet.");
    expect(html).toContain("deepseek-v4.1-flash-1214");
    expect(html).toContain("never falls back silently to fake fixtures");
  });

  it("renders live browser preview with locked scene, card_over_speaker overlay, localized revision, undo, alternate take, and explicit parity readout", () => {
    const exportRes: UnifiedExportResult = {
      ok: true,
      export_id: "exp_v2_aaaa1111",
      download_url:
        "/api/v1/edit/unified/sessions/ue_demo_001/export/exp_v2_aaaa1111",
      exported_version_id: "v2",
      timeline_hash: "aaaa1111bbbb2222",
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
    expect(html).toContain("CAFFEINE");
    expect(html).toContain("75 mg");
    expect(html).toContain("1 locked");
    expect(html).toContain("Unlock scene scene_1");
    expect(html).toContain("Localized revision");
    expect(html).toContain("Remember this for future edits");
    expect(html).toContain("Undo");
    expect(html).toContain("Alternate intro take");
    expect(html).toContain("Export approved video");
    expect(html).toContain("Verified");
    expect(html).toContain("0.33 ms");
    expect(html).toContain("Download approved MP4");
  });
});
