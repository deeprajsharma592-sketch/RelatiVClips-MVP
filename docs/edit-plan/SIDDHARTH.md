# Siddharth's agent · Studio, motion and rendering

Read [the plan](README.md) and AGENTS.md. Begin with wave 0. Use a clean branch from Deepraj's shared SHA. If absent, inventory available components and report missing dependencies before writing. No production access needed.

**Own** frontend-next/src/app/edit/, frontend-next/src/components/edit-workspace/, Edit-specific frontend libraries and tests, remotion-renderer/ including CLI and catalog generation. Request Python, shared fixture and schema changes from Deepraj. Leave Clips Studio untouched.

1. **S0** Map entry point, workspace, Player, catalog, composition and export CLI. Verify which entries render. Build a typed adapter against Deepraj's fixture. Use local mocks until live responses pass identical tests.
2. **S1** Render the 12-second example. Order source → backdrops → hero text → person cutout → overlays → captions. Match Python whole-span matte checks. Recheck the charter's 250 px vs 22% vertical safe-zone discrepancy. Use platform geometry. Emit measured sidecar data. Compare Player and export at reveal boundaries and motion peaks.
3. **S2** Build upload, cancel, retry, degraded states and synchronized previews with one audio track. Compare Original, Quiet and Illustrated on identical words. Collapse redundant choices. Apply the Look without re-uploading. Keep keyboard access and existing visual language.
4. **S3** Make graphics selectable. Add transcript anchors, keyboard timing, simplify, replace, move, show speaker, lock, undo and scoped chat. Highlight affected ranges. Preserve playhead and selection through updates. Handle revision conflicts visibly.
5. **S4** Prioritize comparison, stepped path and screen magnification. Anchor motion to speech. Hold still for reading. Test low-motion export separately from reduced-motion UI. Add density, brand, saved Look, independent effects volume, timeline and export review. Keep generated catalog synchronized.
6. **S5** Independently review Deepraj's decisions for unsupported claims, excessive motion and missed emphasis. Test mobile and keyboard workflows. Provide exports and sidecars to Deepraj for independent sign-off.

Use Node 22 with installed dependencies from the repository root.

```bash
(cd frontend-next && npx tsc --noEmit && npx eslint src && npx vitest run && npm run build)
(cd remotion-renderer && npm run typecheck && npm test && npm run build && npm run test:render)
```

Return SHA, fixture version, test outcomes, preview/export comparison, local sample locations outside Git and precise backend requests.
