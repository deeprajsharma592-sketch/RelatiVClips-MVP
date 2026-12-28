import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { loadFixture12s } from "./index";
import {
  applyLocalOperation,
  computeSceneHashes,
  createInitialRevisionState,
  getLatestRevision,
  translateScopedPrompt,
  undoLocalRevision,
} from "./revision-store";

describe("local revision store & D1/D3 operation vectors", () => {
  it("matches all 5 canonical cases.json operations vectors", () => {
    const cases = JSON.parse(
      readFileSync(
        path.resolve(process.cwd(), "..", "tests", "fixtures", "relativ-edit", "cases.json"),
        "utf8",
      ),
    );
    const { props } = loadFixture12s();
    let state = createInitialRevisionState(props.doc, "owner-1");

    for (const vec of cases.operations) {
      const outcome = applyLocalOperation(state, {
        operationId: vec.id,
        baseRevisionId: vec.base,
        actor: vec.actor,
        op: { kind: "simplify_to_speaker", targetId: vec.scene },
      });
      if (vec.expected === "revision-2") {
        expect(outcome.status).toBe("applied");
        expect(outcome.revision?.id).toBe("revision-2");
        state = outcome.state;
      } else {
        expect(outcome.status).toBe(vec.expected);
      }
    }
  });

  it("preserves hashes of unrelated scenes across scoped patches and supports undo", () => {
    const { props } = loadFixture12s();
    const initial = createInitialRevisionState(props.doc, "owner-1");
    const beforeHashes = computeSceneHashes(getLatestRevision(initial).document);

    const preview = translateScopedPrompt("make the second example calmer", props.doc);
    expect(preview.affectedSceneIds).toEqual(["list"]);
    expect(preview.affectedRangeFrames).toEqual([60, 180]);
    expect(preview.op).not.toBeNull();

    const patched = applyLocalOperation(initial, {
      operationId: "op-calm-list",
      baseRevisionId: initial.latestRevisionId,
      actor: "owner-1",
      op: preview.op!,
    });
    expect(patched.status).toBe("applied");
    const afterHashes = patched.revision!.sceneHashes;
    expect(afterHashes.intro).toBe(beforeHashes.intro);
    expect(afterHashes.proof).toBe(beforeHashes.proof);
    expect(afterHashes.return).toBe(beforeHashes.return);
    expect(afterHashes.list).not.toBe(beforeHashes.list);

    const undone = undoLocalRevision(patched.state, "op-undo-1");
    expect(undone.status).toBe("applied");
    expect(undone.revision?.id).toBe("revision-3");
    expect(undone.revision?.sceneHashes.list).toBe(beforeHashes.list);
  });

  it("deletes a middle phrase, drops deleted anchors, preserves locked neighbors, and recomputes frames", () => {
    const { props } = loadFixture12s();
    const initial = createInitialRevisionState(props.doc, "owner-1");
    // Delete 3.0s..4.0s (removes "Proof" anchor around 3.333s while keeping "Claim" @ 60 and shifting "Cut")
    const cut = applyLocalOperation(initial, {
      operationId: "op-del-mid",
      baseRevisionId: "revision-1",
      actor: "owner-1",
      op: { kind: "delete_phrase", targetId: "list", removeStartMs: 3000, removeEndMs: 4000 },
    });
    expect(cut.status).toBe("applied");
    const doc = cut.revision!.document;
    expect(doc.duration).toBeCloseTo(11.0, 2);
    const intro = doc.scenes?.find((s) => s.id === "intro");
    expect(intro?.locked).toBe(true);
    expect(intro?.frames).toEqual([0, 60]);
    const listGraphic = doc.graphics?.[0];
    expect(listGraphic?.anchors?.map((a) => a.text)).toEqual(["Claim", "Cut"]);
    // Cut moved from frame 150 (5.0s) down by 30 frames (1.0s) to frame 120
    expect(listGraphic?.anchors?.[1]?.frame).toBe(120);
  });
});
