# THE LAST TRANSMISSION — RelatiV launch film

52 s · 1920 × 1080 · 30 fps · HyperFrames project.

## Watch

```bash
npx hyperframes preview --background
# http://localhost:3002/#project/last-transmission
```

A draft MP4 (no music bed yet) is at `../relativ-last-transmission-draft.mp4`.

## Render

```bash
npx hyperframes check
npx hyperframes render --quality delivery -o ../relativ-last-transmission.mp4
```

## What is real

- `assets/studio-tower.png` — the real Studio Tower.
- `assets/taste-demo.mp4` — the real product capture, shown in the CRT.
- `assets/real-clip.mp4` — a real delivered RelatiV clip, from 8 s, with its own audio.
- Pricing and plan facts — `frontend-next/src/lib/product-facts.ts`: 100 / 300 / 1,000 delivered base clips at $7.99 / $14.99 / $29.99 a month.

## Open items

1. **Music bed.** The film is on a 120 BPM grid but has sound design only. Sign in to HeyGen (`! npx hyperframes auth login`, free) to search the catalog, or drop a licensed track into `assets/`.
2. **Learning + analytics claims.** The film says “IT LEARNS WHAT YOU KEEP” + TASTE / AUDIENCE / FORMAT. `backend/taste/context.py` still defaults `CREATOR_LEARNING_ENABLED=false`; if the loop is not live for launch, change the caption to “BUILT TO LEARN WHAT YOU KEEP.” The film does not claim measured demographics or guaranteed views; `product-facts.ts` separates supplied audience from measured analytics.
3. **9:16 cut.** The film is 16:9. A vertical social cut is a separate composition, not a crop of this one.

## Files

- `SPEC.md` — director’s brief, numbers, shots, banned defaults.
- `STORYLINES.md` — the three Astra storylines; only #1 is built.
- `REVIEW.md` — what was measured, the weakest shot, warnings kept.
