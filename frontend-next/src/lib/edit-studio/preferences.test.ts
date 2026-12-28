import { describe, expect, it } from "vitest";
import { loadFixture12s } from "./index";
import {
  applyDensityLevel,
  applyLookSnapshotToProps,
  buildLookSnapshot,
  isValidHexAccent,
} from "./preferences";

describe("edit-studio wave 4 saved Look reuse and density pruning", () => {
  it("builds strictly content-free Look snapshots without copying words, figures, or paths", () => {
    const { props } = loadFixture12s();
    const docWithSecret = {
      ...props.doc,
      clip_id: "private_upload_99",
      source: { path: "/Users/alice/secret.mp4", sha256: "f".repeat(64) },
      captions: [
        {
          t0: 0,
          t1: 2,
          anim: "pop" as const,
          emphasis: [],
          y_pct: 72,
          words: [{ w: "42%", t0: 0, t1: 1 }],
        },
      ],
    };

    const snap = buildLookSnapshot(
      { ...props, doc: docWithSecret },
      {
        name: "Calm Cobalt",
        lookId: "quiet",
        density: "balanced",
        brandAccent: "#1d6b52",
        sfxVolume: 0.35,
        sfxMuted: false,
        lowMotionExport: true,
      },
    );

    const serialized = JSON.stringify(snap);
    expect(serialized).not.toContain("42%");
    expect(serialized).not.toContain("secret.mp4");
    expect(serialized).not.toContain("private_upload_99");
    expect(snap.brandAccent).toBe("#1D6B52");
    expect(snap.sfxVolume).toBe(0.35);
    expect(snap.lowMotionExport).toBe(true);

    // Apply onto fresh document without overwriting its spoken words
    const target = {
      ...props,
      doc: {
        ...props.doc,
        clip_id: "second_upload",
        captions: [
          {
            t0: 0,
            t1: 2,
            anim: "pop" as const,
            emphasis: [],
            words: [{ w: "fresh", t0: 0, t1: 1 }],
          },
        ],
      },
    };
    const applied = applyLookSnapshotToProps(target, snap);
    expect(applied.brandAccent).toBe("#1D6B52");
    expect(applied.lowMotionExport).toBe(true);
    expect(applied.sfxVolume).toBe(0.35);
    expect(applied.props.doc.captions?.[0]?.words[0]?.w).toBe("fresh");
    expect(applied.props.doc.captions?.[0]?.y_pct).toBe(72);
  });

  it("drops lowest-priority unlocked graphics first under minimal/balanced density while preserving locks", () => {
    const { props } = loadFixture12s();
    const doc: typeof props.doc = {
      ...props.doc,
      graphics: [
        {
          id: "g-locked",
          spec_id: "gfx_list_reveal",
          kind: "overlay" as const,
          t0: 2,
          t1: 6,
          slots: { item_1: "Claim" },
          locked: true,
          density_priority: 3,
          enabled: true,
        },
        {
          id: "g-low",
          spec_id: "gfx_progress_bar",
          kind: "overlay" as const,
          t0: 0,
          t1: 12,
          slots: {},
          density_priority: 2,
          enabled: true,
        },
        {
          id: "g-mid",
          spec_id: "gfx_kinetic_stat",
          kind: "overlay" as const,
          t0: 6,
          t1: 9,
          slots: { value: "92%" },
          density_priority: 1,
          enabled: true,
        },
      ],
    };

    const minimal = applyDensityLevel(doc, "minimal");
    expect(minimal.graphics?.find((g) => g.id === "g-locked")?.enabled).toBe(true);
    expect(minimal.graphics?.find((g) => g.id === "g-mid")?.enabled).toBe(false);
    expect(minimal.graphics?.find((g) => g.id === "g-low")?.enabled).toBe(false);

    const balanced = applyDensityLevel(doc, "balanced");
    expect(balanced.graphics?.find((g) => g.id === "g-locked")?.enabled).toBe(true);
    expect(balanced.graphics?.find((g) => g.id === "g-mid")?.enabled).toBe(true);
    expect(balanced.graphics?.find((g) => g.id === "g-low")?.enabled).toBe(false);

    expect(isValidHexAccent("#2546D8")).toBe(true);
    expect(isValidHexAccent("blue")).toBe(false);
  });
});
