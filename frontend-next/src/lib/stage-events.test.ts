import { describe, expect, it } from "vitest";
import {
  canonicalStage,
  layersFromStages,
  mergeStageSample,
  parseStagePayload,
  transportLabel,
} from "./stage-events";
import { layersForStage } from "./edit-document";

describe("stage payload parsing", () => {
  it("accepts the named SSE event shape", () => {
    const parsed = parseStagePayload("layout_ready", JSON.stringify({ layout_segments: [] }), 100);
    expect(parsed).toEqual({ stage: "layout_ready", edit: { layout_segments: [] }, at: 100 });
  });

  it("accepts the generic message shape with an embedded stage", () => {
    const parsed = parseStagePayload(
      "message",
      JSON.stringify({ stage: "captions_ready", edit: { captions: [] }, at: "2026-12-01T00:00:00Z" }),
      100,
    );
    expect(parsed?.stage).toBe("captions_ready");
    expect(parsed?.edit).toEqual({ captions: [] });
    expect(parsed?.at).toBe(Date.parse("2026-12-01T00:00:00Z"));
  });

  it("drops unknown stage names instead of inventing progress", () => {
    expect(parseStagePayload("progress", JSON.stringify({ percent: 42 }), 1)).toBeNull();
    expect(parseStagePayload("message", JSON.stringify({ stage: "almost_done" }), 1)).toBeNull();
  });

  it("keeps one sample per stage and orders them by the contract", () => {
    let stages = mergeStageSample([], { name: "preview_ready", at: 3, source: "sse" });
    stages = mergeStageSample(stages, { name: "layout_ready", at: 1, source: "sse" });
    stages = mergeStageSample(stages, { name: "layout_ready", at: 9, source: "poll" });
    expect(stages.map((stage) => stage.name)).toEqual(["layout_ready", "preview_ready"]);
    expect(stages[0].at).toBe(1);
  });

  it("maps stage names onto the preview layers they unlock", () => {
    expect(layersForStage("layout_ready")).toEqual(["layout"]);
    expect(layersForStage("captions_ready")).toEqual(["captions"]);
    expect(layersForStage("fx_ready")).toEqual(["fx", "sfx"]);
    expect(layersForStage("matte_ready")).toEqual(["hero"]);
    expect(layersForStage("preview_ready")).toEqual(["layout", "captions", "hero", "fx", "sfx"]);
    expect(layersFromStages([
      { name: "layout_ready", at: 1, source: "sse" },
      { name: "captions_ready", at: 2, source: "sse" },
    ])).toEqual(["layout", "captions"]);
  });

  it("normalises backend step names without displaying anything else", () => {
    expect(canonicalStage("Layout Ready")).toBe("layout_ready");
    expect(canonicalStage("Downloading video")).toBeNull();
    expect(transportLabel("polling")).toBe("Polling (SSE unavailable)");
  });
});
