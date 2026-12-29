// Opt-in integration check. Uses local Chromium, ffmpeg and synthetic fixtures only.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

const ffmpeg = (...args) => execFileSync("ffmpeg", ["-v", "error", ...args]);

test("renders A-roll audio, alpha matte, SFX and a staged B-roll cutaway", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-render-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const broll = join(dir, "library_fixture.video");
  const matte = join(dir, "cutout.webm");
  const cue = join(dir, "cue.wav");
  const props = join(dir, "input.json");
  const output = join(dir, "final.mp4");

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
  execFileSync(process.execPath, ["scripts/render.mjs", "--props", props, "--out", output],
    { timeout: 120000 });
  const { streams } = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_streams", "-of", "json", output]));
  const video = streams.find((s) => s.codec_name === "h264");
  assert.deepEqual([video.width, video.height, Number(video.nb_frames)], [1080, 1920, 12]);
  assert.ok(streams.some((s) => s.codec_name === "aac"));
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

test("renders all four skill plans with source audio at reduced portrait resolution", (context) => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-skills-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "source.mp4");
  const broll = join(dir, "cutaway.mp4");
  ffmpeg("-f", "lavfi", "-i", "color=blue:s=270x480:r=10:d=1",
    "-f", "lavfi", "-i", "sine=frequency=350:duration=1",
    "-c:v", "libx264", "-c:a", "aac", source);
  ffmpeg("-f", "lavfi", "-i", "color=red:s=270x480:r=10:d=1", "-c:v", "libx264", broll);
  const run = { t0: 0, t1: 1, first: 0, last: 0, title: "Look", beats: [] };
  const words = [{ text: "Look", start: 0, end: 1 }];
  const plans = {
    th1: { variant: "A", runs: [{ ...run, layout: "light" }] },
    th2: { runs: [{ ...run, layout: "warm_broll", asset: "cutaway", hero_word: "Look" }] },
    th3: { runs: [{ ...run, layout: "flat_white", beats: [
      { t: 0.5, kind: "kinetic_word", action: "reveal", labels: ["Something"] },
    ] }] },
    faceless: { mode: "map_explainer", language: "en", runs: [
      { ...run, scene_kind: "map", camera_move: "pan_track", hero_label: "Look" },
    ] },
  };
  for (const [key, plan] of Object.entries(plans)) {
    const props = join(dir, key + ".json");
    const output = join(dir, key + ".mp4");
    writeFileSync(props, JSON.stringify({
      sourceSrc: source, brollUrls: { cutaway: broll },
      doc: { clip_id: key, fps: 10, duration: 1, size: [270, 480], layout_segments: [],
        meta: { style_overrides: { [key]: { ...plan, words, style: key.toUpperCase() },
          creative:{font:"editorial",texture:"paper",sound:"soft",color:"#ef7042"},
          library_cues:[{id:"trend-trace",text:"Look",start:0,end:1,color:"#ef7042",sound:"rise"}] } } },
    }));
    execFileSync(process.execPath, ["scripts/render.mjs", "--props", props, "--out", output],
      { timeout: 120000 });
    const pcm = ffmpeg("-i", output, "-ac", "1", "-ar", "8000", "-f", "s16le", "-");
    assert.ok(pcm.length >= 15000 && pcm.some((v) => v !== 0), key + " source audio");
    // The fixture voice is a pure 350 Hz tone. Isolate the high-frequency
    // sweep to verify the library effect reaches the output and ends on time.
    const highs = ffmpeg("-i", output, "-af", "highpass=f=1700,highpass=f=1700", "-ac", "1",
      "-ar", "8000", "-f", "s16le", "-");
    const energy = (start) => {
      let total = 0;
      for (let i = start; i < start + 1600; i++) total += highs.readInt16LE(i * 2) ** 2;
      return total;
    };
    assert.ok(energy(2000) > 2 * energy(5200), key + " library effect missing");
    const frames = ffmpeg("-i", output, "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-");
    const stride = 54 * 96 * 3;
    assert.equal(frames.length, stride * 10, key + " frame count");
    const pixel = (i, x, y) => [...frames.subarray(i * stride + 3 * (y * 54 + x), i * stride + 3 * (y * 54 + x + 1))];
    // Check the actual graphic in the MP4, independently of the base layout.
    const rgb = ffmpeg("-ss", "0.6", "-i", output, "-frames:v", "1",
      "-vf", "crop=180:38:45:" + (key === "th1" ? 270 : key === "faceless" ? 390 : 288), "-pix_fmt", "rgb24", "-f", "rawvideo", "-");
    let accentPixels = 0;
    for (let i = 0; i < rgb.length; i += 3) {
      if (rgb[i] > 155 && rgb[i+1] > 65 && rgb[i+1] < 165 && rgb[i+2] < 110) accentPixels++;
    }
    assert.ok(accentPixels > 12, key + " warm accent missing: " + accentPixels);
    const [r, g, b] = pixel(6, 7, 12);
    if (key === "th1") assert.ok(g > 180, "light board");
    if (key === "th2") assert.ok(r > b + 100, "staged red cutaway");
    if (key === "th3") {
      assert.ok(g > 220, "white plate");
      assert.notDeepEqual(frames.subarray(4 * stride, 5 * stride), frames.subarray(8 * stride, 9 * stride),
        "later kinetic beat replaces the first title");
    }
    if (key === "faceless") assert.ok(b > r && g > 30, "map background");
  }
});

test("Faceless shows a staged .image and restores 3D art on the next phrase", context => {
  const dir = mkdtempSync(join(tmpdir(), "relativ-photo-"));
  context.after(() => rmSync(dir, { recursive: true, force: true }));
  const source = join(dir, "take.mp4");
  const photo = join(dir, "still.image");
  const props = join(dir, "props.json");
  const out = join(dir, "result.mp4");
  ffmpeg("-f","lavfi","-i","color=blue:s=270x480:r=10:d=2","-c:v","libx264",source);
  writeFileSync(photo, ffmpeg("-f","lavfi","-i","color=lime:s=300x300","-frames:v","1","-c:v","png","-f","image2pipe","-"));
  const words = ["Earth","DNA"].map((text,i)=>({text,start:i,end:i+1}));
  const runs = words.map(({text},i)=>({first:i,last:i,t0:i,t1:i+1,hero_label:text,asset:i?"missing":"still"}));
  const faceless = {style:"FACELESS",mode:"3d_explainer",language:"en",words,runs};
  writeFileSync(props,JSON.stringify({sourceSrc:source,muted:true,brollUrls:{still:photo},
    doc:{clip_id:"photos",fps:10,duration:2,size:[270,480],layout_segments:[],meta:{style_overrides:{faceless}}}}));
  execFileSync(process.execPath,["scripts/render.mjs","--props",props,"--out",out],{timeout:120000});
  const pixel = t => ffmpeg("-ss",t,"-i",out,"-frames:v","1","-vf","crop=24:24:120:140,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-");
  assert.ok(pixel("0.6")[1]>210);
  assert.ok(pixel("1.6")[1]<210);
});
