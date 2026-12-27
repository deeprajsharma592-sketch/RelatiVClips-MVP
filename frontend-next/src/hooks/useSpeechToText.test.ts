import { expect, it } from "vitest";
import { createTranscript } from "./useSpeechToText";

const phrase = (transcript: string, isFinal = true) => ({
  0: { transcript }, length: 1, isFinal,
});

it("appends batched phrases once and replaces provisional words", () => {
  const session = createTranscript();
  const first = [phrase("cut"), phrase("here")];
  expect(session.update([...first, phrase("an", false)])).toEqual({
    final: "cut here", pending: "an",
  });
  expect(session.update([...first, phrase("and zoom")]).final).toBe("and zoom");
  expect(session.finish()).toBe("");
});

it("keeps the latest unfinished phrase once when dictation ends", () => {
  const session = createTranscript();
  session.update([phrase("fast", false)]);
  session.update([phrase("faster cuts", false)]);
  expect(session.finish()).toBe("faster cuts");
  expect(session.finish()).toBe("");
});
