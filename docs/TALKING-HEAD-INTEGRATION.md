# Private Talking Head integration

Base `7a3d7ec8` (origin/main at the January 2 check). The selected engine, router, editor, fonts and tests match `440ec393` from feat/reels-first-cut, apart from two trailing blank lines. Main retains its owner lookup, existing recording handoff, Clips dashboard, Studio, auth helpers and upload proxy. Only unified session mutations get the longer proxy deadline. Take selection in the shared take editor also changes, so run its regression tests.

## Evidence and limits

The isolated production build passed TypeScript, focused ESLint, 670 frontend tests and 112 focused backend tests. The backend suite used simulated provider failures and real process exits. A separate loopback FastAPI harness mounted the auth and unified routers with local PostgreSQL, local Supabase Auth and a private owner-scoped POSIX store. Two confirmed test accounts created concurrent server edits through the Next proxy using existing Flash credits. Both could read their own media, sessions, jobs and exports. Cross-owner requests returned 404. Stale approvals returned 409. Concurrent approved retries reused the same jobs. Switching test requests to the previous isolated backend at 6be79a98 and back preserved owner isolation and byte-identical downloads.

The integrated page still calls main's founder-only playgroundAccess. Both isolated test identities therefore see the invitation screen even though the API cohort permits them. Signed-in real browser verification used the feature frontend with the existing private cohort configuration. Verify the integrated UI with a permitted confirmed founder account before rollout. Never mint a founder identity or disable the gate for a test.

## Cloud staging and rollback

1. Obtain the authorized private staging origin, confirmed test principals accepted at both layers, previous image identifiers and a private persistent volume. Keep production credentials, traffic and tunnels separate.
2. Verify the API startup runs the unified recovery hook, set UNIFIED_EDIT_STORE_DIR to the shared mount, and test exclusive advisory locking across replicas and atomic renames. Drain pending work before changing images. Keep the last known images and a snapshot of private state.
3. Route BACKEND_BASE_URL to staging only. Keep the beta gate enabled. Confirm anonymous 401, denied cohort 403 and owner separation. Connect a serialized private Qwen endpoint. Keep the default 15-second lock budget and 170-second total analysis budget. Check queue and inference timing on the host that acquires the GPU lock.
4. Run the private signed-in runner from the feature checkout against staging. Verify speech, frames and claims against decoded downloads. Repeat concurrent jobs, stale approvals, worker exits and retry checks. Reconcile unknown planning outcomes with the provider before any replay.
5. On failure, pause intake and drain the isolated candidate. Restore the paired previous images against the same compatible data, confirm permissions, hashes, downloads and pending jobs, then resume only after checks pass. Revert the integration commit to remove this editor from the branch. No production changes are part of this procedure.
