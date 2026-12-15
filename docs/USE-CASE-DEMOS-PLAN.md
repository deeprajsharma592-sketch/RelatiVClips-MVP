# Use-case demo pages — real clip rollout

Status: **all ten use-case pages wired** as of 2026-12-14 evening. 29 of 30
demo slots render a real clip and thumbnail; podcasters keeps one honest
"coming soon" slot until a solo episode is sourced. Every page falls back to
the gradient card if a reference stops resolving.

## Why this exists

The `/use-cases/*` pages were built with three demo slots each, but every slot
rendered a gradient card labelled “Placeholder” and “Video coming soon”. The
media & entertainment page is the first page that should show the product, not
the layout: real vertical cuts, real captions, real source attribution.

The goal is not to fork the demo library. The `/demos` gallery already has 15
curated source videos and 79 playable vertical previews. Use-case pages should
reference those entries, never duplicate or mutate the creator/video selection.

## What shipped on media & entertainment

**Update 2026-12-14 (evening): every page now ships real clips.** The six
remaining pages were sourced via the Monid YouTube queue below, processed
through the production pipeline on the render box (`scripts/demo_batch.py`:
18 clips, 3,600 credits, balance 4,400 → 1,000), synced with
`scripts/sync_demo_gallery.py` (97 gallery clips / 21 sources; previews
re-encoded locally at 432×768 and uploaded to `media.relativclips.com`), and
wired with the same reference contract. Commit `4fe89d0`.

| Page | Source(s) | Clips |
|---|---|---|
| Media & entertainment | E9P8rXGnzHc · NQ6gWHMvna8 · bASwlpgUBR8 | 3 real |
| Creators | tjfaAsbaayc · QGIY1frbVik · xWk9MP4ed-4 | 3 real |
| Livestreamers | EXbbK6FqAk8 · AhP7zqoNbe8 · psF4pveajSI | 3 real |
| Podcasters | xGoQcOIONVs · NQ6gWHMvna8 | 2 real + 1 honest placeholder |
| Advertisers | MpftE7RwQnM (Gymshark founder story) | 3 real |
| Real estate | s1Zt8lA8c7E ($10.98M oceanfront estate) | 3 real |
| Agencies | 4IOAbfXuv9s (The Futur HQ w/ Chris Do) | 3 real |
| Church | _w_bjzQ3yV0 (Sarah Jakes Roberts) | 3 real |
| Marketers | UlfniLzuwa0 (Neil Patel) | 3 real |
| E-commerce | Dlbv8VVBgnM (Switch 2 unboxing) | 3 real |

### Media & entertainment detail (shipped first)

| Slot | Source | Clip | Duration | Why it fits |
|---|---|---|---|---|
| 01 · Episode highlight | I Assembled The Asian Avengers! (ft. Kimchi & Ray) · 47:58 | `E9P8rXGnzHc_3_1893s` — “33 Years to Grow This Mustache” | 0:42 | Reality-show ensemble moment, bright event footage, burned-in caption, full-bleed vertical. |
| 02 · Celebrity panel | INDIA'S GOT LATENT S2 Bonus EP 4 · 34:09 | `NQ6gWHMvna8_3_1651s` — “Astrologer Guesses Marks from Birth Date” | 1:08 | Celebrity panel close-up; reads as an interview/panel clip without needing context. |
| 03 · Behind the scenes | Inside Nettspend’s Vans Half Cab Release in Los Angeles · 5:38 | `bASwlpgUBR8_1_108s` — “Best friend Laila is a fan” | 0:36 | Fan/BTS moment; documentary source, strong faces, authentic streetwear-release setting. |

Verified: all three local thumbnails exist under
`frontend-next/public/demo/<sourceId>/<clipId>.jpg`; all three
`https://media.relativclips.com/demo/<sourceId>/<clipId>.preview.mp4` URLs return
HTTP 200. The cards render no “Placeholder” or “Video coming soon” copy.

### Card behaviour

- Three portrait 9:16 cards in an editorial triptych. Card 2 is offset down
  (mobile/tablet use a horizontal snap rail).
- Real clip thumbnail, duration chip, index + slot label, category, cut count,
  clip title, source title and source duration.
- Hover on fine pointers: muted, looping preview loaded only on hover; poster
  remains underneath; one preview at a time. No preview on touch or with
  `prefers-reduced-motion`.
- Click/tap: native `<dialog>` player with the real vertical preview, source
  link, cut count, and “Watch all cuts” / “Make your own” actions.
- Card body and source link are sibling elements, not nested interactive
  controls. The source link goes to the existing `/demos/<sourceId>` page.
- If no clip reference resolves, the page falls back to the existing gradient
  grid. If only some resolve, the unresolved slots stay explicit “Demo slot”
  cards; nothing renders a broken video.

## Data contract

`frontend-next/src/lib/useCases.ts`:

```ts
export interface UseCaseDemo {
  title?: string;       // placeholder-only
  source?: string;      // placeholder-only
  tag: string;
  gradient?: string;    // placeholder-only fallback
  sourceId?: string;    // reference into the curated library
  clipId?: string;      // reference into the curated library
}
```

`frontend-next/src/lib/use-case-demos.ts` resolves references on the server and
returns a small serializable view model. The client gallery receives only the
fields it renders, so the 79-clip JSON never enters the client bundle.

Rules:

1. Do not edit `frontend-next/src/data/demoClips.json` to fill a page.
2. Do not rename, retitle or re-rank an existing source/clip for a page.
3. Referencing an existing clip is allowed; adding a new source is a separate
   curation task with rights/attribution review.
4. Every selected clip must have a local thumb and a remote preview returning
   200; never ship a card that 404s.
5. Prefer full-bleed vertical thumbnails. Avoid 16:9 footage letterboxed inside
   the 9:16 frame (blurred bars), broken caption crops, or clip art where the
   burned-in caption is cut mid-word.

### Also shipped: creators & livestreamers (commit `c5e654e`)

**Creators** — “Long uploads, already cut.”

| Slot | Source | Clip | Duration |
|---|---|---|---|
| 01 · Founder breakdown | How I Made $20M with AI in One Year · 16:44 | `tjfaAsbaayc_2_639s` — “What happened when Pulsia cut its price from $50 to $20?” | 0:39 |
| 02 · Video essay | Why the Internet is Dying. · 24:44 | `QGIY1frbVik_2_1221s` — “The AI medical advice problem” | 0:53 |
| 03 · AI explainer | Harvard Just Discovered AI Isn’t Actually Working · 14:27 | `xWk9MP4ed-4_3_294s` — “Does AI speed up coding?” | 0:46 |

**Livestreamers** — “Stream highlights, cut for the feed.”

| Slot | Source | Clip | Duration |
|---|---|---|---|
| 01 · Ranked session | Clix x Madison Beer · 16:16 | `EXbbK6FqAk8_2_739s` — “Nervous before the push” | 1:15 |
| 02 · Sub-milestone stream | JasonTheWeen Hits 100,000 Twitch Subscribers! · 15:14 | `AhP7zqoNbe8_2_156s` — “From college classes to 100K subscribers” | 1:12 |
| 03 · IRL stream | rakai is officially a lamb bro.. · 57:13 | `psF4pveajSI_1_2429s` — “Five jobs before the fame” | 0:41 |

All six previews and thumbnails verified HTTP 200; all six are full-bleed
verticals (the letterboxed `AhP7zqoNbe8_fill_*` / `_1_781s` crowd clips were
rejected for the blurred-bar treatment). Chromium CDP on the local production
build confirmed 3 cards, hover preview (`readyState 4`), modal playback,
`/demos/<sourceId>` links, Escape close and focus restore on both pages.

### Also shipped: podcasters — 2 real + 1 honest placeholder (commit pending)

| Slot | Source | Clip | Duration |
|---|---|---|---|
| 01 · Two-person interview | Joe & Matt Walsh Go Back and Forth on the Moon Landing Conspiracy · 14:54 | `xGoQcOIONVs_1_600s` — “Alone in the Universe” | 1:13 |
| 02 · Panel conversation | INDIA'S GOT LATENT S2 Bonus EP 4 · 34:09 | `NQ6gWHMvna8_2_401s` — “Praneet More's Insane Fitness Flex” | 1:15 |
| 03 · Solo deep dive | — | Placeholder gradient card, honestly labelled “Coming soon” | — |

A third podcast source is needed to fill the solo slot; shipping a forced
mismatch was rejected. The page copy states the third example is being sourced.

## Page-by-page fit

The existing library can cover some pages immediately. Others need a new
source. Do not force a weak fit just to remove a placeholder.

| Page | Current slots | Best existing material | Fit | Next action |
|---|---|---|---|---|
| **Media & entertainment** | episode / interview / BTS | `E9P8rXGnzHc`, `NQ6gWHMvna8`, `bASwlpgUBR8` | Strong | **Shipped** |
| **Creators** | founder / essay / explainer | `tjfaAsbaayc`, `QGIY1frbVik`, `xWk9MP4ed-4` | Strong | **Shipped** |
| **Podcasters** | two-person / panel / solo | `xGoQcOIONVs`, `NQ6gWHMvna8` | Partial | **Shipped — 2 real + 1 honest placeholder**; source a third podcast for the solo slot. |
| **Livestreamers** | ranked / milestone / IRL | `EXbbK6FqAk8`, `AhP7zqoNbe8`, `psF4pveajSI` | Strong | **Shipped** |
| Marketers | webinar / launch / customer story | `xWk9MP4ed-4`, `tjfaAsbaayc`, `QGIY1frbVik` | Partial | These are essays/creator videos, not campaign assets; source a real launch/webinar if possible. |
| Advertisers | founder / product / testimonial | `tjfaAsbaayc`, `mIq16gw7kQ4` | Weak | Needs brand/agency source footage with usage rights. |
| Agencies | weekly batch / launch / founder | `mIq16gw7kQ4`, `tjfaAsbaayc` | Weak | Needs client work or a permissioned agency case study. |
| E-commerce | product demo / UGC / founder | `bASwlpgUBR8` (Vans drop) | Partial | One strong drop/BTS clip; source a product demo or UGC review for the other two. |
| Real estate | walkthrough / neighborhood / agent | `CVh_dWt0KW0` (house) | Weak | Previews currently 404 and the content is entertainment, not a listing walkthrough. Source an agent walkthrough. |
| Church | message / testimony / youth night | none | None | Source a church/service VOD with permission. |

### Curation queue — sourced via Monid YouTube API (2026-12-14)

Candidates below were found with YouTube search (`litescrape /youtube/search`,
$0.00015/call) and verified public with video details (`everyinfra
/youtube/video`, $0.0006/call). Total Monid spend: ~$0.02. Every pick matches
the curation bar used for the shipped pages: recognizable channel, strong
on-camera energy, full-bleed vertical potential.

**Next step for each:** run the RelatiV pipeline (download → transcribe →
render 9:16 previews + thumbnails → upload to `media.relativclips.com/demo/<id>/`
→ add `demoClips.json` entries → wire `useCases.ts`). Clip selection from the
generated cuts stays a taste call.

| Page / slot | Video | Channel | Duration |
|---|---|---|---|
| **Real estate** · luxury walkthrough | [`s1Zt8lA8c7E`](https://www.youtube.com/watch?v=s1Zt8lA8c7E) — $10,980,000 Oceanfront Estate, West Vancouver | EV Exclusive | 10:33 |
| **Real estate** · second walkthrough | [`3dQtXFN52uQ`](https://www.youtube.com/watch?v=3dQtXFN52uQ) — Ultra-luxury tropical villa, Al Barari Dubai | Luxe List | 16:51 |
| **Real estate** · agent introduction | [`VT-j1HDo5gE`](https://www.youtube.com/watch?v=VT-j1HDo5gE) — Day in the Life of a Multi-Million Dollar Producing Realtor | Nicole Handy | 22:30 |
| **Church** · Sunday message | [`_w_bjzQ3yV0`](https://www.youtube.com/watch?v=_w_bjzQ3yV0) — Before God Sends You, He'll Interrupt You | Sarah Jakes Roberts | 24:59 |
| **Church** · testimony | [`zXlJOtD3EzE`](https://www.youtube.com/watch?v=zXlJOtD3EzE) — Brian Head Welch (KORN) Testimony | Praise on TBN | 5:48 |
| **Church** · second message | [`HHRllMZKmlc`](https://www.youtube.com/watch?v=HHRllMZKmlc) — God Can Restore Your Circumstances | Priscilla Shirer | 46:20 |
| **E-commerce** · product demo | [`Dlbv8VVBgnM`](https://www.youtube.com/watch?v=Dlbv8VVBgnM) — Ultimate Nintendo Switch 2 Unboxing | — | 14:31 |
| **E-commerce** · UGC-style review | [`-BwUyTrU9fo`](https://www.youtube.com/watch?v=-BwUyTrU9fo) — I Spent $40,000 to Unbox a Sealed Original iPhone | — | 13:24 |
| **E-commerce** · third slot | [`XBoOL5cuuTk`](https://www.youtube.com/watch?v=XBoOL5cuuTk) — Unboxing My ₹13 Lakh DESK Setup from Apple | — | 15:49 |
| **Advertisers** · founder story | [`MpftE7RwQnM`](https://www.youtube.com/watch?v=MpftE7RwQnM) — How I Started The UK's Fastest Growing Company: My Gymshark Story | Ben Francis | 13:46 |
| **Advertisers** · brand story | [`iXjhNZlqexs`](https://www.youtube.com/watch?v=iXjhNZlqexs) — How Liquid Death's Founder Started A $700 Million Water Brand | CNBC Make It | 10:22 |
| **Advertisers** · third slot | [`CQzvxR2i-3s`](https://www.youtube.com/watch?v=CQzvxR2i-3s) — We Built Olipop: A $20 Million A Month Soda Company In 5 Years | CNBC Make It | 10:50 |
| **Agencies** · agency tour | [`4IOAbfXuv9s`](https://www.youtube.com/watch?v=4IOAbfXuv9s) — Tour a Creative Agency: The Futur HQ w/ Chris Do | Butler Branding | 7:14 |
| **Agencies** · agency growth story | [`heeFzmAodTw`](https://www.youtube.com/watch?v=heeFzmAodTw) — INSIDE My 15 Lakh/Month Marketing Agency | Ishan Sharma | 14:04 |
| **Agencies** · client campaign BTS | [`NbDmqCxRMsU`](https://www.youtube.com/watch?v=NbDmqCxRMsU) — Behind The Scenes: Marketing Campaign for Sweetberry | Sean Azari | 4:42 |
| **Marketers** · webinar-style breakdown | [`UlfniLzuwa0`](https://www.youtube.com/watch?v=UlfniLzuwa0) — The Only Marketing Strategy That Is Working In 2026 | Neil Patel | 9:10 |
| **Marketers** · second breakdown | [`1cwwF9ILYSA`](https://www.youtube.com/watch?v=1cwwF9ILYSA) — Marketing & Sales Strategy for Service Based Business | Adam Erhart | 10:25 |
| **Marketers** · third slot | [`hXPALnu3Y6I`](https://www.youtube.com/watch?v=hXPALnu3Y6I) — The 8 Trends I'm Betting My Entire Marketing Strategy On in 2026 | Neil Patel | 15:20 |

Backups: `7v4RulDkr-o` ($85M NY Townhouse, 19:46), `hlU2X4hZu3c` (26-year-old
agent day-in-the-life, 13:40), `VCHTtCZ34Yo` (Marriage Restoration Testimony,
6:53), `tQL5OtuEYl4` (agency office tour, 8:35), `ctecjI3lKkY` (Kris Vallotton
sermon, 1:06:04).

### Curation order

1. **Podcasters solo slot** — source one solo-host podcast episode.
2. **E-commerce** — the Nettspend Vans drop is already used on media &
   entertainment and its alternate clip (`bASwlpgUBR8_2_252s`) has a broken
   oversized caption overlay on the thumbnail; source a real product demo and a
   UGC review instead.
3. Leave church, real estate, advertiser, agency and marketer placeholders until
   the right footage exists. A good page with two real cards and one honest
   “coming soon” beats three forced mismatches.

## QA

### Automated

- `frontend-next/src/lib/use-case-demos.test.ts` verifies that every real
  reference resolves, that `sourceId`/`clipId` mismatches fall back safely, that
  media & entertainment has exactly three unique playable clips, and that other
  pages remain on the placeholder path.
- `npx tsc --noEmit`, `npx eslint` on the touched files, and `npm run build` pass.
- Browser smoke test (Chromium CDP against the production build):
  - 3 cards, correct accessible names, no placeholder copy.
  - Hover starts the muted preview and leave clears it.
  - Click opens the dialog, loads the preview (readyState 4 in test), locks body
    scroll, and links to `/demos/<sourceId>`.
  - Escape closes the dialog and restores body scroll.

### Production verification — 2026-12-14

Commits `08b689d` (media & entertainment) and `c5e654e` (creators,
livestreamers) are deployed to `https://www.relativclips.com`. The production
HTML and Chromium CDP runs against the live pages confirm:

- 3 real cards on media & entertainment, creators and livestreamers; no
  “Placeholder …” / “Video coming soon” copy on those pages.
- Posters render from `/demo/<sourceId>/<clipId>.jpg`.
- Hover loads the muted preview (HTTP 200, readyState 4) and leave clears it.
- Click opens the dialog with the correct preview, title and `/demos/<id>`
  source link; body scroll is locked.
- Escape closes the dialog and restores scroll and focus to the card.
- `/use-cases`, the other seven placeholder pages, `/demos` and the demo detail
  pages all return 200.

### Re-check — 2026-12-15

All 29 referenced cards still resolve: local thumbnails exist and every
`https://media.relativclips.com/demo/<sourceId>/<clipId>.preview.mp4` returns
HTTP 200. The only placeholder copy left on any use-case page is the
podcasters solo slot.

### Azure candidate

The use-case pages are statically generated in `frontend-next` on Vercel. The
Azure candidate VM hosts the FastAPI backend, not this page. The deployment
check therefore has two parts:

1. Frontend: build + browser smoke test locally, then verify the Vercel
   production URL after deploy.
2. Backend: confirm `/health` reports `db_available: true` on the Azure
   candidate and that the page’s API-backed CTAs still resolve. Do not run a
   paid processing job just to prove a static demo page.

### Azure candidate audit — 2026-12-14

Verified read-only:

- VM `relativ-candidate` is running (`Standard_B2ms`, India South Central) with
  `relativ-azure-backend-1` healthy for ~5 hours, image `relativ-backend:2f5da09`.
- `/health`, `/ready`, `/api/v1/intake/counts`, `/docs` and
  `/api/v1/process/youtube/title` respond 200 through localhost/SSH. Protected
  upload/process routes correctly return 401 without a bearer.
- The NSG exposes SSH only; 80/443/9000 are closed. The backend binds
  `127.0.0.1:9000` only.

Blocked, not “ready”:

- The candidate shares the production Supabase database and the production R2
  bucket (`relativclips`). A real job would write production data and spend
  RunPod GPU money.
- No test Supabase credential/token is available in the repo. Legacy login is
  intentionally retired.
- `PUBLIC_BACKEND_URL` points at production `api.relativclips.com`, not the
  candidate, so local download tickets would be signed for the wrong origin.
- Residential downloader config is absent, `cookies.txt` is empty, and yt-dlp
  reports JS-challenge warnings. Full YouTube source download is unverified.
- Two authenticated local jobs on the candidate returned 0 clips. The cause is
  not diagnosed; a successful output has not been demonstrated.

Safe tests now: tunneled health/docs/title/401 checks and production static page
/asset checks. A real processing-job E2E requires staging DB/R2 isolation, a QA
identity, corrected public URL/residential config, and an explicit cost cap.

## Remaining polish

- Add 6-second, 480px hover teasers if first-hover cost on mobile networks is
  unacceptable (current previews are 3–8 MB full clips; posters show instantly).
- Add analytics events: `use_case_demo_preview`, `use_case_demo_open`,
  `use_case_demo_source_click`.
- Generate 720×1280 stills if the 540×960 source thumbnails look soft on large
  displays.
- Add previous/next inside the dialog when the same source has multiple cuts.
