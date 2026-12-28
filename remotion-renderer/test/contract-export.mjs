// Opt-in test from remotion-renderer: EDIT_PYTHON=/absolute/path/to/python node --test test/contract-export.mjs
// Requires Python QC dependencies, FFmpeg, and Chromium. Uses synthetic media only.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const python = process.env.EDIT_PYTHON || join(root, "backend/.venv/bin/python");
const fixture = join(root, "tests/fixtures/relativ-edit");

test("shared fixture exports the expected proof interval and passes Python sidecar QC", (t) => {
  const dir = mkdtempSync(join(tmpdir(), "edit-contract-"));
  t.after(() => rmSync(dir, { force: true, recursive: true }));
  const sample = join(dir, "sample");
  const props = join(sample, "props.json");
  const output = join(sample, "result.mp4");
  const expected = JSON.parse(readFileSync(join(fixture, "expected.json"), "utf8"));
  execFileSync(python, [join(fixture, "materialize.py"), sample], { cwd: root });
  execFileSync(process.execPath, [join(root, "remotion-renderer/scripts/render.mjs"),
    "--props", props, "--out", output], { timeout: 300000 });
  const { streams } = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_streams", "-of", "json", output]));
  const video = streams.find(s => s.codec_name === "h264");
  assert.equal(Number(video.nb_frames), expected.frame_count);
  assert.deepEqual([video.width, video.height], JSON.parse(readFileSync(props, "utf8")).doc.size);
  assert.equal(streams.filter(s => s.codec_type === "audio").length, 1);

  // A-roll has a flat blue top strip. The testsrc2 proof has multiple colors.
  const [start, end] = expected.scenes.find(s => s.id === "proof").frames;
  const pixels = execFileSync("ffmpeg", ["-v", "error", "-i", output, "-vf",
    "crop=iw:ih/10:0:0,scale=24:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]);
  assert.equal(pixels.length, expected.frame_count * 72);
  for (const frame of [start - 1, start, end - 1, end]) {
    const row = pixels.subarray(frame * 72, (frame + 1) * 72);
    const reds = row.filter((_, index) => index % 3 === 0);
    assert.equal(Math.max(...reds) - Math.min(...reds) > 100,
      frame >= start && frame < end, `proof visibility at frame ${frame}`);
  }

  execFileSync(python, ["-c", `
import json, sys
from pathlib import Path
from backend.services.edit_sidecar import validate_sidecar_payload
doc = json.loads(Path(sys.argv[1]).read_text())["doc"]
sidecar = json.loads(Path(sys.argv[2]).read_text())
passed, errors, report = validate_sidecar_payload(sidecar, document=doc)
if not passed:
    raise RuntimeError(report)
`, props, output + ".sidecar.json"], { cwd: root });
});

test("Python caller exports a full recording with directed graphics and strict QC", () => {
  execFileSync(python, ["-c", `
import json, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from backend.pipeline.edit_render import render_final_mp4_with_result
from backend.services.edit_sidecar import validate_sidecar_payload
import runpy
with TemporaryDirectory() as tmp:
    sample = Path(tmp) / "sample"
    runpy.run_path(sys.argv[1])["materialize"](sample)
    props = json.loads((sample / "props.json").read_text())
    doc = props["doc"]
    doc["duration"] = float(doc["duration"])
    doc["source"]["path"] = props["sourceSrc"]
    overrides = doc["meta"]["style_overrides"]
    overrides["graphics"] = [{
        "id": "gfx_0", "spec_id": "gfx_kinetic_stat", "kind": "overlay",
        "t0": 2, "t1": 5, "slots": {"value": "32%", "label": "Growth"},
        "box": {"x": 0.12, "y": 0.12, "w": 0.76, "h": 0.22},
        "reveals": [{"slot": "value", "t": 2.5}],
    }]
    overrides["director_overlays"] = [{"kind": "stat_callout", "text": "32%", "t0": 2, "t1": 5}]
    result = render_final_mp4_with_result(doc, source_path=props["sourceSrc"],
        start=0, end=12, output_path=sample / "final.mp4", run_id="offline-proof",
        asset_paths=props["brollUrls"], use_cache=False, force_remotion=True, require_evidence=True)
    assert result.qc_report["verdict"] == "PASS"
    # Check decoded pixels as well as telemetry. The fixture's upper-left
    # background is blue. The approved stat adds a light panel at t=2..5.
    def panel_luma(t):
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(t),
            "-i", str(result.output_path), "-frames:v", "1", "-vf", "crop=60:60:174:314",
            "-pix_fmt", "gray", "-f", "rawvideo", "-"])
        return sum(pixels) / len(pixels)
    assert panel_luma(1) < 110 and panel_luma(3) > 155 and panel_luma(5.5) < 110
    boxes = result.sidecar["overlay_boxes"]
    assert "gfx_0" in boxes and "director-overlay-0" not in boxes
    assert any(f["frame"] == 75 and "gfx_0" in f["active_overlays"] for f in result.sidecar["keyframe_measurements"])
    doc["clip_id"] = "other"
    ok, errors, _ = validate_sidecar_payload(result.sidecar, document=doc)
    assert not ok and "sidecar_hash_mismatch" in errors
`, join(fixture, "materialize.py")], {cwd: root, timeout: 300000});
});
