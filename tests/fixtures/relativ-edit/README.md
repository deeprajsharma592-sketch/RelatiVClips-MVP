# Wave 0 fixture v1

Run from the repository root with Python 3.12, FFmpeg with libx264, Node 22 and the installed Remotion dependencies. Use a new output directory outside Git.

```sh
sample=$(mktemp -d)/audition
python3.12 tests/fixtures/relativ-edit/materialize.py "$sample"
(cd remotion-renderer && node scripts/render.mjs --props "$sample/props.json" --out "$sample/result.mp4")
python3.12 -m pytest -q backend/tests/test_edit_contract_fixture.py
```

The V1 template in edit.json has an all-zero hash until materialization. Use props.json for export and speaker.json for the missing-proof variant. For Player, serve the generated media locally and map sourceSrc and brollUrls.proof to browser URLs. Keep doc unchanged. The source is a synthetic face marker with silent audio. Cumulative captions stand in for the future list graphic.

expected.json supplies the target intervals as half-open output frames. Tracks use normalized x, y, width, height. V1 fades cutaways for 160 ms, leaving frame 180 transparent and frame 269 partially transparent. The renderer still needs a hard cut for exact proof coverage.

cases.json contains acceptance vectors for subsequent waves. Map source milliseconds through retained intervals before rounding once to the nearest output frame. The operation sequence starts at revision-1. Only the first operation advances the revision. The tests check input consistency and media generation. Actual glyphs, placement, server rejection, concurrency, model recovery and export approval require separate integration checks.
