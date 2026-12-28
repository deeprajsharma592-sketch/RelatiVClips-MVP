# RelatiV Edit motion design study

28 December 2026 · Product proposal for the talking-head editor

**Let creators audition the most meaningful moment in their own footage before committing to an entire Look.** When the speaker explains three steps, show the steps appearing with their voice. When they admit a mistake, hold on their expression. Both are deliberate editing decisions.

## What the seven tutorials teach

Monid SFT returned metadata and timed captions for all seven at $0. These are the presenters’ explanations. The links open near the examples. Frame timing, easing, visual quality and retention claims have not been independently measured. The recommendations below are design hypotheses.

| Reference | Described technique | RelatiV decision |
|---|---|---|
| [Original animation style, 4m51s](https://youtu.be/Lg_q7IqthO4?t=291) | Foreground and distant layers travel differently, then the camera settles so the shot can be read. | Separate entrance from reading time. Freeze the camera while a viewer reads. Skip depth if the subject mask flickers. |
| [Minimal talking head, 13m37s](https://youtu.be/g9xoKm5DEeU?t=817) | A speaker establishes rapport, then a line climbs with each repeated verb. | Bind each reveal to a specific word occurrence. Preserve repetition when it carries rhythm. |
| [Talking-head workflow, 7m05s](https://youtu.be/GKk_LBuHvHs?t=425) | The creator chooses between visual alternatives side by side. | Compare the same time range, with synchronized playback and one audio track. Include Original. |
| [Premium reels, 3m51s](https://youtu.be/7g9Qm1e00zU?t=231) | Chapters orient the viewer. Demonstrations give the recording the entire screen. | Use a chapter card for navigation. Give proof footage enough room to inspect it. Never cover the demonstrated control. |
| [Scene types, 7m00s](https://youtu.be/TxiP5B4TzTU?t=420) | Relationships, paths and dates each get a different visual structure. | Classify what the audience must understand before selecting a graphic. A roadmap implies order, a calendar needs explicit dates. |
| [Podcast edit, 15m16s](https://youtu.be/F4oV-UTLSWs?t=916) | Opposing movements illustrate a contrast, then the speaker returns for a transition. | Use paired labels for qualitative change. Reserve scaled charts for sourced values. Return to faces for reactions. |
| [Agent editing skills, 12m18s](https://youtu.be/0ewTWJtsKiE?t=738) | Too many words and competing elements make a short hard to follow. | Give each beat a single visual focus. Preserve accessibility captions and remove redundant decoration first. |

## First session

1. Upload a recording. Begin transcription and a lightweight preview together. Let the creator specify an audience or a point to preserve. Both are optional.
2. Find a short passage with a claim, example and natural pause. Offer Original, Quiet and Illustrated on that same passage. Quiet emphasizes one word or figure. Illustrated explains a relationship. If there is no meaningful distinction, show one recommendation and Original.
3. Apply the chosen Look across the Cut. Keep type scale, accent, textures, easing and sound palette consistent. Offer a density control that removes low-priority graphics first. Keep timing and factual content intact.
4. Select a sentence or click a graphic in the preview. Offer **Simplify**, **Show speaker**, **Swap**, **Move earlier**, **Lock** and **Undo**. Drag the reveal onto a transcript word. Keyboard users can move between words and confirm with Enter. Expose frames and tracks on demand.
5. For “make the second example calmer”, highlight the affected range before applying. Rebuild only unlocked choices in that range. Review the change in context, including the preceding and following sentence. Preserve a reversible history and reuse the approved scene document for export.
6. Save the approved Look for the next upload. Remember explicit choices separately from inferred preferences. A rejected graphic on one sentence should not disappear from every future project.

## A concrete 12-second audition

Original example script and illustrative timings. Production anchors come from aligned speech.

| Time | Speaker | Picture and interaction |
|---|---|---|
| 0–2 s | “I used to lose whole mornings to revisions.” | Face and captions. Keep the expression visible. |
| 2–6 s | “Now I mark the claim, find the proof, then cut the rest.” | One list builds on *claim*, *proof*, *cut*. Keep earlier items visible. Selecting *proof* lets the creator attach an approved screenshot. |
| 6–9 s | “Here’s the exact change.” | Show the selected screenshot and highlight its actual changed region if known. Without an asset, stay on the speaker. |
| 9–12 s | “That’s when the story finally made sense.” | Return to the face. Let the pause land. No sting or forced end card. |

The important test is whether the editor still works when the creator deletes the middle sentence. Remove its attached reveals, preserve locked neighbors and recompute output times from the new cut.

## Model and renderer responsibilities

The [profile code](../backend/pipeline/edit_profiles.py) defaults Go to deepseek-v4.1-flash-1214 and Pro to an Anthropic adapter. Use Go as the baseline. Test GLM 5.4 separately after verifying its provider model ID, supported request fields and structured output. Changing the Pro model string alone retains the Anthropic adapter. Avoid automatic paid fallback. Neither model was benchmarked in this study.

**Pass 1 — story.** Provide numbered transcript words, speaker turns, pauses, approved assets and locked spans. Ask for each beat’s purpose, evidence words and what should stay on camera. Give each chapter the same short project brief and neighboring context.

**Pass 2 — direction.** Supply only feasible choices from the [catalog](../frontend-next/src/lib/edit-graphics/catalog.json) for each beat, plus plain A-roll. Keep the Look fixed. Ask for one decision and a concise creator-facing reason. An example proposed intermediate response follows. It is separate from the renderer schema.

```json
{
  "beat": "b2",
  "intent": "sequence",
  "graphic": "gfx_list_reveal",
  "reveals": [
    {"word": "w18", "label": "Claim"},
    {"word": "w22", "label": "Proof"},
    {"word": "w25", "label": "Cut"}
  ],
  "reason": "The viewer can follow the three actions in order."
}
```

**Director prompt for a trial**

> Choose the smallest visual that explains the sentence. Return only the requested JSON. Use supplied word IDs, allowed graphics and approved asset IDs. Preserve negations, units, uncertainty and attribution. Choose no graphic for a reaction, confession, transition or unsupported claim. Never invent a metric, screenshot, quote or date. Respect every locked interval. If a proposed graphic competes with an important expression or requires missing evidence, keep the speaker visible.

**Deterministic checks.** Resolve word IDs through the final cut map. Reject deleted anchors, unsupported labels, changed units, overlaps with locks and out-of-range reveals. Measure text at export resolution. Check face, mouth, captions and important screen regions throughout motion. Try a simpler placement, then plain footage. Request one local repair for invalid JSON. Keep the rest of the draft usable. Derive optional sound cues from accepted events after picture approval. Mute decorative sounds independently. Respect reduced motion in the interface and offer a low-motion export Look.

## Build order and proof

1. **Make the existing library useful.** Start with gfx_list_reveal, gfx_kinetic_stat, gfx_chapter_card and bd_word_behind. Verify word-level reveals and mask quality in the renderer before offering them. Use gfx_kinetic_stat only for a supported figure. A catalog entry alone does not prove playback support.
2. **Add the missing explanations.** Prioritize a two-state comparison, a stepped path with word anchors and a screen-detail magnifier. Provide one quiet and one expressive treatment of each. Test on vertical and landscape frames, long names, Hindi-English speech, two faces and poor masks.
3. **Run a blind comparison.** Use 24 consented passages across teaching, interviews, product demos and personal stories. Hold transcript, assets, renderer and Look constant. Randomize DeepSeek, GLM and a captions-only baseline. Have creators choose the draft they would post and explain what they changed.
4. **Measure usable output.** Track time to first playable comparison, time to approved export, edits per finished minute, graphics kept unchanged, undo rate, model cost per approved minute and timed-out drafts. Review factual errors, covered faces and lost locks separately. Block shipment on any invented claim or lost lock in the test set. Prefer the lower-cost model when preference is inconclusive.

The first milestone is a creator choosing a Look, correcting one reveal and exporting without rebuilding the rest of the Cut.
