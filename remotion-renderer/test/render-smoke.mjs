// Opt-in integration check. Uses local Chromium, ffmpeg and synthetic fixtures only.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

const ffmpeg = (...args) => execFileSync("ffmpeg", ["-v", "error", ...args]);

function sha256(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

test("renders A-roll audio, alpha matte, SFX and a staged B-roll cutaway", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-render-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const broll = join(dir, "library_fixture.video");
  const matte = join(dir, "cutout.webm");
  const cue = join(dir, "cue.wav");
  const props = join(dir, "input.json");
  const output = join(dir, "final.mp4");
  const sidecar = join(dir, "final.measurements.json");

  ffmpeg("-f", "lavfi", "-i", "color=blue:s=270x480:r=10:d=1.2",
    "-f", "lavfi", "-i", "sine=frequency=350:duration=1.2",
    "-c:v", "libx264", "-c:a", "aac", source);
  ffmpeg("-f", "lavfi", "-i", "color=red:s=270x480:r=10:d=1.2",
    "-c:v", "libx264", "-f", "mp4", broll);
  ffmpeg("-f", "lavfi", "-i", "color=green@0:s=270x480:r=10:d=0.4,format=yuva420p," +
    "drawbox=x=0:y=0:w=50:h=100:color=green@1:t=fill:replace=1", "-c:v", "libvpx-vp9", matte);
  ffmpeg("-f", "lavfi", "-i", "sine=frequency=1200:duration=0.2", cue);
  writeFileSync(props, JSON.stringify({
    sourceSrc: source, sfxUrls: { cue }, matteUrls: { "cutout.webm": matte },
    brollUrls: { asset: broll },
    doc: {
      clip_id: "fixture", fps: 10, duration: 1.2, size: [1080, 1920],
      layout_segments: [{ type: "single_face", t0: 0, t1: 1.2, crops: [
        { track_id: 0, keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }] },
      ] }],
      sfx: [{ id: "cue", t: 0.5 }],
      hero_text: [{ t0: 0, t1: 0.4, word: "Hello", anim: "slam_scale" }],
      matte_ranges: [{ t0: 0, t1: 0.4, enabled: true, qc: { accepted: true },
        cutout_path: "cutout.webm", proxy_path: "/api/v1/edit/matte/fixture/proxy.webm" }],
      meta: { style_overrides: { broll_cutaways: [
        { src: "asset", t0: 0.4, t1: 1, muted: true, mode: "fullscreen" },
      ] } },
    },
  }));
  execFileSync(process.execPath, ["scripts/render.mjs", "--props", props, "--out", output, "--sidecar", sidecar],
    { timeout: 120000 });
  const { streams } = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_streams", "-of", "json", output]));
  const video = streams.find((s) => s.codec_name === "h264");
  assert.deepEqual([video.width, video.height, Number(video.nb_frames)], [1080, 1920, 12]);
  assert.ok(streams.some((s) => s.codec_name === "aac"));
  const evidence = JSON.parse(readFileSync(sidecar, "utf8"));
  assert.equal(evidence.schema_version, 1);
  assert.equal(evidence.frame_count, 12);
  assert.ok(evidence.document_hash.length === 64);
  const frames = ffmpeg("-i", output, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");
  const pixel = (i, x, y, channel) => frames[3 * (i * 54 * 96 + y * 54 + x) + channel];
  assert.ok(pixel(2, 2, 2, 1) > 90, "matte foreground");
  assert.ok(pixel(2, 39, 76, 2) > 200, "transparent matte over A-roll");
  assert.ok(pixel(7, 39, 76, 0) > 200, "cutaway");
  assert.ok(pixel(11, 39, 76, 2) > 200, "back to A-roll");
  const pcm = ffmpeg("-i", output, "-ac", "1", "-ar", "8000", "-f", "s16le", "-");
  function amplitude(start, hz) {
    let x = 0, y = 0;
    for (let i = 0; i < 800; i++) {
      const v = pcm.readInt16LE(2 * (start * 8000 + i));
      const phase = i * hz * Math.PI / 4000;
      x += v * Math.cos(phase);
      y += v * Math.sin(phase);
    }
    return Math.hypot(x, y) / 800;
  }
  assert.ok(amplitude(0.6, 350) > 100, "A-roll audio under cutaway");
  assert.ok(amplitude(0.55, 1200) > amplitude(0.2, 1200) + 100, "timed SFX");
});

test("gates bd_word_behind strictly on whole-span accepted matte and renders deterministically", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-backdrop-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const matte = join(dir, "cutout.webm");
  const propsFull = join(dir, "full.json");
  const propsPartial = join(dir, "partial.json");
  const outFullA = join(dir, "full-a.mp4");
  const outFullB = join(dir, "full-b.mp4");
  const outPartial = join(dir, "partial.mp4");

  ffmpeg("-f", "lavfi", "-i", "color=c=0x2a6fb0:s=270x480:r=10:d=1.2",
    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
    "-c:v", "libx264", "-c:a", "aac", source);
  // Green opaque box in upper-left representing the person cutout
  ffmpeg("-f", "lavfi", "-i", "color=green@0:s=270x480:r=10:d=1.2,format=yuva420p," +
    "drawbox=x=80:y=60:w=110:h=220:color=0x16a34a@1:t=fill:replace=1", "-c:v", "libvpx-vp9", matte);

  const baseDoc = {
    clip_id: "backdrop-gate",
    fps: 10,
    duration: 1.2,
    size: [1080, 1920],
    layout_segments: [{ type: "single_face", t0: 0, t1: 1.2, crops: [{ track_id: 0, keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }] }] }],
    graphics: [
      { id: "bd-1", spec_id: "bd_word_behind", kind: "backdrop", t0: 0, t1: 1.2, start_frame: 0, end_frame: 12, slots: { word: "FOCUS" } },
    ],
  };

  writeFileSync(propsFull, JSON.stringify({
    sourceSrc: source,
    matteUrls: { "cutout.webm": matte },
    doc: {
      ...baseDoc,
      matte_ranges: [{ t0: 0, t1: 1.2, enabled: true, cutout_path: "cutout.webm", qc: { accepted: true } }],
    },
  }));
  writeFileSync(propsPartial, JSON.stringify({
    sourceSrc: source,
    matteUrls: { "cutout.webm": matte },
    doc: {
      ...baseDoc,
      matte_ranges: [{ t0: 0, t1: 0.8, enabled: true, cutout_path: "cutout.webm", qc: { accepted: true } }],
    },
  }));

  execFileSync(process.execPath, ["scripts/render.mjs", "--props", propsFull, "--out", outFullA, "--concurrency", "1"], { timeout: 120000 });
  execFileSync(process.execPath, ["scripts/render.mjs", "--props", propsFull, "--out", outFullB, "--concurrency", "1"], { timeout: 120000 });
  execFileSync(process.execPath, ["scripts/render.mjs", "--props", propsPartial, "--out", outPartial, "--concurrency", "1"], { timeout: 120000 });

  const rawFullA = ffmpeg("-i", outFullA, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");
  const rawFullB = ffmpeg("-i", outFullB, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");
  const rawPartial = ffmpeg("-i", outPartial, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");

  // Deterministic re-render check
  assert.equal(sha256(rawFullA), sha256(rawFullB), "re-render frame bytes must match identically");

  const px = (buf, i, x, y, c) => buf[3 * (i * 54 * 96 + y * 54 + x) + c];
  // Full matte frame 6: corner (2, 2) must be near-ink backdrop (NOT blue A-roll), center person (27, 30) must be green cutout!
  assert.ok(px(rawFullA, 6, 2, 2, 2) < 60, "backdrop replaces background when matte covers full span");
  assert.ok(px(rawFullA, 6, 27, 30, 1) > 120, "person cutout composites above backdrop");
  // Partial matte frame 6: backdrop suppressed -> blue A-roll remains visible at (2, 2)
  assert.ok(px(rawPartial, 6, 2, 2, 2) > 140, "partial matte suppresses backdrop so blue A-roll stays");
});

test("hard-cuts B-roll cutaways opaquely on the exact first and last frame", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-hardcut-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const proof = join(dir, "proof.mp4");
  const propsFile = join(dir, "props.json");
  const out = join(dir, "out.mp4");

  ffmpeg("-f", "lavfi", "-i", "color=c=0x1e3a8a:s=270x480:r=10:d=1.2",
    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
    "-c:v", "libx264", "-c:a", "aac", source);
  ffmpeg("-f", "lavfi", "-i", "color=c=0xef4444:s=270x480:r=10:d=0.4",
    "-c:v", "libx264", proof);

  writeFileSync(propsFile, JSON.stringify({
    sourceSrc: source,
    brollUrls: { proof },
    doc: {
      clip_id: "hardcut-test",
      fps: 10,
      duration: 1.2,
      size: [1080, 1920],
      layout_segments: [{ type: "single_face", t0: 0, t1: 1.2, crops: [{ track_id: 0, keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }] }] }],
      meta: { style_overrides: { broll_cutaways: [{ id: "proof", src: "proof", t0: 0.4, t1: 0.8, mode: "fullscreen" }] } },
    },
  }));

  execFileSync(process.execPath, ["scripts/render.mjs", "--props", propsFile, "--out", out, "--concurrency", "1"], { timeout: 120000 });
  const raw = ffmpeg("-i", out, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");
  const px = (i, c) => raw[3 * (i * 54 * 96 + 48 * 54 + 27) + c];
  // Compare every channel to the fixture colors, allowing for H.264/YUV rounding.
  for (let frame = 0; frame < 12; frame++) {
    const expected = frame >= 4 && frame < 8 ? [0xef, 0x44, 0x44] : [0x1e, 0x3a, 0x8a];
    expected.forEach((value, channel) => {
      assert.ok(Math.abs(px(frame, channel) - value) <= 8,
        `unexpected cutaway color at frame ${frame}, channel ${channel}`);
    });
  }
});

test("Studio captions paint visible glyphs on the expected frames", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-caption-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const props = join(dir, "props.json");
  const output = join(dir, "caption.mp4");
  ffmpeg("-f", "lavfi", "-i", "color=black:s=360x640:r=10:d=1", "-c:v", "libx264", source);
  writeFileSync(props, JSON.stringify({
    sourceSrc: source,
    doc: {
      clip_id: "font-proof", fps: 10, duration: 1, size: [360, 640], style: "p1",
      layout_segments: [], fx: [], sfx: [], hero_text: [],
      captions: [{
        t0: 0.1, t1: 0.8, y_pct: 50, anim: "pop", emphasis: [],
        words: [{ w: "VISIBLE", t0: 0.1, t1: 0.8 }],
      }],
    },
  }));
  execFileSync(process.execPath, ["scripts/render.mjs", "--props", props, "--out", output,
    "--concurrency", "1"], { timeout: 120000 });
  const pixels = ffmpeg("-i", output, "-vf", "crop=360:120:0:260",
    "-f", "rawvideo", "-pix_fmt", "gray", "-");
  const lit = frame => pixels.subarray(frame * 43200, (frame + 1) * 43200)
    .filter(value => value > 110).length;
  assert.equal(pixels.length, 10 * 43200);
  assert.equal(lit(0), 0);
  assert.ok(lit(5) > 150, "caption has timing metadata but no readable glyphs");
  assert.equal(lit(9), 0);
});
