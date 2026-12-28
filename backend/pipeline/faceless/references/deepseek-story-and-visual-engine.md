# DeepSeek V4.1 (`deepseek-v4.1-flash-1214`) · Story & Visual Excellence Engine

In Faceless mode, there is no human presenter carrying charisma on camera. **DeepSeek V4.1 Flash 1214** (`EDIT_GO_MODEL=deepseek-v4.1-flash-1214`) drives the entire pipeline from **premise → script → beat choreography → scene JSON → final video**. To produce top-1% viral retention instead of generic AI slop, run the 3-pass engine below.

---

## 1. Hard Anti-Slop Script Rules (Auto-Reject If Violated)

- **BANNED OPENERS:** Never start with *"Have you ever wondered..."*, *"Did you know..."*, *"Imagine a world..."*, *"In this video..."*, *"Let's dive in"*, *"Here's why..."*, or *"And here's the crazy part..."*.
- **MANDATORY `0.0s–1.7s` HOOK (Choose 1 of 4):**
  1. **Physical Anomaly in Medias Res:** Start inside an unbelievable concrete event (*"In 1974, a three-mile island bought a fleet of jets just to fly empty across the Pacific."*).
  2. **Immediate Consequence ("What Happens If"):** Drop the viewer straight into physical stakes (*"The instant this tiny screw loosens by two millimeters, the entire wing tears off in four seconds."*).
  3. **Broken Intuition Paradox:** State two verified facts that seem impossible together (*"This bridge survived hurricanes—and collapsed in a breeze slower than a jogger."*).
  4. **World-Rule Stakes (Storytelling):** Establish a high-tension constraint on frame 1 (*"In this town, nobody was allowed to turn on a porch light after midnight."*).
- **Show-Don't-Tell Clause Compression:** Every clause (`4–10 words`) must name a **concrete physical noun, number, or visual action** (`fracture`, `drain`, `circle`, `stamp`, `erupt`, `stack`, `fade`) that can literally be animated on screen. Cut abstract filler (*"basically", "actually", "interestingly", "incredible"*).
- **No Unresolved Mid-Video Sag:** Introduce a **First Twist / Escalation** by `12–23s`, tighten beat cadence (`3–5s` → `2–3s` → `1.2–2.0s` burst), and land an **ironic, emotional, or paradigm-shifting payoff** in the final `4–6s` (never end with *"Follow for more"*).

---

## 2. Three-Pass DeepSeek V4.1 1214 Generation Loop

Split **creative ideation** from **strict JSON compilation** so `deepseek-v4.1-flash-1214` never wastes JSON output tokens or falls back on safe clichés:

1. **Pass 1 · Divergent Angles (3 → 1 Selection):**
   - Given the user's topic/brief + `mode` + `language`, prompt `deepseek-v4.1-flash-1214` to pitch **3 radically different narrative angles**:
     - *Angle A:* Mechanism / hidden cause-and-effect
     - *Angle B:* Shocking economic / human irony
     - *Angle C:* Experimental / unconventional POV or micro-scale focus (e.g., tell a billion-dollar collapse from the perspective of a single receipt, valve, or pixel)
   - Score each on **Hook Curiosity (0–3s)**, **Visual Density (distinct scene per clause)**, and **Payoff Inevitability**. Keep only the sharpest angle.
2. **Pass 2 · Anti-Slop Script & Visual Beat Choreography:**
   - Draft the `35–55s` (`90–145 words`) or `60–85s` (`150–210 words`) spoken script formatted for natural TTS cadence (numbers written out cleanly, crisp punctuation pauses).
   - Map every single clause (`1.5–3.8s`) to a distinct visual beat with:
     - `world_state` (what changes physically in the 3D/2D/collage scene)
     - `camera_move` (`push_in`, `orbit`, `crane_pull`, `pan_track`, `macro_dof`, `whip_cut`) — **never repeat the same camera move or layout twice in a row**
     - `palette_shift` (explicit lighting/grade change at least every `3–5s`: e.g., teal → amber → cobalt → crimson → slate)
     - `hero_visual_anchor` (single focal 3D model, die-cut sticker, painting, map route, or chart — zero clutter)
     - `hero_text_group` (at most 1 giant number, rubber stamp, or label, plus clean captions)
     - `sfx_trigger` (`sub_drop`, `paper_flip`, `pencil_highlight`, `metallic_click`, `riser` — anchored to the exact twist or reveal frame)
3. **Pass 3 · Strict Schema Serialization (`reasoning_effort="none"`):**
   - After TTS + `timings.json` word alignment completes, call `deepseek-v4.1-flash-1214` (`reasoning_effort="none"`) with exact word IDs and millisecond boundaries to lock every animation trigger, cutaway, and sound cue onto the `30 fps` frame grid.

---

## 3. Visual Quality Bar ("So Good People Rewatch It")

Never settle for flat slides or static PNGs with Ken Burns pans. Enforce these per-mode visual standards before approving a render:

- **Depth & Layer Separation:** Every shot has minimum **3 depth layers** (foreground occluder/blur or atmosphere particles + midground hero subject/rig/map with grounded contact shadow + lit background/sky/blueprint desk).
- **Lighting & Finish:** Use subtle rim lights, directional shadows, soft glow/bloom only on semantic highlights (routes, active signals, stats), ACES-like filmic contrast (darks stay `8–12%` deep navy/charcoal, never dead flat `#000000`), and subtle film/paper texture.
- **Visual Hook on Frame 0 (`t = 0.00s`):** A moving camera + active 3D/2D subject must already be mid-motion on the very first frame.
- **Twist Drop Impact:** At the primary story twist (`12–23s`), synchronize a `0.45s` music pre-gap → sub-bass hit (`40–80 Hz`) → visual state transform + `2–4 frame` clarity hold so the reveal hits physically.
- **2-Pass Visual Critique Before Delivery:** Inspect extracted frames at `t=0s`, hook end (`t=2s`), every layout cut, twist drop, and payoff (`-2s`). If any frame looks empty, static, text-cluttered, or unmotivated, upgrade the geometry/lighting/camera and re-render before outputting.
