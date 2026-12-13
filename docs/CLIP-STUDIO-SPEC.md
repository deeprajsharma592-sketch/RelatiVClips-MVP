# RelatiV Clip Studio

Review a cut in context, decide whether it works, then ship it or return it to the editor. Open `clip-studio-mockup.html` directly, without a server. The sample episode, transcript, scores and preferences are fictional. Canvas illustrations, timed captions and a moving playhead simulate playback; there is no audio or network persistence. Refresh to reset. The state selector is for prototyping only.

## Layout and visual language

```text
RelatiV  Clip Studio    Project / episode                         Shortcuts
Batch + filters         Clean / Edited         Safe zones       Opening hook
□ clip, status, score            9:16                           Story · Retention proxy
□ …                            preview                          Why this clip
                        Previous / Play / Next                  Feedback
                        source ├── selected ──┤ source          Approve & download
                        Transcript + context                    Remake / Edit · Taste
Selection count             Regenerate failed    Download selected    Schedule selected
```

- Use a 64px project header and 62px batch bar. Between them, three independently scrolling panes: queue `clamp(300px,24vw,375px)`, flexible player, inspector `clamp(321px,26vw,390px)`. Keep the active preview centered, all other text left aligned. Reserve space for transport before sizing the portrait. Let the transcript scroll below it.
- The canvas is `#07080B`, side panes `#101216`, dividers `#292C32`, text `#F4F1E8`, secondary text `#A6ABB4`, emerald `#55E5AF`. Emerald identifies the chosen span, active controls and primary action. Use amber for review and coral for failures, always with text. Avoid nested cards.
- Helvetica Neue / Arial, 14px body, 17px section titles, 12px monospace timecodes; Georgia at 24–32px for spoken hooks. Use 8px control gaps, 16–24px section spacing and 7–10px radii. Clip captions belong to the media, not the app theme.
- **701–1000px:** sticky 285px queue, preview and transcript above inspector in the remaining column. **≤700px:** horizontal snap queue above preview, inspector below transcript. Keep filter, clip and batch controls reachable by touch. Allow horizontal scrolling inside queue and sticky action bar only. Use 44px touch targets in production. Never crop the vertical frame to fit the viewport.

## Component boundaries

Paths below are relative to `frontend-next/src`. Compose a client-side `ClipReviewWorkspace` around one project rather than putting a player in every row.

| Surface | Reuse and integration |
| --- | --- |
| `ClipQueue` / `ClipRow` | Use `components/dashboard/ClipThumbnail.tsx` for URL fallbacks. Adopt the callback boundaries of `components/ClipCard.tsx`, not its grid layout or hover player. Use separate buttons and checkboxes. |
| `ReviewPlayer` / `MomentTimeline` | Extract transport behavior from `components/VideoPlayer.tsx`. Its current `src` and `label` props alone do not expose seeking; add a controlled media adapter for time, duration, pause and errors. Use `components/studio/CompositionPreview.tsx` when an editable composition exists. Mount one decoder at a time. |
| `TranscriptContext` | Use word or sentence timestamps in source time. Dim adjacent context; highlight chosen cues and distinguish the current line. Map source to output through the edit cuts, not just an offset when silence has been removed. Seek on cue activation. Hide the text layer when captions are baked in. |
| `DecisionPanel` | Share feedback handling with `components/ClipInspectorModal.tsx`, `components/DislikeFeedbackPopup.tsx` and `lib/feedback.ts`. Show the first spoken line, story score, labeled retention proxy and specific rationale. Proxy is a model estimate, not observed analytics. Show “Unavailable” for absent values; never substitute hook score for story score. |
| `CreatorTaste` | Read-only creator-scoped summary of keeps, rejects and supporting review count. Distinguish selection issues from render issues. With no evidence, explain that patterns appear after reviews. Do not infer preferences from the current batch alone. |
| `BatchActions` | Reuse project download and scheduling callbacks. Open `/dashboard?tab=calendar` for `components/dashboard/CalendarView.tsx`. A route change does not schedule anything. Pass eligible clip IDs via a scoped pending selection consumed by the calendar; that handoff is an integration requirement, not an existing query parameter. |
| Edit | Open `/editor/{encodedClipId}?t={outputSeconds}&paused=1` to resume in `components/studio/EditStudio.tsx`. Ensure the project is available to the editor first. Preserve the review cursor on return. |

## Review loop

1. Track active clip ID, selected ID set, filter and per-version decisions independently. Start paused. Clicking a row or using **J / K** loads the previous or next visible cut without wrapping or auto-approving. Pause old media, reset time, keep view toggles and reveal the new row. Filtering activates the first match. Show “Show all clips” for zero matches.
2. **Space** toggles playback; stop at the out-point. The waveform shows source context outside a bounded selection. Drag or use arrow keys inside it; elapsed time is clip-relative, transcript and in/out labels are source-relative. Clean switches to uncaptioned source; Edited restores the render at the corresponding instant. Disable Clean if unavailable. Safe zones are preview-only, never exported.
3. Like and dislike are mutually exclusive and reversible. A dislike opens an optional multi-select reason dialog; cancel leaves the previous decision intact. Submit `sendClipFeedback(clipId, { event_type, clip_version, reason_codes, reason_other_text })`. Undo with `unlike` or `undislike`; when switching, clear the previous reaction first. Send reasons only for `dislike`. Serialize requests per version; restore the last confirmed state on failure. Do not treat dismissal as a saved dislike.
4. The exact codes from `backend/feedback/weights.py` are `hook_bad`, `face_track_bad`, `no_context`, `captions_bad`, `length_bad`, `other`. Send trimmed free text with `other`. **1–5** toggles a separate pass-to-keep rating. It is session-only until a rating contract exists; do not send invented event types or turn a score into approval.
5. Approve & download marks the reviewed version Ready, then requests an export. Keep approval separate from the feedback API. Ready clips offer Download. Record one `download` event per successful transfer, not per retry. Remake queues a new version, clears its selection and returns it to Needs review without overwriting prior feedback. Keep the original until the replacement succeeds.
6. Select all applies to visible rows only; show mixed state for partial selection. Preserve hidden selections, show total selected and eligible counts, and disable download/schedule when no selected clip is Ready. Regenerate failed targets all failed clips in the batch regardless of selection. Disable duplicate work while queued. Never silently approve excluded clips.

## Recovery and accessibility

| State | Expected behavior |
| --- | --- |
| Empty / loading | Offer project selection, or reserve pane geometry with static skeletons and `aria-busy`. No stale batch actions. |
| Batch error | Keep confirmed decisions, announce the problem and offer a scoped retry. |
| Partial | Show available count and process completed clips immediately. Merge arriving rows by ID without moving focus or resetting playback. |
| Failed / rendering | Retain row and rationale. Replace transport with a retry or progress message. Other clips remain usable. |
| Expired ticket | Preserve approval and selection. Request a new authenticated ticket on explicit retry, retry only affected transfers, and surface persistent failure without a loop. Never store signed URLs in review state. |

Use named landmarks, descriptive icon labels, native checkboxes and range controls, visible focus, `aria-current` for the active clip and `aria-pressed` for toggles. Maintain normal Space activation on focused controls. Ignore global shortcuts while typing, using form controls or dialogs, or holding modifiers. Trap focus in dialogs, support Escape and return focus to the trigger. Announce outcomes politely, not every playhead tick. Respect reduced motion, preserve readable caption contrast and provide a text alternative to audio. Verify keyboard-only review, 200% zoom, 390px mobile layout, mixed-status batch operations and ticket recovery before shipping.
