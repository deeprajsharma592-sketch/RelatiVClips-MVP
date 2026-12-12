# Launch security status (2026-12-10)

Scope: the public-launch audit. This file records what is actually fixed in
the working tree, what remains, and the launch decision that follows.

## Fixed in this pass

| Area | Change |
|---|---|
| GDPR export/delete IDOR | `/users/{id}/feedback/export` and `DELETE .../feedback` now require a signed-in user who owns the id (or an admin). |
| Anonymous upload + path traversal | `POST /upload` requires a short-lived `t` ticket bound to a user; files land in `temp/uploads/<user_id>/`; `task_id` is regex-checked. |
| Local path traversal | `POST /process/local` accepts only files under the caller's upload directory (admins exempt). |
| Cache wipe | `/cache/*` is fail-closed behind the ops guard; `/tasks` and `/logs/*` too. |
| Stripe webhook | Unsigned events are refused in production (`STRIPE_WEBHOOK_SECRET` required). |
| CORS | Next `/api/proxy/*` reflects only an explicit origin allowlist, never `*` with credentials. |
| Diagnostics | `/api/diag` requires `DIAG_TOKEN`; `/api/process-youtube` relay removed. |
| Rate limiting | Per-IP sliding windows on upload, process, transcript, auth, format, edit. |
| Format-copy SSRF | All format routes require auth; `reference_url` is YouTube-only; repo root removed from allowed source paths. |
| Cross-user media | `/status`, `/download`, `/thumbnail`, `/source-thumbnail` require the owning user (or a valid download token). |
| Docker image | `shared/`, `schemas/`, `framing/`, `director_skills/`, `director_tools/`, `judge/`, `editor/`, `templates/` are copied. Without these uvicorn crashed at import. |
| JWT | Placeholder secrets are rejected; production startup calls `ensure_secret()` and refuses to boot without one. |
| DB visibility | `/health` reports `db_available`; production startup hard-fails if the DB cannot initialize instead of serving 503s as "healthy". |
| Queue hardening | Durable jobs, duplicate-run guards, refunds on worker failure, queue-depth admission. See `docs/DURABLE-QUEUE.md`. |

## Closed in this pass (continued)

- **Edit studio** — every run now records `owner_user_id`; other users get 404.
  Start/approve/render verify the clip belongs to the caller, and renders are
  refused when the job did not reserve `enable_editing` (admins exempt). The
  repo root is no longer a valid `source_path`.
- **Social publishing SSRF** — schedule requests resolve to an owned clip or a
  URL on the configured R2/Supabase host. `_load_video_bytes` reads only
  `OUTPUTS_DIR` and refuses redirects.
- **Raw errors** — YouTube/local/edit/format/billing failures return a sanitized
  message; full tracebacks stay in server logs.
- **Razorpay plans** — `creator_pro`/`creator_premium` now carry the catalog
  credit grants (router is not mounted today; ready for the later switch).
- **Passkey RP ID** — allowlisted domains only; no `X-Forwarded-Host` trust.
- **Docs/OpenAPI** — `/docs`, `/redoc`, `/openapi.json` are disabled in production.

## Still open

1. **Admin WebAuthn errors** — a few 400/401 responses still include the raw
   crypto exception string. Cosmetic, admin-only.
2. **Residual edit path scope** — an owned `clip_id` may reference any file
   under `TEMP_DIR`/`OUTPUTS_DIR`. UUID paths make guessing impractical, but a
   formal per-task directory check is the next hardening step.
3. **Rate limiter is per-process** — correct for the single EC2 box; move to
   Postgres/Redis before adding API replicas.

## Deploy blockers outside the code

- The working tree is dirty and `backend/pipeline/job_handlers.py` is
  untracked. `deploy/aws/deploy.sh` pulls `RelatiV_Piv` and aborts on tracked
  changes; a clone will not contain untracked files. Commit and push before
  deploying.
- `.env.server` must set a real `JWT_SECRET`, `DATABASE_URL`, `COOKIE_SECURE=true`,
  `PUBLIC_BACKEND_URL`, `CORS_ORIGINS`, `STRIPE_WEBHOOK_SECRET`,
  `POLAR_WEBHOOK_SECRET`, `POLAR_GO_PRODUCT_ID`, `POLAR_PRO_PRODUCT_ID`,
  `POLAR_MAX_PRODUCT_ID`. Point Polar's webhook at
  `https://<api-domain>/api/v1/billing/polar-webhook` and buy one real test
  plan to confirm credits land before opening checkout.
- YouTube IP reputation must be tested from the new EC2 IP before signups open.

## Launch gate

Code-side P0s from the audit are closed. The remaining gate is operational:
deploy the box, verify a real job end to end, and run the restart-recovery
drill. After that, an invite-only beta is defensible; open signups should wait
for the two hardening items above plus one week of queue monitoring.

