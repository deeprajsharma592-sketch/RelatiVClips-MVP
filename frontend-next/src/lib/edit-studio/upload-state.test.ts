import { describe, expect, it } from "vitest";
import {
  INITIAL_UPLOAD_STATE,
  editUploadReducer,
  isAcceptedVideoFile,
} from "./upload-state";

describe("edit upload state machine", () => {
  const fakeFile = { name: "talk.mp4", type: "video/mp4" } as File;

  it("progresses through upload, processing, ready, cancel, retry, and degraded A-roll", () => {
    let state = editUploadReducer(INITIAL_UPLOAD_STATE, {
      type: "SELECT_FILE",
      file: fakeFile,
      objectUrl: "blob:talk",
    });
    expect(state.stage).toBe("uploading");
    expect(state.file).toBe(fakeFile);

    state = editUploadReducer(state, { type: "UPLOAD_PROGRESS", progress: 47 });
    expect(state.progress).toBe(47);

    state = editUploadReducer(state, { type: "CANCEL" });
    expect(state.stage).toBe("cancelled");
    expect(state.file).toBe(fakeFile);

    state = editUploadReducer(state, { type: "RETRY" });
    expect(state.stage).toBe("uploading");
    expect(state.attempt).toBe(2);

    state = editUploadReducer(state, { type: "UPLOAD_PROGRESS", progress: 100 });
    state = editUploadReducer(state, { type: "START_PROCESSING" });
    expect(state.stage).toBe("processing");

    state = editUploadReducer(state, {
      type: "MARK_DEGRADED",
      reason: "Direction unavailable — showing clean A-roll cut.",
    });
    expect(state.stage).toBe("degraded");
    expect(state.degradedReason).toContain("A-roll");
    expect(state.objectUrl).toBe("blob:talk");
  });

  it("accepts video mime types and known extensions only", () => {
    expect(isAcceptedVideoFile({ name: "a.mp4", type: "video/mp4" })).toBe(true);
    expect(isAcceptedVideoFile({ name: "b.mov", type: "" })).toBe(true);
    expect(isAcceptedVideoFile({ name: "notes.pdf", type: "application/pdf" })).toBe(false);
  });
});
