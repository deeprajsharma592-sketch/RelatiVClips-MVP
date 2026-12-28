# TH1 · Visual sourcing and composition

## Decide what must be visible

Before planning a run, finish this sentence in the board notes. “At [word] the viewer needs to see [specific change] because [claim].” If the shot could accompany any sentence in the clip, discard it. Use one primary source per beat.

1. **Evidence.** “This is the upload that grew” needs that upload, “here is the switch” needs the actual UI state. Find the exact claim in the original, then creator uploads or owner-scoped vault. Preserve origin and date. Public metadata, search thumbnails, stock people and generated imitations cannot stand in for it. Missing evidence → portrait with the original claim, flagged for review. If the speech depends on pointing at an unseen detail, ask for that asset or cut the entire dependent clause without changing meaning.
2. **Mechanism.** “We turn a conversation into a commitment” needs a transformation. Build a neutral chat bubble, retain its text baseline, extend a connector on the verb, resolve a calendar and checkmark on the noun. Do not invent a product screen or actual date. No footage lookup.
3. **Illustration.** For a concrete physical action, prefer another shot from the creator. Then search a curated, commercially cleared library. Query subject + action + framing, e.g. “courier scans parcel label, close side view, no readable address”. Reject mismatched location, branding, watermarks, unrelated reactions or decorative laptop footage. Never present stock as an actual customer or result. No paid search or generation by default.
4. **Personal stakes.** A confession, objection, joke or decisive conclusion often needs the original eyes, pause or gesture. No overlay required.

## Proposed server path

- Split uploaded media into shots. Sample the beginning, middle, end and action peaks. Record source in/out, OCR, object/action tags, readable focal rectangle, visible identities, orientation, duration and owner. Inspect motion before accepting a still-derived match. Deduplicate near-identical shots. Never use another crop of the same speaking face as evidence.
- Retrieve by transcript clause and visuals. Filter owner, permitted use, expiry and privacy before ranking. Store provider ID, origin, license snapshot, attribution, and allowed export use in a server ledger. Strip personal data from third-party queries. A discovered link is only a candidate. Monid's free YouTube metadata and transcript tools can locate a relevant timestamp. They do not supply a cleared media file. Request the creator's authorized original or use a different visual.
- An editor or trusted ingest service verifies the visible action and assigns canonical tags. For real proof bind an exact evidence ID to the approved source range. Pretrim the approved segment beginning at the action, mute its audio, and stage a separate owner-scoped asset. Do not pass paths, provider URLs or raw credentials to the model. Revalidate permissions at export.
- Run scripts/select_media.py on a **trusted, job-scoped** shortlist as shown in media-example.json. It checks exact tags, evidence identity, duration and approval, then prefers source over vault over kit over licensed illustration. This is an offline decision aid. It neither retrieves files nor verifies licenses. Catalog durations describe the pretrimmed, usable segment. Never accept catalog flags from the model. For an unmatched request use its fallback and replan before validation.
- Give the planner only selected IDs in assets and a trusted description of what each shows, allowed beat, purpose and duration. Never let it fetch or invent assets. Bind the returned plan to the shortlist with the optional third argument of check.py. Re-run selection after changing timing. For multiple previews, prepare a single authorized montage ID or simplify to one example. A register of IDs alone cannot check visual correspondence.

## Editorial recipes

| Spoken intent | Build | Preserve | Finish |
|---|---|---|---|
| Show a document | Frame the full page for orientation, crop to the relevant paragraph | One context line and actual source text | Hold through the last important word |
| Demonstrate a tool | Begin just before the click, reveal the changed state | Cursor target and result together | Stay through confirmation, then remove the inset |
| Contrast examples | Align two matching crops or sequence them at one fixed position | Same scale and comparison axis | Emphasize only the difference |
| Explain an audience | Duplicate the user glyph into a grid or rings | One fixed reference person | Light the affected subset only. Never imply an unsupported percentage |
| Explain conversion | Transform a group into a selected subset | Center and motion direction | Resolve the selected group into one outcome |
| Trace a workflow | Use original UI evidence only for the demonstrated step, procedural icons elsewhere | Same line and spatial order | Settle on the output before portrait |
| Illustrate a mental model | Use a licensed cutout or original drawing | Consistent monochrome lighting | Reveal one causal relationship. Skip generic brain loops |

Keep the speaker visible except for a deliberate insert per footage.md. On board layouts place evidence in the diagram area. Use contain for screens, then a deliberate detail crop, never blind cover. Scale for actual text legibility, crop out identifiers and check first/middle/last frames. Allow time to read the highlighted excerpt. If a shot is too short, shorten the excerpt or choose portrait. Never loop a click or reverse a transaction. Keep all secondary audio muted.

## Integration boundary at c9a13723

The existing brief.broll transports up to six staged IDs with clip-relative t0/t1 and pip or fullscreen. edit_access.sanitize_broll filters inputs, edit_render resolves owner access, and the renderer reads meta.style_overrides.broll_cutaways. This path uses MediaVideo and a fixed 944 × 640 cover crop at (68,160) for pip. It can overlap a TH1 headline. Never silently convert a TH1 slot into that crop or fullscreen. A dedicated contain-aware diagram slot with image/video dispatch, per-shot focal crops and speaker alpha is still needed. Precompose stills as muted video only when the target slot supports that framing. Keep procedural beats out of the six media slots. For more real inserts, replan or group compatible shots before building a brief. Never silently truncate.
