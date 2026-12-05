# Clip pipeline launch blockers — 2026-12-05

Observed server job: `2359ac7d-6d0a-49f5-9f2f-718e4a67f062`, source `XJBm88g-e8Q`.

## Required behavior

1. Keep the next clip moving through download/preparation while another renders. Publish completed clips immediately. Show progress against the requested count: **1/3 done**, with each remaining clip's stage. Concurrent workers already exist; selection returned only one clip in this job, so there were no other clips to process.
2. Honor the requested three clips by selecting enough distinct, complete stories when the source supports them. If fewer can be produced, explain the shortfall and show **1/3 delivered — partial completion**, not unqualified success. Preserve requested, selected, rendered and failed counts separately. Do not manufacture duplicates to fill the count.
3. Paid motion graphics must reach the delivered video. This job's framing path failed with `h264_nvenc: OpenEncodeSessionEx failed: unsupported device`, then used legacy FFmpeg. Add a supported encoder fallback that preserves the editing path; verify the resulting video visually. Do not treat a basic fallback render as successful paid editing.
4. Regular users pay for delivered clips and delivered editing only. Refund missing clips and any editing surcharge when motion graphics fails. Current settlement refunds missing clips but uses the requested editing flag, not the actual render outcome. Add outcome-based settlement and test balance refresh in the UI.
5. Admin accounts have unlimited credit access and no deductions. Existing server billing bypasses charges for admins/allowlisted emails. Display **∞ Unlimited** in the dashboard; verify admin account identity and queue/entitlement behavior in a live session.
6. Motion graphics/editing surcharge is **50 credits per clip**, reduced from 100. Base generation remains 200: an edited clip costs 250, and three edited clips cost 750 for regular users.

## Changes in this working tree

- Updated backend price, pre-generation UI copy/totals, and billing tests to 50 credits.
- Added an admin billing test and the dashboard unlimited label.
- Remaining pipeline, partial-completion UI, render fallback and outcome-based billing work above is still open. These changes have not been deployed.
