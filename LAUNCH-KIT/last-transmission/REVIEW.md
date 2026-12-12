# REVIEW — THE LAST TRANSMISSION

**Film:** 52 s · 1920 × 1080 · 30 fps · 120 BPM grid · sound design + one real clip; **no music bed yet**.
**Built:** the recommended storyline only. THE MINUTE EATER and THE CLIP THAT FAILED ITS AUDITION are saved in `STORYLINES.md` and not built.

## Creative calls

- The world is a 1970s orbital broadcast service manual: cut paper, halftone, 5 px ink outlines, brass and enamel. The only luminous elements are the tower's real cobalt exhaust and the yellow signal.
- The Studio Tower is the real `hover-transparent.png`, never redrawn. The receiver, arc gauges, taste desk and receipt are built props.
- Proof uses **real material**: the real `taste-demo.mp4` product capture in the CRT and a real delivered clip (`clips-for-user/tiktok_clip2_INSECURITY.mp4`, from 8 s) in the payoff, with its own audio.
- The pricing beat is one continuous paper receipt (not three cards): 100 / 300 / 1,000 delivered base clips at $7.99 / $14.99 / $29.99 per month, with "failed jobs refund" from `product-facts.ts`.
- The learning beat says **"IT LEARNS WHAT YOU KEEP"** and the console reads TASTE / AUDIENCE / FORMAT. The film does **not** claim measured demographics, connected analytics or guaranteed views: `product-facts.ts` explicitly separates supplied audience from measured analytics. If the owner wants that claim, it needs a product/legal decision first.
- **Launch-risk:** `backend/taste/context.py` still defaults `CREATOR_LEARNING_ENABLED` to `false`. If the learning loop is not enabled for launch, change that one caption to **"BUILT TO LEARN WHAT YOU KEEP."** or enable it before the film ships. The rest of the film is unaffected.

## Measured vs looked

- `npx hyperframes check`: **0 errors** after the final pass; **3 lint warnings** kept (below). Layout, contrast, runtime and craft are clean.
- Looked at: 18 full-resolution frames, all 6 seams, the beat sheet and the 360 px phone sheet. The beat sheet at 14.8 s was stale (showed copy-3 early); the direct snapshot at 14.8 s was correct. Trust singles where the contact sheet disagrees.
- Draft audio measured with `npx hyperframes audio`: **−12.1 LUFS integrated, −1.0 dBTP true peak, no clipping**. The real clip's audio is present; the many quiet spans are the missing music bed, not a broken mix. The mix was measured, not heard.

## Warnings kept on purpose

- `nested_media_start_basis_ambiguous` on `taste-video` and `real-clip`: their `data-start` is local to the scene by design; this is the documented sub-composition basis.
- `timeline_track_too_dense` on the edit bay: four timed elements (three captions and the taste video) is deliberate; the scene is one continuous pan and splitting it would break the take.

## Weakest shot

The **edit-bay C/D beat (21.7–29 s)** is the weakest: the paper desk and critic are dense, and the real product capture is shown at 1.6× inside a CRT, so its UI labels are small. With more time I would capture the current personalization page at 1920 and rebuild the CRT as a clean 1:1 screen, then give the critic one more second.

## Blocker

No music bed: HeyGen is not signed in, so `media-use` cannot search the catalog. The cut is already on a 120 BPM grid; adding a track is a drop-in once signed in. The draft (`../relativ-last-transmission-draft.mp4`) is assembled; the film is preview-ready.
