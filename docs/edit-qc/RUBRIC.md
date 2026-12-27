# Edit render QC

The QC judge sends the scorecard to the orchestrator. A builder cannot approve their own render. Run the deterministic gate first. Never send a failed or incomplete render to the model or let a model score override a hard failure.

## Deterministic evidence

Run `python3 scripts/edit_qc.py --doc edit.json --video out.mp4`. The CLI writes a JSON report to stdout. Exit 0 means the local checks passed. Exit 1 means at least one failed or could not run. A missing binary yields `skipped: true` with `ffmpeg_missing` or `ffprobe_missing`. The report includes a reason code and offending IDs for each check.

Use `--evidence measurements.json` for measurements from the layout and render stages. V1 can also carry these fields in `layout_diagnostics`. Keep the original schema intact. Supply trusted measurements for the exact document and render under review.

```json
{
  "overlay_boxes": {
    "captions[0]": [0.16, 0.60, 0.68, 0.08],
    "hero_text[0]": [0.08, 0.12, 0.84, 0.10]
  },
  "face_boxes": [
    {
      "track_id": 7,
      "t0": 0,
      "t1": 0.5,
      "face_box": [0.35, 0.15, 0.30, 0.40],
      "mouth_box": [0.42, 0.42, 0.16, 0.05]
    }
  ]
}
```

- Use normalized top-left `[x, y, width, height]`. Face boxes refer to the uncropped source. Mouth and overlay boxes refer to the final canvas. Include padding, outlines and the full movement envelope. Key overlays by zero-based caption or hero index, or by V2 node ID. Unrotated V2 text, image and shape nodes can use their resolved transforms. Rotated nodes require measured bounds.
- Supply one face sample per visible face per frame with edit-relative `t`, or a constant box over `[t0, t1)` in seconds. Match crop track IDs. An explicit empty list attests that detection ran and found no faces. Missing evidence blocks affected checks. The gate cannot establish detector coverage from the samples alone.
- Check the full caption box against the composer platform margins of 6% top and sides and 22% bottom, rounded to canvas pixels. A center alone cannot establish text bounds. Mouth contact requires positive area and simultaneous visibility. Check the face's upper third against interpolated crop edges. Enabled mattes require accepted QC.
- Compare the video stream's duration, frame rate and size to the document. Reject black runs longer than 0.5 s, missing audio, integrated loudness outside −18 to −14 LUFS or true peaks above 0 dBTP. True peak screens for potential clipping. It cannot rule out distortion baked into an attenuated source.
- The orchestrator must also verify renderer exit 0 and no stderr traceback, and require p95 render time under 90 s for the 60 s output cohort. A single MP4 cannot prove process history or a population percentile. Keep these gates separate from the CLI result.

## Sampling protocol

After all hard gates pass, give the judge exactly three frames from the final encode and one audio excerpt from that same encode. Use the validated frame count N. Sample zero-based frames `floor(N/6)`, `floor(N/2)` and `floor(5*N/6)`. Label them F1, F2 and F3 in order. Record the frame numbers and fps. If fewer than three distinct frames exist, hold for human review.

Take one continuous excerpt A1, up to six seconds long, centered on F2 and shifted inside the file at either boundary. Supply the excerpt start and end, the approved transcript and the timed caption, graphic and cut events for those samples. Compare audible words and pauses to those times. Never infer smooth motion or whole-edit sync from isolated stills. Missing evidence, an unassessable axis or malformed judge output goes to human review. Do not resample to seek a better score.

## Model scorecard

Score each axis independently with an integer from 1 through 5. **FAIL** if any axis scores 1 or 2. **PASS** requires all four scores at least 3. Cite specific evidence from the samples. An intentionally quiet design can earn a 5.

| Axis | 1 | 2 | 3 | 4 | 5 | Example of FAIL |
|---|---|---|---|---|---|---|
| Legibility | Essential words unreadable | Repeated strain or ambiguous grouping | Readable at phone size with a minor distraction | Clear contrast and line breaks throughout samples | Effortless reading with emphasis that clarifies meaning | A white keyword disappears against a bright shirt in F2. |
| Subject framing | Speaker or critical action lost | Awkward framing distracts from speech | Speaker recognizable with usable headroom | Balanced space and clear expressions | Composition directs attention to expression and relevant context | F1 cuts away the hand demonstrating the product. |
| Graphic taste | Misleading or obscures meaning | Clutter, conflicting treatments or gratuitous decoration | Relevant and coherent | Restrained hierarchy supports the point | Every element or deliberate omission serves the story and brand | An unrelated sale badge dominates a serious explanation in F3. |
| Timing | Wrong phrase or broken speech | Noticeable late emphasis or clipped pauses | Speech and cues generally aligned | Accents land on audible beats | Precise emphasis and pauses preserve natural cadence | A1 contains the punchline after its caption has disappeared. |

Return exactly one JSON object with the following keys. Keep the supplied render ID, rubric version and sample coordinates unchanged. Each axis needs a score, a nonempty list of sample IDs and a concrete observation. The orchestrator recomputes the verdict and rejects inconsistent output.

```json
{
  "render_id": "example-001",
  "rubric_version": "1",
  "fps": 30,
  "frames": {"F1": 300, "F2": 900, "F3": 1500},
  "audio": {"A1": {"t0": 27, "t1": 33}},
  "axes": {
    "legibility": {"score": 4, "samples": ["F1", "F2"], "observation": "Both lines remain distinct over the window."},
    "subject_framing": {"score": 4, "samples": ["F3"], "observation": "The speaker and pointing hand are visible."},
    "graphic_taste": {"score": 3, "samples": ["F1"], "observation": "The label identifies the tool but competes with the title."},
    "timing": {"score": 2, "samples": ["F2", "A1"], "observation": "The price disappears at 30.1 s and is spoken at 30.8 s."}
  },
  "verdict": "FAIL"
}
```

## Weekly human calibration

1. Freeze the judge model, prompt, rubric version and sample manifest. Select 20 hard-gate passes across creators, styles and durations, including model failures and borderline scores. Keep a fixed subset of prior weeks for drift checks.
2. Have two independent human reviewers score the same samples blind to model scores and each other's labels. Adjudicate verdict disagreements and score differences of two or more points with a third reviewer. Record the evidence supporting the consensus.
3. Compare the model to consensus per axis. Track exact agreement, mean absolute score error, false passes and false failures against the previous week. Review every false pass. Hold the affected cases for human approval.
4. Update ambiguous anchors with adjudicated examples, version any change and replay the frozen cases plus a held-out set before promotion. Report counts, disagreements and any regression to the orchestrator. Keep human labels separate from model outputs.

## 5. What the 5-user test proves

Passes only if **both** hold:

1. ≥ 3 of 5 say *"I would post this with small changes."*
2. Median time-to-postable < 20 min for a 20-min upload.

If (1) fails but users still export, the problem is taste, not capability — go
back to the graphics catalog. If (2) fails, the problem is queue and render
cost, not the model.
