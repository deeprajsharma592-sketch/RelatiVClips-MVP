# RelatiV landing v2 — layout contract

Preview route: `/landing` (not linked in the global nav yet; swap to `/` after review).
Global `Header` and `Footer` stay in the root layout. Do not build a second footer.

## Narrative

The page is cut like a short film. Section markers use timecodes, not generic
numbered eyebrows:

| Timecode | Section | Job |
|---|---|---|
| 00:00 | Cold open | Hero + Astra film slot |
| 00:08 | The source | Two source reels and the clips they produced |
| 00:21 | The cut | “RelatiV in action” clip contact sheet |
| 00:37 | The loop | Continuously learns (dark editing-bay section) |
| 00:52 | The scorecard | Comparison: RelatiV / Opus Clip / Klap |
| 01:04 | The eye | VLM shot understanding |
| 01:18 | End notes | Common questions |
| 01:30 | Your turn | Final CTA → global Footer |

## Visual system

- Paper: `#F3EFE4` (page), `#FAF8F2` (lifted section), `#E9E3D5` (recessed card).
- Ink: `#141519`; secondary `#4B5260`; muted `#6B6F78`.
- Brand blue: `#2546D8`; signal yellow: `#FFCC00`; soft blue: `#DCE3FF`.
- Dark editing bay: `#101114`, paper text `#F3EFE4`.
- Hairlines: `rgba(20,21,25,0.14)`.
- Display: `font-display` (Geist). Body: `font-sans` (Inter). Pull quotes:
  `font-fraunces italic`. Timecodes/data: `font-mono` (Geist Mono) at 11–12px.
- Radius: 18–28px for media/cards, 999px only for pills. Do not put every block
  in the same rounded card. Use full-bleed paper and hairline rules for rhythm.
- Spacing: sections `py-20` mobile → `py-32` desktop; max width `max-w-[1280px]`.
- No gradient blobs, no all-caps tracked eyebrow labels, no generic centered
  hero, no single-word headline accent, no card grid with identical shadows.
- Motion: hover transitions and the loop’s slow orbit only. Respect
  `prefers-reduced-motion`. No scroll-jacking, no reveal-on-scroll for every
  section.

## Media

`frontend-next/src/components/landing/content.ts` owns all copy/media/data.
Replace `MEDIA.hero.video` and `MEDIA.hero.poster` with the Astra film when ready.
Existing brand loops are placeholders:
`/relativ-hero-5s.mp4`, `/relativ-learns-5s.mp4`, `/relativ-brain-5s.mp4`.

## Files / ownership

- Shared (built by lead, do not edit): `content.ts`, `SectionMarker.tsx`,
  `app/landing/page.tsx`, `FinalCta.tsx`.
- Agent A: `HeroSection.tsx`, `SourceWall.tsx`.
- Agent B: `ClipShowcase.tsx`, `LearningLoop.tsx`.
- Agent C: `ComparisonTable.tsx`, `VlmSection.tsx`, `FaqSection.tsx`.
- Do not edit global `Header`, `Footer`, `globals.css`, or other agents’ files.
- Use `next/image`, `next/link`, `lucide-react` icons only. No new dependencies.

## Section direction

### Cold open
Asymmetric spread: left copy (headline, deck, CTAs, paste-link motif), right a
large 16:9 Astra video frame overlapping a vertical clip frame. Headline:
“Turn any footage into clips that feel like you.” CTAs: “Start creating free”
→ `/signup`; “Watch the film” anchors to the video. The video is muted, looping,
poster-backed.

### The source
“One upload. A month of moments.” Two wide source cards on paper with a
filmstrip of 3 vertical clips beneath each. Source labels: Podcast / Interview.
Show source duration and clip count. Link “See the full cut” → `/process`.

### The cut (in action)
Large source frame + a 6–8 card vertical clip contact sheet. Cards show real
thumbnails, duration, title, platform chips; hover lifts and shows a play glyph.
A thin “render queue” line: “6 clips ready · 00:41 total · captions included”.

### The loop (dark)
“RelatiV gets more you with every cut.” Central taste model with four orbiting
steps: See → Cut → Ship → Learn. A signal ledger on the right (Hook, Pacing,
Payoff, Voice) with hairline bars. Small `relativ-learns-5s.mp4` inset. This is
the memorable visual; keep the orbit restrained and readable.

### The scorecard
Bordered comparison table, RelatiV column highlighted in soft blue. Columns:
RelatiV, Opus Clip, Klap. Five rows. Footnote: public information, Dec 2026;
verify competitor capabilities. On mobile, stack each row as a small block.

### The eye
Split: annotated video frame (`relativ-brain-5s`) with CSS overlay tags
(“subject”, “scene cut”, “safe zone”, “on-screen text”), plus a text column.
Pull quote in Fraunces: “It doesn’t just hear the transcript. It sees the shot.”

### End notes
Left heading “Common questions.” Right `<details>` rows with hairline borders.
Five items from `FAQ_ITEMS`.

### Your turn
Wide ink/blue panel, “Your next thirty clips are already in the footage.” CTA to
`/signup` and `/plans`. Then the global Footer.

## Responsive / a11y

- Single column below `lg`; clip grids 2 columns on mobile, 3–4 on desktop.
- Text contrast AA on paper and dark sections.
- Focus-visible rings on links/buttons.
- `<details>` FAQ works without JS.
- `prefers-reduced-motion`: pause/disable orbit and video autoplay is acceptable
  if the poster communicates the content.
