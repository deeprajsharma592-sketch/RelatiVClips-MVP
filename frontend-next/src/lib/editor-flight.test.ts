import { afterEach, describe, expect, it, vi } from "vitest";
import { clearRecording, readRecording, stageRecording } from "./editor-flight";

describe("dashboard recording handoff", () => {
  afterEach(() => { vi.useRealTimers(); });
  it("passes the recording and notes only to the matching navigation", () => {
    vi.useFakeTimers();
    const file = new File(["test"], "video.mp4");
    const id = stageRecording(file, "Cut pauses");
    expect(readRecording("other")).toBeNull();
    expect(readRecording(id)).toEqual({ id, file, brief: "Cut pauses" });
    clearRecording(id);
    expect(readRecording(id)).toBeNull();
  });
  it("keeps a text-only workflow brief in memory without a recording", () => {
    vi.useFakeTimers();
    const id = stageRecording(undefined, "The lighthouse keeper");
    expect(readRecording(id)).toEqual({ id, file: undefined, brief: "The lighthouse keeper" });
    clearRecording(id);
  });
  it("keeps the reference, source URL and cutaways together until review", () => {
    vi.useFakeTimers();
    const media = {url:"https://youtu.be/QGIY1frbVik", reference:new File(["ref"], "ref.mp4"), assets:[new File(["cut"],"cut.mp4")]};
    const id = stageRecording(undefined, "Match pacing", media);
    expect(readRecording(id)).toMatchObject(media);
    clearRecording(id);
  });
  it("expires unused recordings without clearing a newer selection", () => {
    vi.useFakeTimers();
    const file = new File(["test"], "video.mp4");
    stageRecording(file, "");
    vi.advanceTimersByTime(1000);
    const current = stageRecording(file, "");
    vi.advanceTimersByTime(29000);
    expect(readRecording(current)?.file).toBe(file);
    vi.advanceTimersByTime(1000);
    expect(readRecording(current)).toBeNull();
  });
});
