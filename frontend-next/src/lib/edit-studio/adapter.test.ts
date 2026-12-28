import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  CAPTION_BOTTOM_PX,
  CAPTION_SIDE_PX,
  CAPTION_TOP_PX,
  FIXTURE_12S_DOC,
  FIXTURE_12S_EXPECTED,
  buildMeasurementSidecar,
  loadFixture12s,
  matteCovering,
  platformSafeAreaRect,
  platformSafeZonePx,
  resolveSceneAtFrame,
} from "./index";

describe("edit-studio synced adapter & safe-zone parity", () => {
  it("loads Deepraj 12s fixture with 360 frames, [60, 100, 150] anchors, and speaker fallback", () => {
    const { props, fallbacks, meta } = loadFixture12s();
    expect(meta.frameCount).toBe(360);
    expect(meta.fps).toBe(30);
    expect(props.doc.graphics?.[0]?.anchors?.map((a) => a.frame)).toEqual([60, 100, 150]);
    expect(resolveSceneAtFrame(meta.scenes, 59)?.id).toBe("intro");
    expect(resolveSceneAtFrame(meta.scenes, 60)?.id).toBe("list");
    expect(resolveSceneAtFrame(meta.scenes, 180)?.id).toBe("proof");
    expect(resolveSceneAtFrame(meta.scenes, 270)?.id).toBe("return");
    expect(fallbacks).toEqual([
      { id: "proof", reason: "missing_asset_fallback_speaker", frames: [180, 270] },
    ]);
  });

  it("uses 6%/6%/22% platform safe zone (422px bottom inset on 1920h)", () => {
    const zone = platformSafeZonePx(1080, 1920);
    expect(CAPTION_TOP_PX).toBe(115);
    expect(CAPTION_SIDE_PX).toBe(65);
    expect(CAPTION_BOTTOM_PX).toBe(422);
    expect(zone.bottom).toBe(1498);

    const rect = platformSafeAreaRect(1080, 1920);
    expect(rect.y + rect.h).toBeCloseTo(1498 / 1920, 5);
  });

  it("enforces whole-span accepted matte coverage", () => {
    const doc = {
      ...FIXTURE_12S_DOC,
      matte_ranges: [
        { t0: 2, t1: 6, enabled: true, cutout_path: "c.webm", qc: { accepted: true } },
      ],
    };
    expect(matteCovering(doc, 2, 6)).not.toBeNull();
    expect(matteCovering(doc, 1.5, 6)).toBeNull();
    expect(matteCovering(doc, 2, 6.5)).toBeNull();
  });

  it("matches canonical tests/fixtures/relativ-edit/{edit,expected}.json", () => {
    const fixtureDir = path.resolve(process.cwd(), "..", "tests", "fixtures", "relativ-edit");
    const canonicalDoc = JSON.parse(readFileSync(path.join(fixtureDir, "edit.json"), "utf8"));
    const canonicalExpected = JSON.parse(readFileSync(path.join(fixtureDir, "expected.json"), "utf8"));
    expect(FIXTURE_12S_DOC).toEqual(canonicalDoc);
    expect(FIXTURE_12S_EXPECTED).toEqual(canonicalExpected);
  });

  it("emits deterministic measurement sidecar with all overlays inside safe area", () => {
    const { props } = loadFixture12s();
    const s1 = buildMeasurementSidecar(props);
    const s2 = buildMeasurementSidecar(props);
    expect(s1).toEqual(s2);
    expect(s1.document_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(s1.overlay_boxes["list-1"]).toBeDefined();
    expect(s1.overlay_boxes["captions[0]"]).toBeDefined();
    for (const box of Object.values(s1.overlay_boxes)) {
      const [x, y, w, h] = box;
      expect(x).toBeGreaterThanOrEqual(s1.safe_area.x - 1e-4);
      expect(y).toBeGreaterThanOrEqual(s1.safe_area.y - 1e-4);
      expect(x + w).toBeLessThanOrEqual(s1.safe_area.x + s1.safe_area.w + 1e-4);
      expect(y + h).toBeLessThanOrEqual(s1.safe_area.y + s1.safe_area.h + 1e-4);
    }
  });
});
