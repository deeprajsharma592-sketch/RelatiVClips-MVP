import { describe, expect, it } from "vitest";
import {
  buildLookComparisonSet,
  followPlayhead,
  loadFixture12s,
  visibleLooksForMode,
} from "./index";

describe("Looks comparison & single-audio-track invariant", () => {
  it("switches Original / Quiet / Illustrated without altering source, duration, fps, or words", () => {
    const { props } = loadFixture12s({ sourceSrc: "blob:local-recording" });
    const set = buildLookComparisonSet(props, "illustrated", false, false);

    for (const look of ["original", "quiet", "illustrated"] as const) {
      expect(set[look].sourceSrc).toBe("blob:local-recording");
      expect(set[look].doc.clip_id).toBe(props.doc.clip_id);
      expect(set[look].doc.duration).toBe(props.doc.duration);
      expect(set[look].doc.fps).toBe(props.doc.fps);
      expect(set[look].doc.captions).toEqual(props.doc.captions);
    }

    expect(set.original.studioLayers?.captions).toBe(false);
    expect(set.quiet.studioLayers?.captions).toBe(true);
    expect(set.quiet.studioLayers?.graphics).toBe(false);
    expect(set.illustrated.studioLayers?.graphics).toBe(true);
  });

  it("permits strictly one audible monitor across single, 2-up, and 3-up modes", () => {
    const { props } = loadFixture12s({ sourceSrc: "blob:demo" });

    for (const mode of ["single", "compare-2", "compare-3"] as const) {
      for (const activeLook of ["original", "quiet", "illustrated"] as const) {
        const set = buildLookComparisonSet(props, activeLook, false, false);
        const visible = visibleLooksForMode(mode, activeLook);
        const unmuted = visible.filter((id) => !set[id].muted);
        expect(unmuted).toEqual([activeLook]);
      }
    }

    const mutedSet = buildLookComparisonSet(props, "illustrated", true, false);
    const anyUnmuted = visibleLooksForMode("compare-3", "illustrated").some(
      (id) => !mutedSet[id].muted,
    );
    expect(anyUnmuted).toBe(false);
  });
});

it("collapses duplicate monitors while keeping the selected audio leader", async () => {
  const { distinctLooks } = await import("./looks");
  const {props} = loadFixture12s();
  const doc = { ...props.doc, style: "p3", graphics: [], hero_text: [], fx: [], sfx: [], meta: {} };
  const quiet = {...props, doc, brollCutaways: []};
  expect(distinctLooks(quiet, "quiet")).toEqual(["original", "quiet"]);
  expect(distinctLooks(quiet, "illustrated")).toEqual(["original", "illustrated"]);
  expect(distinctLooks({...quiet, doc: {...doc, captions: []}}, "original")).toEqual(["original"]);
  expect(distinctLooks(props, "illustrated")).toHaveLength(3);
});

it("resynchronizes a delayed monitor and handles looping without seeking the leader", () => {
  const seeks: number[] = [];
  const player = (at: number) => ({getFrame: () => at, seekFrame: (f: number) => seeks.push(f)});
  const refs = {original: player(118), quiet: player(119), illustrated: player(95)};
  followPlayhead(120, "original", ["original", "quiet", "illustrated"], refs);
  expect(seeks).toEqual([120]);
  followPlayhead(0, "quiet", ["original", "quiet"], refs);
  expect(seeks).toEqual([120, 0]);
});
