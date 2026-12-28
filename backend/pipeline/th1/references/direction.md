# Renderer direction · proposed implementation defaults

All dimensions are 1080 × 1920 at 30 fps. Scale spatial values uniformly and map timing by seconds. The following are starting values inferred from the embedded preview. Verify on actual export.

## Make the speaker cross the seam

On dark and light board runs use a static camera on the diagram. Fit the speaker's landscape crop into x 40–1040 from y 1440 to the bottom, with 32 px top radii. Render the full source through that window. Composite an aligned foreground copy above the seam using the same source PTS, scale and crop, multiplied by the tracked subject alpha. Extend the crown into the board by roughly 60–100 px. Use a union mask so translucent edges never double. Stabilize the track across small movements. Retain gestures, cap brim, hair and any foreground mic crossing the edge. Never stretch the person to fit. The source background must end at the seam. No blurred copy in the board.

Inspect adjacent frames while turning, gesturing, and crossing the mic. Check for missing ears, gray halos, alpha chatter or a one-frame track slip. Reject bad intervals. Reframe to a clean rectangular crop with headroom or use portrait, record degraded mode and never describe it as masked. An inset radius alone is insufficient.

## Place the eye

- Center the setup at y 110–175 in a medium sans around 54 px. Set the result at y 180–280 in the same bold family around 84–96 px. Aim for 6–7 words total, shorter when clear. Use Inter as a local approximation. Tight tracking, sentence or title case. Draw a 7–10 px red rule just under the important phrase. Measure actual glyphs inside x 80–1000. Rewrite overflow.
- Stage the mechanism within x 85–995, y 340–1220. Leave space between caption and lowest moving object. For a title-free light demonstration use the upper space for incoming and outgoing nodes.
- Place captions immediately above the tracked crown, typically around y 1300. Smooth the lane across the entire run using the highest crown within it. Keep 28 px separation, 48–60 px bold, 1–3 spoken words at a time. Preserve names and negation. On paper use a compact charcoal backing. If tight, shrink the board area first. On portrait place the key phrase around 74% height in bold caps, with changing smaller speech under it. Never duplicate the same word in both lines. Keep eyes and lips clear and preview platform chrome.
- Use near black #080809 with subtle dots and edge vignette, paper #ECEBE8 with fine halftone and a grid fading toward center, white #FAFAF8 and focus red #E32032. One active group at once. Green may replace red briefly for a confirmed positive outcome. Use circles for people, rounded squares for things, pills for emphasis, 20 px standard radius, 2 px paths. Keep authentic asset colors subordinate. Avoid unrelated particles, badges and looping decoration.

## Board craft (revision 1.4)

- Draw every diagram node as a floating 3D icon on a circular bevelled medallion: neutral paper discs in light mode, graphite discs in dark mode. The active node gets a thin red focus ring, a one-shot pulse and small four-point sparkles. Never use flat rounded-square glyph tiles or a red halo blur around a node.
- Icon art is baked once from Three.js (`remotion-renderer/scripts/th1-studio.mjs`) into 20-frame 5×4 WebP sheets under `remotion-renderer/public/th1/`. `th1Sprite()` picks one of 15 icons from the label (then the run title); `th1SpriteFrame()` selects the settle pose from source time so reverse seeks stay deterministic. Re-bake with `cd remotion-renderer && npm run bake:th1`.
- Backdrop: clean neutral palette — paper `#ECEBE8` or near-black `#080809` with a soft neutral top light, 108 px structural grid, 18 px dot matrix, fine vertical ribs and a neutral slow-turning tick ring behind the stage. No red/amber background wash, no coloured halo, no red ticks in the backdrop; red belongs only to active content. Fade every layer out before the speaker seam so the matte never picks up texture.
- Linear flows stay on one straight line: `row`, `column` (vertical rail with side labels), `ascend` or `descend` diagonal. `th1FlowLayouts()` seeds the pick from run title and labels and never repeats a linear layout type twice in the same video. Keep radial leaves diagonal and a single node centred.
- Connectors keep a faint track plus a drawn red path; focus cross-fades between nodes instead of snapping. The active path carries one travelling light streak.
- Face ↔ board changes move the presenter over the last 0.45 s before the cut instead of hard-cutting: the matte prepass zooms/warps the wide bottom window into the full-frame portrait (or reverse) with a rounded box mask unioned with warped subject alpha, while Remotion fades the board/headline, slides the caption lane between y 1270 and y 1420, cross-fades the light-mode pill and morphs the non-matted host box. `th1Transition()` owns the timing for both sides.

## Choreograph by meaning

Cut on a change of rhetorical role. Keep speech continuous. Handle negative space deliberately. In the opening let the first spoken words lead the title by a few frames. Deliver the diagram before the explanation ends. Keep a stable landmark between states.

At 30 fps use 7–10 frames for a focus change, 10–15 for an object arrival, 12–20 for a path draw. Use cubic ease-out (0.16,1,0.3,1), a clipped 28–60 px translation and a restrained 0.96→1 scale. Start 3–5 frames apart for related elements. Decelerate into a readable hold. Use 5–8 frames for a local dissolve. Keep unrelated whole-layout cuts direct; face ↔ board cuts use the 0.45 s presenter move above. At high speech rates combine beats instead of stacking unfinished tweens. Never replay the title entrance on every word. No routine shake, flash, zoom or sound on cuts.

Variant A draws a connector then brings in the destination. B reveals the destination at low opacity first and resolves it when the path arrives. Change nothing else. Where no connector exists use identical edits.

## Sign off

Scrub frame −2 through +2 around each cut and each alpha boundary. Review actual rendered frames at phone size and full size. Check every claim against the source, label spelling, caption timing, subject overlap, edge clipping, flicker, missing media and readable holds. Watch once muted for causal clarity and once with speech for timing. Approve visuals before a separate sound pass. TH1 v1 preserves speech and emits no decorative SFX. Clear legacy and auto-generated effects after all planning stages. If later explicitly requested, prepare a separate cue sheet with frame, event, asset, level and justification. No automatic hit on the hook.
