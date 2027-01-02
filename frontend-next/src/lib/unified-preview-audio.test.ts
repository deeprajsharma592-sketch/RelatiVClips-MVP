import { afterEach, expect, it, vi } from "vitest";
import { PreviewAudio } from "./unified-preview-audio";

afterEach(() => vi.unstubAllGlobals());

function setup() {
  const connect = vi.fn();
  const close = vi.fn(async () => {});
  const source = vi.fn(() => ({ connect }));
  const resume = vi.fn(async () => {});
  const context = { state: "running", destination: {}, close, resume, createMediaElementSource: source };
  const create = vi.fn(function () { return context; });
  vi.stubGlobal("AudioContext", create);
  vi.stubGlobal("location", new URL("https://editor.test/"));
  const videos = ["/a", "/b", "/c"].map(src => ({ src } as HTMLVideoElement));
  return { audio: new PreviewAudio(), videos, create, context, close, source, connect };
}

it("shares one output across cuts, replay and restored sources", () => {
  const { audio, videos, create, source, connect, close } = setup();
  audio.play(videos.slice(0, 2));
  audio.play(videos.slice(0, 2));
  audio.play(videos.slice(1));
  expect(create).toHaveBeenCalledTimes(1);
  expect(source.mock.calls).toHaveLength(3);
  expect(connect).toHaveBeenCalledTimes(3);
  audio.dispose();
  audio.dispose();
  expect(close).toHaveBeenCalledTimes(1);
});

it("keeps single takes, external media and unsupported browsers on native audio", () => {
  const { audio, videos, create } = setup();
  audio.play([videos[0]]);
  audio.play([videos[0], { src: "https://other.test/b" } as HTMLVideoElement]);
  expect(create).not.toHaveBeenCalled();
  vi.stubGlobal("AudioContext", undefined);
  expect(() => audio.play(videos)).not.toThrow();
});

it("never attaches media after a suspended session has been discarded", async () => {
  const { audio, videos, context, source } = setup();
  context.state = "suspended";
  audio.play(videos);
  expect(context.resume).toHaveBeenCalledOnce();
  audio.dispose();
  context.state = "running";
  await Promise.resolve();
  expect(source).not.toHaveBeenCalled();
});
