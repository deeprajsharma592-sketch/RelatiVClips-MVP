# ZXiDiDtqGTI animation QA

Two real pipeline picks: 257.74–289.68s and 468.79–506.27s. Editing enabled.

Initial standalone harness inherited Node 18; rerender used app Node 22 and isolated CUDA library paths. Do not attribute the first CLI skip to the app runtime.

Both rerenders initially failed strict frame-grid validation. Corrected V2 promotion to retain exact frame fractions and clamp caption tails after duration snapping. Seven adapter tests pass. Patch is local and copied to server for testing, not committed/deployed through git.

Final corrected render:
- Clip 1: hyperframes_edit_document, hyperframes_rendered=true, no fallback.
- Clip 2: framed_ass, hyperframes_rendered=false. HyperFrames refused missing video coverage: seg-3-p0-video captured 0 of 3 expected frames; another panel also under threshold. Gate was retained.

Generated clip 1 effects: shake 0.04–0.39s (intensity .25), punch zooms at 6.86, 15.14, 23.66s (duration .28, scale 1.08). Inspected decoded hook and first zoom frame sequences; shake subtle, zoom visible. No frame-by-frame numeric transform comparison against a no-effects render was performed.

Flash is absent from the supported FxType schema (shake/punch_zoom only); no flash verification can pass.

Visual findings:
- P1: clip 1 includes original lower subtitles, partly cropped, plus generated center captions. Duplicate reading layers.
- P1: BRAND callout repeats caption wording and adds competing text.
- P1: clip 2 fallback uses duplicated stacked scene with awkward face crops and abrupt layout changes.
- P1: source framing is dark; editing does not correct the exposure.

Contact sheets sampled clip 1 every 5 seconds, clip 2 every 6 seconds; hook and first zoom inspected at 10fps. Audio was not listened to. No claim of full-speed audiovisual review.

Other runtime findings: backend was stopped and restored; optional energy extraction lacks pkg_resources; parallel Silero VAD failed and used RMS fallback; NVIDIA NVML reports driver/library mismatch.
