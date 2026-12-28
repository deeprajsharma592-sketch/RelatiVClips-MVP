# Faceless · 5 Selectable Modes Spec (`1080 × 1920` @ `30 fps`)

Synthesized from the reference blueprints in `Viral Shorts Toolkit with Free DeepSeek/Skills`.

---

## Mode 1 · `map_explainer` (3D Map & Mixed-Media Desk)
- **World Modes:** (A) Full-bleed photographic satellite/relief plate (`#062B3A`–`#0A3A48` teal ocean, drifting cloud layer, red marker halo), (B) Physical map slab on cobalt blueprint desk (`#0B5CC8` with `36–48 px` `8–12%` white grid, `20–30°` tilt, `10–16 px` warm-white border), (C) 3D cutaway interior room.
- **Colors:** Cobalt `#0C57BE`–`#0F64D2`, Data Navy `#0E1B2E` / `#062A44`, Marker Yellow, Money Lime `#C9F24D`–`#E6FF2E`, Stamp Red `#E6392F` (`-4°` to `-8°` rotation).
- **Stickers & Actors:** 3D map/props get **no ink outlines**; 2D humans get `6–9 px` dark-brown (`#241812`) contours + flat cel; photographic cutouts get `10–18 px` white die-cut border + soft drop shadow.
- **Typography & Captions:** All-white bold sans (`Helvetica Neue` / `Inter` `800`, `64 px` at `1080w`, `8–9 px` dark outline) at `y ≈ 73%`; max 1 hero text group per beat.
- **Motion & Cuts:** Silky camera ease `0.78 * smoothstep(x) + 0.22 * x`, slow `3–7%` push; hard cuts masked by calm soft-focus zoom blur (`0.5–0.7s` total, `3–7%` zoom spread, no cut whooshes).

## Mode 2 · `parallax_story` (2.5D Ink-Wash Storytelling)
- **Architecture:** Split every shot into **Foreground** (blurred occluders/frames) → **Midground** (expressive ink-outlined characters/props) → **Background** (painted environment/sky) on distinct Z-depth planes for real parallax camera moves.
- **Palette & Finish:** Warm sepia, muted teal, burnt ochre, crimson accents; watercolor/gouache paper grain; dramatic warm-vs-cool rim light, drifting atmosphere (snow, dust, lantern flicker), soft vignette.
- **Pacing:** `0–3s` instant high-stakes hook; `1.5–2.5s` visual escalation beats; character consistency across scenes; punchy ironic/triumphant twist.

## Mode 3 · `3d_explainer` (PBR Cutaways & Noir Dioramas)
- **Two Sub-Variants:**
  - *Clean Physics / "What Happens If" (Zack D. style):* Stylized tactile PBR geometry (smooth bevels, matte plastic/wood/metal/organic), translucent X-ray shells, glowing force/signal indicators, shallow macro DOF, `35–55s` ultra-tight hooks, `1–3` word pop-in captions.
  - *Noir Investigative Diorama (Fern style):* Stylized faceless 3D figures in uncluttered architectural dioramas (offices, server rooms, ports), dark tactical maps with glowing arcs, monospace dossier tags (`DATE // LOCATION // FILE`), chiaroscuro sodium-vapor/midnight lighting.
- **Rendering Gate:** Zero mesh interpenetration or floating feet; ACES filmic tone mapping; shadow contrast readable (never crushed to pure `#000000`).

## Mode 4 · `editorial_collage` (Vox Mixed-Media & Data)
- **Visual System:** Tactile cream/off-white paper & newsprint grounds or dark-mode data slate; Vox yellow highlighter swipes/underlines (`#FFF200` / `#F5D800`); animated bar/line/timeline charts; map zoom-ins with dotted route paths; archival document quote callouts.
- **Typography:** Editorial headline serif (`Playfair Display` / `Georgia`) + crisp data sans (`Inter`) + monospace (`JetBrains Mono`) for source/date tags.
- **Motion:** Snappy editorial ease-out (`0.16, 1, 0.3, 1`) + subtle `8–12 fps` posterize-time tactile feel on paper cutouts; paper-rip/slide/match-cut transitions.

## Mode 5 · `roblox_story` (Blocky 3D Storytime)
- **Character Rigs:** Articulated blocky torso, pivoted arms/legs, beveled head, swappable dynamic 2D Canvas facial expressions (shocked, determined, sad, smirking), faction color-coding (e.g., Blue vs. Orange).
- **Sets & Camera:** Modular low-poly/blocky town sets, faction banners, establishing wide → over-the-shoulder confrontation → tight dramatic face push-in → sprint tracking shot → low-angle climax.
- **Hooks & Captions:** Cold-open world-rule hook (`0–4s`: *"In this town, you're either X or Y…"*), `2–4s` beats, bold pop-in word-by-word captions, dramatic risers/hits.
