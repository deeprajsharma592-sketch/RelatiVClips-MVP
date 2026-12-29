# XPERIMENT — Daily Devlog & Episode Extractor

> **Operating Law:** Ship small daily. Ask before spending money or posting anything. Log every problem and win; each is episode material.

## How to Use (30-Second Rule)

1. At night (takes **5 minutes max**), copy the template below into `docs/XPERIMENT/logs/YYYY-MM-DD.md` (or append to a running log file).
2. Write ugly, honest bullet points — no polish, no startup-speak.
3. **Never skip ugly days.** A CUDA OOM on the RTX 5050, a 0-viewer Kick test, or a botched mic take holds attention on X way better than a fake highlight reel.
4. Always fill out the **Episode Extraction Box** before closing your laptop so tomorrow morning's hook is already waiting for you.

---

## Copy-Paste Daily Entry Template

```markdown
# XPERIMENT Devlog — YYYY-MM-DD

- **Date:** YYYY-MM-DD
- **Day # / 30:** Day X / 30
- **Current Week Milestone:** Week X — <milestone from 30-DAY-SERIES-CALENDAR.md>
- **Mood / Hostel Energy (1–10):** X / 10

## 1. Shipped Today (Small Daily Win)
- Concrete commit / clip / stream test / script shipped:
  -

## 2. What Broke / Crashed / Embarrassed Me (Episode Material!)
- Exact error, OOM, audio glitch, bad take, or 0-viewer moment:
  -
- **Screen-recorded / photographed?** `[ ] Y` `[ ] N` (File path / clip ref: `...`)

## 3. Episode Extraction Box
- **3-Second Hook candidate from today:**
  > "..."
- **Visual proof asset (screenshot / clip / whiteboard):**
  -
- **Best format:**
  - `[ ]` X Episode (60–90s)
  - `[ ]` Reels/Shorts Cut (45s)
  - `[ ]` Faceless Story Spin-Off (`/edit/faceless`)
  - `[ ]` Raw X text + clip

## 4. Metrics & Telemetry (Verified Only)
> Rule: Tag every external/public number `[VERIFIED: <source>, <metric>, <window and timezone>, <checked at>]`. If not checked live, write `UNVERIFIED — DO NOT QUOTE`.

- **Kick:** Peak viewers: `...` | Chat messages: `...` | Stream duration: `...`
- **LOQ (RTX 5050 8 GB):** VRAM peak: `... / 8.0 GB` | End-to-end latency p95: `... s` | Worker drain, shared lock lifetime and handback evidence or N/A: `...`
- **RelatiV Outputs:** `/edit/talking-head` exports: `...` | `/edit/faceless` exports: `...` (MediaBunny/WebCodecs `$0` local)
- **Other Verified Numbers (only if checked live today):**
  -

- **Reply review:** approved / rejected / expired counts, unauthorized plays, local mute latency and recovery result: `...`
- **Timing:** draft / human review / approval-to-audio / delivery delay: `...`

## 5. Spend & Approval Log
- **Amount spent today:** `unknown until reconciled` *(target: `$0` local-first)*
- **Provider / Item:** `None` *(or RunPod / OpenRouter / JarvisLabs / Claude Console / Gear)*
- **Approved by:** `N/A` *(must be explicit before spending)*

## 6. Tomorrow's Single Small Ship Target (< 2 Hours)
- [ ] One concrete deliverable: ...
```

---

## Pre-Spend Gate Checklist (4-Point Check)

Run this before potentially billable planning, images, redraws, narration, clipping, cloud rendering or purchases. Verify actual balances. Paid TTS fallback defaults off. Check the deployment before relying on that default.

- [ ] **1. Local-first check:** Have you verified this cannot run for `$0` locally on the LOQ (RTX 5050 8 GB) or M5 Mac (including browser-first MediaBunny / WebCodecs exports in `/edit`)?
- [ ] **2. Hard cap set:** Is there an explicit max dollar/rupee limit on this exact run (e.g., max tokens, auto-stop pod timer, or fixed invoice)?
- [ ] **3. Clear output:** Does this spend directly unlock a concrete episode beat or AI streamer milestone that is blocked without it?
- [ ] **4. Explicit approval:** Did you ask before spending and get a clear **YES**? *(If not, stop.)*

---

## Pre-Post Gate Checklist (7-Point Check)

Apply the live checks before each broadcast and review the final cut separately before posting ANY video, clip, screenshot, or text post to X, Instagram Reels, YouTube Shorts, or Kick:

- [ ] **1. Claims verified:** Check technical claims against the exact build or device. Record sources for factual narration and label staged or illustrative footage. Every stat spoken or shown on screen is tagged `[VERIFIED]` from a live dashboard. Zero conflating Cloudflare requests with humans, zero unverified visit ranges, zero unverified paying-user counts, zero ambiguous `₹9,000` balance-vs-cost claims.
- [ ] **2. Zero secrets or hostel dox in frame:** Scanned every terminal, browser tab, and room angle for `.env`, API keys, `.residential_token`, `cookies.txt`, private DMs, IP/Tailscale leaks, or hostel room/address/roommate dox.
- [ ] **3. Hard claim guardrails passed:**
  - Zero **"first AI streamer"** claims (Neuro-sama exists).
  - **"AI Streamer of the Year"** framed explicitly as a **self-set target** (not an official award).
  - Zero **Hexfield / brand-deal** claims (it is a wish, not a deal).
- [ ] **4. Audio, captions & export verified:** Fifine voice audio is clean (no clipping, intelligible over room noise), captions are legible inside X / 9:16 safe zones, and the MediaBunny / WebCodecs MP4 played back cleanly start-to-finish.
- [ ] **5. Supervised playback verified.** A human approved each exact reply before synthesis and playback. Rejected, expired or disconnected replies stayed silent. Tested panic mute and re-arm on the program mix. Mic mute alone cannot stop TTS, and OBS delay can still deliver buffered material. Reviewed the recording for leaks.
- [ ] **6. Tone check:** Feels like a raw Bangalore hostel diary — dark, high-contrast, honest, zero SaaS pitch fluff or fake hype.
- [ ] **7. Explicit approval confirmed:** Asked before posting and received a clear **YES** to publish. *(If not, keep in drafts.)*
