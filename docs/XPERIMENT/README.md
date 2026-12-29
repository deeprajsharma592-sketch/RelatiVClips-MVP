# XPERIMENT — Command Hub

**Building an AI streamer from zero to real traffic out of a Bangalore hostel room — every crash, clip, and win documented in public.**

- **Founder:** Deepraj (`relativclips.com`) — ex-streamer, building RelatiV and running XPERIMENT out of the same desk.
- **The Target:** Self-set goal of **"AI Streamer of the Year"** *(our own challenge)*.
- **The Angle:** Anyone can call an AI API. Generation is a commodity. **The moat is the story, the taste, and the audience watching it get built.**
- **The Aesthetic:** Raw Bangalore hostel diary. Dark, high-contrast, Ken Carson-inspired energy. Whiteboard scratches, terminal errors, late-night renders. Zero polished SaaS founder pitch slop.

---

## Non-Negotiable Operating Laws

> **Ship small daily. Ask before spending money or posting anything. Log every problem and win; each is episode material.**

1. **Ship small daily.** One concrete commit, clip, or stream loop test per day beats a 2-week "big launch" that never ships.
2. **Ask before spending money.** Default to `$0` local runs on the LOQ + M5 Mac. Get explicit approval before touching cloud credits or buying gear.
3. **Ask before posting anything.** Nothing goes live on X, IG, YouTube Shorts, or Kick until it clears the Pre-Post Gate in [`DEVLOG-TEMPLATE.md`](./DEVLOG-TEMPLATE.md) and gets a green light.
4. **Log every crash and win as episode material.** An RTX 5050 VRAM OOM, a broken mic take, or a 0-viewer Kick test is not a setback — it is tomorrow's 3-second hook.

---

## Production Kit Index

Open only what you need for today's block:

| Doc | What It Runs |
| --- | --- |
| [`DAY-1-DEC30-EPISODE.md`](./DAY-1-DEC30-EPISODE.md) | Tomorrow's (Dec 30) Day-1 60–90s X + 45s IG/Shorts script, shot list, and RelatiV `/edit/talking-head` edit blueprint. |
| [`30-DAY-SERIES-CALENDAR.md`](./30-DAY-SERIES-CALENDAR.md) | 4-week narrative arc (12 X episodes + Kick milestones) + 10 draft `/edit/faceless` story prompts. |
| [`AI-STREAMER-V1-BLUEPRINT.md`](./AI-STREAMER-V1-BLUEPRINT.md) | RTX 5050 8 GB + M5 Mac local AI streamer architecture, GPU lock with RelatiV LOQ worker, manual reply approval and tested audio controls, 4-week build plan. |
| [`DEVLOG-TEMPLATE.md`](./DEVLOG-TEMPLATE.md) | Daily 5-minute night logger, episode extractor, Pre-Spend Gate, and Pre-Post Gate. |

---

## Tomorrow Morning (Dec 30, 2026) — 95-Minute Quickstart

Run in this exact order. Do not skip Step 1 or Step 6.

- [ ] **1. Verify Numbers Box (5 min)**
  Open Cloudflare, analytics, Polar/Razorpay billing, and the engine ledger. Lock exact `[VERIFIED]` numbers in your notes before turning the camera on. If a number isn't verified, do not say it on camera.
- [ ] **2. Film Day-1 Episode (25 min)**
  Follow [`DAY-1-DEC30-EPISODE.md`](./DAY-1-DEC30-EPISODE.md). Set up iPhone 12 (Continuity Camera) + Fifine mic + whiteboard in the hostel room. Kill the bright "corporate" look — lean into dark high-contrast framing, raw delivery, real terminal/whiteboard proof.
- [ ] **3. Edit in RelatiV `/edit/talking-head` (20 min)**
  Drop camera footage into RelatiV's **Talking Head Edits** (`/edit/talking-head`): run local pause cleanup & base cut -> review taste-ranked directions (up to three local looks) -> lock captions & pacing -> export clean MP4 via browser-first **MediaBunny / WebCodecs** (`$0` render cost). Output both the **60–90s X cut** and the **45s IG/Shorts cut**.
- [ ] **4. Draft 1–2 Faceless Dogfood Reels in `/edit/faceless` (20 min)**
  Pick scripts from the [calendar](./30-DAY-SERIES-CALENDAR.md). Draft offline. Get spend approval before any potentially billable planning, images, narration or render. Paid TTS fallback defaults off. Verify deployment settings before use. Only browser encoding is local.
- [ ] **5. Start Week-1 AI Streamer Local Loop (20 min)**
  Start with mock chat on the Mac. Follow the [blueprint](./AI-STREAMER-V1-BLUEPRINT.md). A human must approve every complete reply before playback. Mute cannot recall buffered OBS output. Keep the LOQ idle for this experiment until the worker handoff is verified.
- [ ] **6. Log Day 1 & Stop at the Gate (5 min)**
  Copy [`DEVLOG-TEMPLATE.md`](./DEVLOG-TEMPLATE.md) into `docs/XPERIMENT/logs/2026-12-30.md`. Fill out wins, crashes, and tomorrow's hook. Run the **Pre-Post Gate** and **ask before posting anything or spending money**.

---

## Truth & Claims Guardrails

> **VERIFY BEFORE STATING**
> Do **not** quote any number below on camera, in captions, or in X copy until it is verified from the live source of truth and tagged `[VERIFIED]` in the day's devlog.

| Claim / Metric | Current Status | What's Conflicting / Why It's Flagged | Action Before Quoting |
| --- | --- | --- | --- |
| `~220,000` Cloudflare requests | **UNVERIFIED / MISLEADING IF MISLABELED** | Cloudflare HTTP requests != human visitors (bots, assets, and retries inflate requests massively). | Never call requests "users" or "visitors." State exact Cloudflare metric + timeframe only if verified. |
| `~3,000` real visits vs `4,000–5,000` peak quoted | **CONFLICTING** | Two different visit ranges are floating around without a single confirmed source. | Pull one canonical number from live analytics (with exact date window) before speaking it. |
| `2` paying users | **UNVERIFIED** | Needs live check against active billing. | Check live Polar / Razorpay dashboard before stating. |
| `₹9,000` engine figure | **AMBIGUOUS** | Unclear whether `₹9,000` is remaining balance or total cost spent. | Verify exact ledger/bank record before mentioning. |
| Hexfield / brand support | **WISH — NOT A DEAL** | Aspiration only. Zero contract, zero sponsorship, zero funding commitment. | Never imply a partnership, deal, or endorsement. |

### Hard Red Lines (Zero Exceptions)

- **NEVER claim "first AI streamer."** Neuro-sama (and others) already exist and proved the category. Claiming "first" gets you ratio'd instantly and destroys credibility. Own the real story: solo founder building an AI streamer in public out of a Bangalore hostel room on an 8 GB laptop GPU.
- **NEVER frame "AI Streamer of the Year" as an official award category.** Always state it as our **self-set target** / personal mission.
- **NEVER fake numbers, viewers, or deals.** Use “unavailable” when a count is missing.

---

## Reported Hardware & Unverified Credit Notes (Dec 29, 2026)

### Local Compute & Capture Rig (verify on device before quoting)

| Asset | Specs / Role | Shared Constraint / Notes |
| --- | --- | --- |
| **Lenovo LOQ (Ubuntu Server)** | RTX 5050 (**8 GB VRAM**), 16 GB RAM, Ryzen 7 250 | Shared with RelatiV homelab systemd units (`relativ-free-worker.service`, `relativ-residential.service`, `relativ-residential-tailscale.service`, `relativ-yt-health.timer`). Enforce the GPU lock in [`AI-STREAMER-V1-BLUEPRINT.md`](./AI-STREAMER-V1-BLUEPRINT.md) for cooperating jobs. The free worker needs separate coordination. |
| **M5 Mac + Secondary Monitor** | Primary dev, OBS / stream control, RelatiV `/edit/talking-head` & `/edit/faceless` | Runs browser-first **MediaBunny / WebCodecs** MP4 exports locally at `$0` render cost. |
| **Capture & Hostel Kit** | iPhone 12 (Continuity Camera), Fifine mic, whiteboard | Fast desk setup — keep camera mount and mic gain consistent so filming takes 25 min, not 2 hours. |

### Cloud Credit Ledger (Burst / Emergency Only)

| Provider | Reported amount, verify before use | Spend Policy |
| --- | --- | --- |
| **RunPod** | `$50.00` | Ask before spinning up any pod or serverless GPU job. |
| **Claude Console** | `$18.50` | Ask before running paid API loops; cap tokens. |
| **OpenRouter** | `~$10.00` | Ask before calling paid models; prefer local LOQ models first. |
| **JarvisLabs** | `$10.00` | Ask before provisioning instances. |
| **RelatiV `/edit` Exports** | `$0.00` | Browser-first MediaBunny / WebCodecs export — zero cloud render burn. |

**Local-First Spend Rule:** If it can run on the LOQ (RTX 5050 8 GB) or M5 Mac for `$0`, run it locally. Every dollar of cloud credit requires clearing the **Pre-Spend Gate** in [`DEVLOG-TEMPLATE.md`](./DEVLOG-TEMPLATE.md) first.
