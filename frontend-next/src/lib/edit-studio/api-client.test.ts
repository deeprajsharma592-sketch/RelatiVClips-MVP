import { afterEach, describe, expect, it, vi } from "vitest";
import {
  EditAccessDeniedError,
  EditRevisionConflictError,
  EditTargetLockedError,
  EditValidationFailedError,
  applyEditPatch,
  applyTasteRules,
  approveEditRun,
  cancelEditRun,
  commitEditRevision,
  createEditProject,
  deleteTasteRule,
  fetchTasteRules,
  getEditProject,
  getEditRun,
  ingestEditSidecar,
  listEditRevisions,
  recordEditCorrections,
  startEditRun,
  undoEditRevision,
} from "./api-client";
import { buildMeasurementSidecar, loadFixture12s } from "./index";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("edit-studio D1–D4 live API client", () => {
  it("routes all project/revision/patch/undo/sidecar calls through /api/proxy with credentials", async () => {
    const { props } = loadFixture12s();
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      expect(init?.credentials).toBe("include");
      if (url.endsWith("/projects") && init?.method === "POST") {
        return jsonResponse({ success: true, project: { id: "p1" }, revision: { id: "r1" } }, 201);
      }
      if (url.endsWith("/projects/p1")) {
        return jsonResponse({ success: true, project: { id: "p1" } });
      }
      if (url.includes("/projects/p1/revisions?limit=10")) {
        return jsonResponse({ success: true, project_id: "p1", revisions: [] });
      }
      if (url.endsWith("/projects/p1/revisions") && init?.method === "POST") {
        return jsonResponse({
          success: true,
          replayed: true,
          correction_count: 0,
          revision: { id: "r2" },
        }, 201);
      }
      if (url.endsWith("/projects/p1/patches")) {
        return jsonResponse({
          success: true,
          replayed: false,
          correction_count: 1,
          scene_hashes: { intro: "abc" },
          revision: { id: "r3" },
        }, 201);
      }
      if (url.endsWith("/projects/p1/undo")) {
        return jsonResponse({ success: true, replayed: false, revision: { id: "r4" } }, 201);
      }
      if (url.endsWith("/projects/p1/revisions/r4/sidecar")) {
        return jsonResponse({ success: true, verdict: "PASS", report: {}, revision: { id: "r4" } });
      }
      return jsonResponse({ error: "unexpected" }, 500);
    });
    vi.stubGlobal("fetch", fetchMock);

    await createEditProject({ clip_id: "c1", title: "Audition", document: props.doc });
    await getEditProject("p1");
    await listEditRevisions("p1", 10);
    const rev = await commitEditRevision("p1", {
      document: props.doc,
      base_revision_id: "r1",
      operation_id: "op1",
    });
    expect(rev.replayed).toBe(true);

    const patched = await applyEditPatch("p1", {
      op: { kind: "simplify_to_speaker", target_id: "list" },
      base_revision_id: "r2",
      operation_id: "op2",
    });
    expect(patched.scene_hashes.intro).toBe("abc");

    await undoEditRevision("p1", { base_revision_id: "r3", operation_id: "op3" });
    const sidecarRes = await ingestEditSidecar("p1", "r4", buildMeasurementSidecar(props));
    expect(sidecarRes.verdict).toBe("PASS");
    expect(fetchMock).toHaveBeenCalledTimes(7);
  });

  it("maps 409, 423, 422, and 403 responses to typed errors", async () => {
    const cases = [
      [409, { detail: "stale base revision" }, EditRevisionConflictError],
      [423, { detail: "Target 'intro' is locked" }, EditTargetLockedError],
      [422, { detail: { errors: ["bad caption"] } }, EditValidationFailedError],
      [403, { detail: "not owner" }, EditAccessDeniedError],
    ] as const;

    for (const [status, body, ErrClass] of cases) {
      vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(body, status)));
      await expect(
        applyEditPatch("p1", {
          op: { kind: "simplify_to_speaker", target_id: "intro" },
          base_revision_id: "r1",
          operation_id: "opx",
        }),
      ).rejects.toBeInstanceOf(ErrClass);
    }
  });

  it("covers run lifecycle (start, get, cancel, approve) and taste/correction endpoints", async () => {
    const { props } = loadFixture12s();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.endsWith("/edit/runs")) {
          return jsonResponse({ run_id: "edit_1", status: "running", event_url: "/e", snapshot_url: "/s", poll_url: "/p" }, 202);
        }
        if (url.endsWith("/edit/runs/edit_1/cancel")) {
          return jsonResponse({ success: true, run_id: "edit_1", status: "cancelled", charges: 0 });
        }
        if (url.endsWith("/edit/runs/edit_1/approve")) {
          const parsed = JSON.parse(String(init?.body || "{}"));
          expect(parsed.require_remotion).toBe(true);
          return jsonResponse({ job_id: "job_1", status: "queued" }, 202);
        }
        if (url.endsWith("/edit/runs/edit_1")) {
          return jsonResponse({ run_id: "edit_1", status: "done" });
        }
        if (url.endsWith("/edit/c1/corrections")) {
          return jsonResponse({ success: true, clip_id: "c1", count: 1, kinds: { caption_move: 1 } }, 201);
        }
        if (url.endsWith("/edit/taste/rules")) {
          return jsonResponse({ success: true, rules: [], count: 0 });
        }
        if (url.endsWith("/edit/taste/rules/apply")) {
          return jsonResponse({ success: true, document: props.doc, rule_count: 0 });
        }
        if (url.endsWith("/edit/taste/rules/rk1") && init?.method === "DELETE") {
          return jsonResponse({ success: true, removed: true });
        }
        return jsonResponse({ error: "unexpected" }, 500);
      }),
    );

    const run = await startEditRun({ clip_id: "c1", source_path: "a.mp4", end: 12 });
    expect(run.run_id).toBe("edit_1");
    await getEditRun("edit_1");
    const cancelled = await cancelEditRun("edit_1");
    expect(cancelled.charges).toBe(0);
    await approveEditRun("edit_1", { trigger: "approve", require_remotion: true });
    await recordEditCorrections("c1", { events: [{ kind: "caption_move" }] });
    await fetchTasteRules();
    await applyTasteRules(props.doc);
    const del = await deleteTasteRule("rk1");
    expect(del.removed).toBe(true);
  });
});
