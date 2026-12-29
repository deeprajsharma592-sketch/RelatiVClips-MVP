# XPERIMENT — Day 1 Episode Blueprint (Dec 30, 2026)

| Field | Spec |
|---|---|
| **Shoot Date** | Wednesday, December 30, 2026 (late evening / 10–11 PM hostel window) |
| **Primary Deliverable** | **60–90s X (Twitter) Episode** — 9:16 master framed for 4:5 X feed safe zone |
| **Secondary Deliverable** | **45s IG Reels / YouTube Shorts Cutdown** — carved from the exact same shoot (zero extra filming) |
| **Total Time Budget** | **60–90 min end-to-end** (10 min room/light/mic · 25 min shoot + B-roll · 25–35 min RelatiV edit + cutdown · 10–15 min QC/log) |
| **Aesthetic Anchor** | **Raw Bangalore hostel diary × Ken Carson dark high-contrast energy** — crushed blacks, harsh single lamp + dark monitor glow, fast hard cuts, bass-heavy dark trap/rage bed tucked low under voice, stark white + crimson-red accent stamps |
| **Voice Rule** | Ex-streamer talking straight to lens at 11 PM with a whiteboard behind him. Quiet confidence, zero LinkedIn founder pitch, zero "I'm thrilled to announce" / "building in public journey" / "game-changer" slop. |

---

> ## 🚨 VERIFY BEFORE FILMING — HARD GATE (READ BEFORE PRESSING RECORD)
>
> **Do not say ANY unverified metric on camera.** Several numbers from prior notes conflict or mix bot traffic with real users. Check each source below before rolling — if you haven't checked it in the last 10 minutes, use the **Safe On-Camera Phrasing** column or cut the stat completely.
>
> | Metric / Claim | Verify Here (Before Rolling) | Safe On-Camera Phrasing If Unchecked |
> |---|---|---|
> | **`~220,000` Cloudflare requests** | Cloudflare Dashboard → HTTP Requests (includes bots, assets, JS chunks — **NOT** humans or views) | **NEVER call this users, visits, or views.** Skip on Day 1, or only show raw infra traffic if explicitly labeled "requests, not users." |
> | **Conflicting visit totals** | Use one analytics source, date range, timezone and named metric. Account records count registrations. | Omit visits entirely until verified. |
> | **`2 paying users`** | Polar dashboard + Razorpay dashboard + RelatiV admin billing ledger (confirm active paid status, not test checkouts) | Omit all paying-customer claims until confirmed. |
> | **`₹9,000` engine figure** | Personal bank/UPI + cloud/hardware ledger (**ambiguous**: is ₹9,000 remaining budget/balance OR cumulative spend/cost?) | **Drop from Day 1** unless verified as exact spend vs. balance on paper first. |
> | **"First AI streamer"** | **FALSE — DO NOT SAY.** Neuro-sama and other AI streamers already exist. | Never claim "first." If comparing, give a casual nod: *"Neuro-sama proved people will watch an AI stream. I'm building mine live from a Bangalore hostel room."* |
> | **"AI Streamer of the Year"** | Personal challenge only. | Always frame explicitly as a **self-set target / personal trophy** (e.g., *"my own trophy — AI Streamer of the Year, self-declared if we pull real numbers"*). |
> | **Hexfield / brand support** | **Wish, NOT a deal.** Zero sponsorship or partnership exists. | **Do not mention Hexfield as a partner, sponsor, or backer.** Never imply brand support. |

---

## 1. Visual Direction & Bangalore Hostel Lighting Setup

**Target look:** Ken Carson tour diary / *A Great Chaos* monochrome-contrast attitude translated to a real Bangalore hostel desk. No ring-light influencer glow, no pastel LED strips, no blurred studio fake-bokeh.

### Room & Lighting (5 Minutes)
1. **Kill the overhead hostel tube light.** Overhead fluorescent light flattens the room and turns concrete walls muddy grey. Leave it OFF.
2. **One hard practical key light:** Angle a single desk lamp 45° off-axis (left or right of camera, slightly above eye height). Let one side of your face catch sharp highlight and let the other side drop into deep shadow.
3. **Cold monitor rim/fill:** Keep the **M5 Mac + secondary monitor** dark (terminal, code, or dark `/edit/talking-head` canvas — **no blinding white browser tabs**). Screen glow should kiss the side of your jaw/shoulder without washing out the blacks.
4. **Whiteboard staging (off-axis background):** Place the physical whiteboard slightly angled behind your opposite shoulder — readable at a glance, not dead-center like a classroom lecture. Write in **thick black marker** before rolling (leave `DAY 1` to underline live on camera if using Hook #1):
   ```text
   DAY 1
   XPERIMENT
   ZERO -> AI STREAMER OF THE YEAR (SELF-SET)
   ```

### Camera, Framing & Dual-Platform Safe Zone (iPhone 12 Continuity Camera)
- **Test a vertical 1080×1920, 30 fps canvas** with the iPhone 12 at eye level. Inspect the actual Continuity Camera feed and crop in OBS. If it cannot supply the framing you need, record vertically on the phone and convert to H.264/AAC MP4 locally.
- **Why 9:16 with a 4:5 safe zone works for BOTH X and IG/Shorts:**
  - Preview both vertical playback and a center crop before approving either cut.
  - Keep **your eyes in the upper-middle third** and keep **the whiteboard text + on-screen captions inside the center 4:5 zone** (leave top 15% and bottom 20% clear of critical info).
  - Play the sample back on a phone before recording the full take.
- **Optional controls, only where available on this phone and capture app:**
  - **Center Stage:** `OFF` (prevents robotic drift and preserves hard-cut framing).
  - **Portrait Mode:** `OFF` (synthetic edge blur looks cheap against a dark hostel wall).
  - **Studio Light:** `OFF` (or test briefly at low intensity; prefer real desk-lamp shadow over software face brightening).
  - **Exposure:** Slightly underexpose (`-0.5` to `-1.0 EV` feel) so shadows crush cleanly to near-black instead of amplifying iPhone 12 low-light grain.

### Audio & LOQ Fan Discipline (Fifine USB Mic)
- **Placement:** 12–18 cm from your mouth, angled 30–45° off-axis (cuts harsh `P`/`B` plosives without blocking your face in frame).
- **Gain:** Adjust the available input gain so normal speech peaks around **`-12` to `-6 dBFS`** (never clipping red when you raise energy on a punchline).
- **LOQ fan nulling:** If the mic is cardioid, point the **rear (cardioid null)** of the Fifine directly toward the **Lenovo LOQ Ubuntu server (RTX 5050 8 GB VRAM, 16 GB RAM, Ryzen 7 250)**. A faint machine hum in the room adds raw authenticity; direct fan wash on the capsule ruins voice clarity.
- **10-second mic check:** Record 10 seconds speaking at full take volume + 3 seconds of silence. Listen back on headphones before shooting a single real take.

---

Before using any hardware lines, verify the exact GPU, VRAM, RAM and CPU locally. Omit unconfirmed specs from voice, titles and B-roll.

## 2. Cold Open Hooks (First 3 Seconds — Zero Throat-Clearing)

No *"Hey guys"*, no *"So today I wanted to talk about"*, no pausing after hitting record. Start mid-motion, mid-breath.

### Hook #1 — PRIMARY (Recommended): The Whiteboard Snap
- **Action:** Frame opens tight on your back/shoulder as the black marker squeaks hard underlining **`DAY 1`** on the whiteboard. Cap snaps shut. You spin straight into the dark lamp light.
- **Line (0:00–0:03):**
  > *"Day one. I'm building an AI streamer in this Bangalore hostel room — and I'm trying to take it from zero to real traffic live."*
- **Why it wins:** Instant tactile sound design (marker squeak + cap snap), immediate visual proof of environment, states the stakes in 2.8 seconds, and loops cleanly back from the Reels closer.

### Hook #2 — Alt A: The Humming Box
- **Action:** Hand taps twice on the lid of the humming Lenovo LOQ sitting on the hostel desk, camera cuts hard to your eyes lit only by the monitor and desk lamp.
- **Line (0:00–0:03):**
  > *"This laptop has 8 gigs of VRAM, a hostel Wi-Fi line, and I want to see if it can handle the model."*

### Hook #3 — Alt B: Respect the Blueprint, Raise the Stakes
- **Action:** Straight deadpan into the iPhone lens in stark shadow, slight push-in.
- **Line (0:00–0:03):**
  > *"Neuro-sama already proved people will watch an AI stream. Now let's see if an ex-streamer in a Bangalore hostel can build one from scratch."*

---

## 3. Beat-by-Beat Spoken Bullet Prompts — 60–90s X Primary Episode

> **Delivery Rule:** Do **NOT** memorize word-for-word like a teleprompter. Glance at the 2–3 bullets per beat, look straight down the barrel of the iPhone 12 lens, and talk like you're telling a friend on Discord at 11 PM what you're about to pull off. Target **72–85 seconds** total after pause-trim.

### Beat 1 · `0:00–0:04` — Cold Open Hook
- **Spoken bullet cues:**
  - Underline `DAY 1` on whiteboard, snap cap, turn to lens.
  - *"Day one. Building an AI streamer out of this Bangalore hostel room — zero to real traffic, all on camera."*
- **Visual / B-roll:** A-cam medium-tight on whiteboard → whip-turn into hard desk-lamp shadow.
- **Text stamp / caption:** `DAY 1` (giant stark white, `1` in `#E11D48` crimson) → rapid 2–3 word burst captions center-low.
- **Energy:** Sharp, immediate, zero smile-for-the-camera warmth. Straight into business.

### Beat 2 · `0:04–0:15` — Who + Hostel Reality
- **Spoken bullet cues:**
  - *"I'm Deepraj. Used to stream. Now I build RelatiV — an AI clipping and editing tool."*
  - *"No studio, no VC office, no team of ten. Just this hostel desk, an M5 Mac, a whiteboard, and a Linux box humming behind me."*
- **Visual / B-roll:** Quick 1.2s cutaways on nouns: M5 Mac + secondary monitor glow → Fifine mic → whiteboard edge → back to A-cam.
- **Text stamp / caption:** `BANGALORE HOSTEL // DAY 1` (small monospace top-left stamp).
- **Energy:** Grounded, matter-of-fact swagger. Don't complain about the hostel; own it like a battleground.

### Beat 3 · `0:15–0:32` — The Bet (`XPERIMENT` + Self-Set Target)
- **Spoken bullet cues:**
  - *"I'm calling it XPERIMENT."*
  - *"I'm not pretending I invented AI streaming — Neuro-sama already proved people show up for an AI with real personality."*
  - *"My target? What I'm calling AI Streamer of the Year. I set that target myself. Real live viewers, real clips moving on their own, built in public from zero."*
- **Visual / B-roll:** A-cam punch-in (`1.15x`) on *"self-set target"*; flash 1.5s macro shot of whiteboard line `ZERO -> AI STREAMER OF THE YEAR (SELF-SET)`.
- **Text stamp / caption:** `XPERIMENT` (white bold) · `SELF-SET TARGET` (red accent tag).
- **Energy:** Lock eyes on *"self-set target"*. Quiet conviction — like calling your shot before the game starts.

### Beat 4 · `0:32–0:52` — The Rig & Why It Might Break
- **Spoken bullet cues:**
  - *"Here's the actual rig — a Lenovo LOQ running Ubuntu on an RTX 5050 with 8 gigs of VRAM, 16 gigs of RAM, Ryzen 7."*
  - *"I'm starting with mock chat on the Mac. I have to approve every line before it speaks."*
  - *"Latency could spike. The voice could lag. The avatar could freeze mid-roast. That's the whole point — you're going to see every crash, every fix, and what it actually takes to keep an AI alive on stream."*
- **Visual / B-roll:** Low-angle B-roll of the Lenovo LOQ glowing/fans spinning in the dark (2s) → quick screen-recording flash of Ubuntu terminal / `htop` or systemd status (clean, zero secrets!) (1.5s) → snap back to A-cam.
- **Text stamp / caption:** `RTX 5050 // 8GB VRAM` · `16GB RAM // UBUNTU` (crisp red/white spec flashes synced to cuts).
- **Energy:** Slightly faster cadence on *"Latency could spike. The voice could lag."* Honest tension — stakes feel real when failure is on the table.

### Beat 5 · `0:52–1:12` — The Proof / RelatiV Moat
- **Spoken bullet cues:**
  - *"People think the moat is the AI model. It's not. Every model is open to everyone next week."*
  - *"The moat is the story, the personality, the chaos — and an audience watching the thing get built live."*
  - *"And every single episode, clip, and stream highlight from XPERIMENT is getting cut right inside my own product, RelatiV — starting with this video."*
  - *(Optional ONLY if verified in the box above: one clean factual beat on real verified visits/users. If NOT verified before filming, skip stats completely — the dogfooding proof hits harder than an unverified number.)*
- **Visual / B-roll:** 2.5s clean screen capture of `relativclips.com/edit/talking-head` showing your own raw timeline getting base-cut → back to A-cam dead-center.
- **Text stamp / caption:** `THE MOAT IS THE STORY` · `CUT IN RELATIV` (red pill badge).
- **Energy:** Drop the pace 10% on *"The moat is the story..."* so the philosophy lands heavy, then snap energy back up on *"starting with this video."*

### Beat 6 · `1:12–1:25` — CTA / Tomorrow's Deliverable
- **Spoken bullet cues:**
  - *"Tomorrow is Day 2 — I'm wiring up the brain and voice loop on the LOQ and seeing how fast it actually talks back to live chat."*
  - *"Drop a name or a personality flaw you want this AI to have in the replies. Follow if you want to watch it crash or take off."*
  - *(Hard cut to black on the last word — no awkward wave, no "thanks for watching.")*
- **Visual / B-roll:** Slow `1.08x` push-in on A-cam, monitor glow reflecting in eyes → hard cut to black with 0.6s end stamp: `XPERIMENT // DAY 1` + `relativclips.com`.
- **Text stamp / caption:** `DAY 2: VOICE + BRAIN LOOP` → `XPERIMENT // DAY 1`.
- **Energy:** Crisp, deadpan sign-off. Give them a concrete reason to reply (naming/flaw) and a concrete Day 2 deliverable.

---

## 4. 45-Second IG Reels / YouTube Shorts Cutdown Map

Edit the **X primary cut first**, duplicate the timeline (or export trims from the same raw take), and carve the **43–45s vertical cut** in under 10 minutes. Zero extra filming required — only record one 3-second **loop closer pickup line** during the same shoot.

| X Episode Beat | Reels / Shorts Action | Target Duration | What Stays / What Gets Cut |
|---|---|---|---|
| **Beat 1** (`0:00–0:04` Hook) | **KEEP 100%** | `0:00–0:03` (3s) | Whiteboard `DAY 1` marker squeak + spin to camera. |
| **Beat 2** (`0:04–0:15` Who + Hostel) | **TIGHTEN HARD** | `0:03–0:08` (5s) | Keep *"Ex-streamer in a Bangalore hostel, building RelatiV."* Cut the extra gear inventory line. |
| **Beat 3** (`0:15–0:32` The Bet) | **TIGHTEN** | `0:08–0:18` (10s) | Keep `XPERIMENT` + Neuro-sama respect line + **self-set target** ("AI Streamer of the Year — my own target"). |
| **Beat 4** (`0:32–0:52` Rig & Failure) | **TIGHTEN TO SPECS + RISK** | `0:18–0:28` (10s) | Keep LOQ RTX 5050 8 GB VRAM visual + *"Latency could spike, avatar could freeze mid-roast — you're seeing every crash live."* |
| **Beat 5** (`0:52–1:12` Moat + RelatiV) | **ONE-PUNCH LINE** | `0:28–0:38` (10s) | Keep *"Models are open to everyone. The moat is the story and chaos — and I'm cutting this whole run inside RelatiV."* |
| **Beat 6** (`1:12–1:25` CTA) | **SWAP TO LOOP CLOSER** | `0:38–0:44` (6s) | Drop long Day 2 explanation; end with the seamless loop pickup line below. |

### Seamless Loop Ending Cue (Record This 1 Pickup Line on Shoot Day)
- **Spoken loop line (`0:38–0:44`):**
  > *"Comment a personality flaw for the AI — tomorrow we wire the voice loop, so this right here is..."*
- **Cut precisely on *"...is"* (zero trailing breath) so IG Reels / YT Shorts auto-loops straight into `0:00`:**
  > *"...**Day one.** I'm building an AI streamer in this Bangalore hostel room..."*
- **Edit check:** Play the last 2 seconds into the first 2 seconds on repeat. Trim ±0.15s until the loop feels hypnotic, not choppy.

---

## 5. Single 25-Minute Shoot — Shot List & B-Roll Checklist

Set a 25-minute timer. Two clean full takes beat ten over-rehearsed robotic takes.

| Time Block | Shot ID | Camera / Source | What to Capture | Specs / Watch-Outs |
|---|---|---|---|---|
| **00–05 min** | `TEST-01` | iPhone 12 Continuity Camera + Fifine | 10s speech + 3s room tone check | Verify `-12` to `-6 dBFS` peaks, LOQ fan in mic null, dark crushed background, readable whiteboard. |
| **05–13 min** | `ACAM-01` & `ACAM-02` | iPhone 12 (9:16, 30fps H.264) | **2 full end-to-end A-cam takes** of Beats 1–6 (Hook #1 primary) | Stay inside 4:5 center safe zone. Pause 1s cleanly if you stumble and restart the sentence (base-cut will trim pauses). |
| **13–16 min** | `ACAM-ALT` | iPhone 12 (9:16) | **1 pickup clip:** Hook #2 / #3 (optional safety) + **Reels 6s loop closer line** (*"...so this right here is—"*) | Match exact lamp/head position so pickup splices invisibly into `ACAM-01/02`. |
| **16–20 min** | `BROLL-HW` | iPhone 12 handheld (9:16, dark moody) | 4 short 3–4s clips:<br>1. Macro black marker underlining `DAY 1` & `SELF-SET` on whiteboard<br>2. Lenovo LOQ dark angle (vent/status LEDs/fan hum)<br>3. M5 Mac + secondary monitor dark glow over-the-shoulder<br>4. Tight side angle of Fifine USB mic | Hold each shot steady for 3 full seconds. Underexpose slightly so highlights pop against black. |
| **20–25 min** | `SCR-01..03` | QuickTime / OBS screen capture (M5 Mac) | 3 short 5–8s screen clips (dark mode):<br>1. Clean Ubuntu SSH/terminal on LOQ (`nvidia-smi` showing RTX 5050 8 GB, or `systemctl status` — **no IPs/keys/env**)<br>2. `relativclips.com/edit/talking-head` canvas trimming your own clip<br>3. Redacted setup screen, labeled rehearsal | **OpSec first:** Close notifications, hide browser bookmarks bar, never show `.env`, tokens, cookies, or personal emails. |

---

## 6. Exact RelatiV Talking Head Edit Recipe (`/edit/talking-head`)

Use the local base cut, local look previews and browser export. Sign-in and server features can involve network requests. Skip free-form director requests, hosted transcription and cloud rendering without explicit approval.

### Entry Route
- **Production:** Go to `relativclips.com/edit` → click the **Talking Head Edits** card (`/edit/talking-head`).
- **Local dogfooding (`RelatiV-reels`):** Run `npm run dev` in `frontend-next` (Node 22), sign in at `http://localhost:3000`, and open `http://localhost:3000/edit/talking-head`.

### Step 1 — Import Raw Take (Local IndexedDB v1)
1. Drop your best `ACAM` **H.264 / AAC MP4** straight into `/edit/talking-head`.
2. Verify local playback and keep the original file as a backup.

### Step 2 — Instant Pause Trim (`Make base cut`)
1. Click **`Make base cut`** (Scissors icon).
2. Studio analyzes the audio waveform locally (`$0` API calls), removes dead pauses, and logs `Base cut · Removed X.Xs of quiet audio.` Full **Undo / Redo** stays intact.
3. **Quick cadence QC:** Scrub the first 3–4 cut boundaries. Make sure punchy hostel phrasing didn't clip the first consonant on `"Day one"` or `"XPERIMENT"`. Undo or nudge if needed.

### Step 3 — Compare local directions

Select a project type and try the taste note `restrained, clean, avoid focus blur, avoid letterbox`. Compare the available looks against **Base cut**. Choose the version that keeps the whiteboard legible. Check local scene titles, zoom and mute controls in preview. Keep frame sharing off and skip free-form Ask Riv requests.

### Step 4 — Captions & Dark Trap / Rage Audio Polish
- **Typography style (Ken Carson energy):**
  - Heavy uppercase sans, **2–4 words per burst**, positioned **center-low inside the 4:5 safe zone**.
  - Pure white (`#FFFFFF`) primary words + stark crimson red (`#E11D48` / `#FF1E38`) highlight on single punch words (`DAY 1`, `XPERIMENT`, `SELF-SET`, `8GB VRAM`, `STORY`). Zero rainbow karaoke glow, zero emojis.
- **Audio bed (honest engineering note):**
  - Studio's browser encoder (`encode.ts`) currently muxes your video + primary Fifine voice track cleanly (`AAC 160 kbps`), without a separate background music track layer yet.
  - Keep voice loud and upfront (`-14` to `-16 LUFS`), and tuck a copyright-safe dark trap/rage instrumental (heavy 808 sub, minimal hi-hats, zero vocals) at **`-22` to `-26 LUFS`** underneath using a 30-second post-export pass in FFmpeg (or quick B-roll/caption overlay pass if splicing `BROLL-HW` + `SCR-01..03`):
    ```bash
    # Optional 30s FFmpeg post-mix: normalize Fifine voice + tuck dark trap beat at ~-24 dB under voice
    ffmpeg -i relativ-export.mp4 -stream_loop -1 -i dark-rage-bed.mp3 \
      -filter_complex "[0:a]loudnorm=I=-15:TP=-1.5:LRA=9[v];[1:a]volume=0.07,afade=t=in:st=0:d=0.4[m];[v][m]amix=inputs=2:duration=first:dropout_transition=1[a]" \
      -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -shortest xperiment-day1-final.mp4
    ```

### Step 5 — Export Once & Verify A/V Sync
- **Default (`$0` Browser Export):** Click **`Export MP4`**. MediaBunny / WebCodecs (`encode.ts`) encodes locally in the browser (`H.264 avc` at 6 Mbps, 30 fps, `AAC 160 kbps`, capped to 1080×1920) with **zero server render cost**.
- **Cloud rendering** requires separate approval and a verified credit cap. Skip it for this local cut.
- **Sync check:** Play the exported MP4 end-to-end in QuickTime before touching X/IG/Shorts. Check the first 3 seconds (`DAY 1` marker squeak) and the last 3 seconds for any audio drift or frame freeze.

---

## 7. Pre-Post Verification & Ship Checklist

Complete every box before publishing **either** cut.

### Audio & Visual QC
- [ ] **Phone speaker + headphones check:** Voice cuts cleanly through tiny phone speakers; LOQ fan hum is barely audible texture, never competing with speech.
- [ ] **Dark contrast check at 50% screen brightness:** Face is readable in shadow; blacks aren't blocky compression mush; whiteboard text is legible.
- [ ] **4:5 Safe Zone check (X feed):** Preview thumbnail/first frame cropped to 4:5 — forehead, eyes, whiteboard, and captions stay uncropped.
- [ ] **Reels/Shorts loop check (45s cut):** Final word (*"...so this right here is—"*) snaps cleanly into `0:00` (*"Day one."*) with zero dead air.

### OpSec & Secret-Leak Sweep (MANDATORY on Every Screen Recording)
- [ ] Pause every `SCR-*` frame at full resolution: **zero** `.env` values, API keys (`RIV_JARVISLABS_API_KEY`, OpenRouter, Supabase), `cookies.txt`, `.residential_token`, private Tailscale/SSH IPs, personal phone numbers, or admin user emails visible anywhere on the M5 Mac or secondary monitor.
- [ ] Confirm macOS notifications / WhatsApp / Slack popups never flashed during recording.

### Fact, Metric & Claim Audit (Against the `VERIFY BEFORE FILMING` Box)
- [ ] Zero mention of `220,000` Cloudflare requests as "users" or "views."
- [ ] Any mention of site visits (`3k` vs `4–5k`), paying users (`2`), or `₹9,000` was **verified live** before filming — otherwise omitted.
- [ ] Zero "first AI streamer" claim (Neuro-sama acknowledged respectfully if referenced).
- [ ] "AI Streamer of the Year" is explicitly stated as a **self-set target**, never an official award.
- [ ] Zero implication of any Hexfield or brand sponsorship/deal.

### Governance & Devlog Handoff
- [ ] **Ask-before-posting / ask-before-spending gate:** Confirm no paid API/GPU/ad spend was triggered silently during editing, and confirm final copy/caption sign-off before hitting publish on X, IG Reels, and YouTube Shorts.
- [ ] **Log Day 1 immediately after shipping** in [`DEVLOG-TEMPLATE.md`](./DEVLOG-TEMPLATE.md) (record shoot duration, export path used, MediaBunny vs. FFmpeg friction, exact posted links, and Day 2 blocker list).
