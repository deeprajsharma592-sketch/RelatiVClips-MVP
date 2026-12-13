# RelatiV production launch: Azure + RunPod

Prepared 2026-12-12. Target: Monday 2026-12-14, Asia/Kolkata.
This is an execution plan, not a certification that production is ready.
It supersedes provider recommendations in CLOUD-DEPLOY-PLAN.md where they
conflict with the user's latest Azure + RunPod decision (using $100 student credit). Preserve existing unrelated
working-tree edits; do not deploy a moving checkout.

## Outcome and launch boundary

Public website and capped processing access. Authenticated upload, generation,
review, download, and feedback must work. Keep unverified publishing and
marketplace functionality disabled. Checkout stays disabled until webhook,
credit reconciliation, and refund tests pass.

No promise of high availability from one EC2 server. An accepted job must
remain accounted for after failure; explicit failure with correct refund is
preferable to unsafe automatic reruns. Production cutover requires the user's morning review. Prepare and test without
changing production DNS or routing traffic to the candidate.

## Findings verified in local source

- Queue specs persist, but dispatch/ownership remain single-process.
- Local upload recovery references a machine-local source path.
- RunPod Whisper submit/poll integration exists; its payload is base64 audio.
- Production rendering uses CPU encoding; a GPU does not automatically speed
  FFmpeg/Chromium rendering. Benchmark before changing encoding or hardware.
- AWS Compose/deployment scripts exist, but the working tree contains many
  uncommitted changes and required untracked modules.
- Local AWS credentials and AWS CLI were absent at inspection.
- No cloud account, credits, region capacity, or deployed state has been verified.

## Execution log (2026-12-12)

- Local queue/store/feedback suite passed:
  `.venv_edit/bin/python -m pytest backend/tests/test_durable_queue.py backend/tests/test_fcfs_queue.py backend/tests/test_task_store.py backend/tests/test_feedback_system.py -q`.
- Tightened RunPod transcript normalization: real segment timings required,
  word timings retained and validated, language read from provider output.
  Plain-text-only endpoints now fail explicitly instead of fabricating timing.
  Endpoint selection must meet this contract before production activation.
- All 17 tests in `backend/tests/test_runpod_transcript_contract.py` passed.
- Secure AWS/RunPod credential request opened. Budget, region and cutover
  questions pending. No cloud resources provisioned or production traffic changed.

## Target topology

1. Retain existing frontend hosting and Supabase Auth/Postgres.
2. An Azure Linux VM hosts Caddy/TLS and the lightweight API. Restrict public ports to
   80/443; prefer restricted administration; never expose SSH to the whole Internet.
3. A separate CPU worker service executes download, orchestration, and CPU
   render work. Prefer a separate Azure VM worker when budget permits; a resource-limited service on the
   same host is a capped-beta compromise, not isolation from host failure.
4. RunPod serverless performs GPU transcription. Start max workers at one,
   minimum zero if cold-start measurements support the product wait time.
5. Move additional genuinely GPU-heavy stages only after profiling and tests.
6. Private object storage holds original uploads, transcripts, artifacts, and
   completed media. Reuse verified R2 if access exists; otherwise provision S3
   and implement/test its adapter. Do not pretend R2 configuration is S3 support.
7. Postgres holds durable jobs, claims, provider job IDs, credits, and metadata.

Do not start distributed pipeline workers until atomic claims and fencing pass
real Postgres tests. RunPod as an external transcription service does not need
to claim full pipeline jobs, but its submitted job ID must survive restarts.

## Access checklist

Deliver secret values only through request_secret private input. Never request
root passwords, personal Google passwords, cookie exports, or MFA recovery codes.
Check existing credentials without printing values before requesting duplicates.

### Azure (replaces the earlier AWS credential request)

- Use the Azure for Students subscription with the $100 balance. Verify the
  credit expiration, spending protection, eligible services and actual balance.
  Never upgrade the subscription or remove its spending limit automatically.
- Prefer a dedicated service principal with Contributor scoped to a pre-created
  `relativ-production` resource group. It needs tenant ID, subscription ID,
  application/client ID and client secret. Do not request account passwords.
- Contributor cannot grant RBAC roles. Preassign the required managed identity
  permissions, or request a narrowly scoped temporary role-assignment capability
  only when the concrete deployment requires it. Do not request Owner by default.
- Provision VM, disk, virtual network, NSG, public IP and monitoring inside that
  resource group. Runtime managed identity accesses only application secrets.
- Use existing private storage and registry if possible; account for any new
  registry, vault, logging, snapshot, public-IP and network-transfer charges.
- User prefers Mumbai: first check West India (`westindia`) SKU availability and
  student-subscription quota. Do not silently substitute another region.
- No Azure credentials or Azure CLI were found/verified during the latest audit.

### RunPod

- Dedicated API key with endpoint/template provisioning and job access supported
  by the provider. If permissions cannot be narrowed, keep broad access only
  for provisioning and rotate to the narrowest runtime key available.
- Existing endpoint ID if present; validate worker input/output contract.
- Confirm credit balance, paid top-up behavior, allowed GPU types/regions,
  maximum workers, and test/day spending ceiling before paid work.

### Existing services (only missing access)

- Supabase: project URL and restricted application DB credential. Schema
  migration access can be temporary. Auth service-role key stays server-side.
  A broad Supabase organization token is not needed for normal DB access.
- Storage: bucket-scoped read/write credential and endpoint/bucket identifier.
  Management permission is separate if a new bucket must be created.
- DNS: Cloudflare token scoped to the one zone, Zone Read + DNS Edit. Tunnel
  management only if an explicitly chosen download-agent design requires it.
- Frontend: project-scoped deploy/environment access, or existing authenticated
  CLI session. Avoid requesting organization-wide access by default.
- Registry/source: existing authenticated access preferred; otherwise fine-grained
  token for this repository/registry only. No unrelated repository permissions.
- LLM provider: project key with an explicit cap. No account-wide admin key.
- Billing/email: only credentials for services actually enabled at launch.
  Keep billing disabled if webhook/refund validation cannot be completed.

Record secret names/owners/rotation steps, not values. Do not bake secrets into
images, Git, user-data, shell history, tool output, or diagnostics. Remove
temporary credential files when setup is complete.

## Decisions required before external mutations

- Approved: $10 Azure initial provisioning/tests, $75/month operating target,
  credits only. RunPod balance $14, initial tests capped at $3, no paid top-ups.
  Verify Azure West India availability. Alerts alone are not hard spending stops.
- Confirmed existing relativclips.com domain. Backend: api.relativclips.com;
  retain current dashboard location. No production DNS changes before review.
- Approved initial video limits and user cohort, informed by benchmarks.
- Morning review before cutover is confirmed; no automatic cutover.
- Alert destination and person responsible for operational response.

Pending answers do not block code review, local tests, manifests, or runbooks.
They do block dependent spending and traffic changes.

## Work sequence

### A. Capture and test the release candidate

- Inventory changes and confirm the intended branch/release contents.
- Run queue/store/credit/access-control tests and frontend checks.
- Build a versioned image from reviewed contents; include untracked required
  modules deliberately. Record Git revision, patch inventory and image digest.
- Audit image dependencies, fonts, Chromium/FFmpeg, and startup readiness.
- Keep a known rollback image and backward-compatible schema migration.

Gate: clean targeted tests and a reproducible image; no claim of production
readiness based on tests using mocks alone.

### B. Implement job ownership and worker separation

- Add worker ID, claim token/attempt, lease expiry, and persistent provider job ID.
- Claim jobs transactionally in Postgres with SKIP LOCKED.
- Heartbeat and fence status/artifact/credit writes by active claim token.
- Remove startup-wide reconciliation based solely on local process memory.
- Make acceptance, credit reservation, and durable payload consistent.
- Separate API startup from worker startup; API reads durable status.
- Stage retry policy: reuse known provider job IDs; do not blindly resubmit
  paid work after ambiguous network timeouts. Bound retries and reconcile.
- Attempt-specific output paths; one authoritative final artifact manifest.
- Handle cancellation, expired leases, process-group cleanup, and refunds.

Gate: two workers race for one job; exactly one owns it. Kill a worker and
test expired ownership. A late old worker cannot finalize or settle again.

### C. Durable files and RunPod contract

- Upload sources durably before accepting work and hydrate worker scratch
  directories from object keys. Never serialize credentials in job payloads.
- Validate private storage, signed-link expiry, ownership, and lifecycle rules.
- Test actual RunPod output word timestamps, language, and duration against
  caption generation. Confirm endpoint payload limits before large base64 audio.
- Prefer bounded audio chunks or short-lived signed URLs where the endpoint
  supports them; keep source media private.
- Persist submit IDs, recover polling, classify terminal errors, and cancel
  jobs on timeout where appropriate. A local timeout does not stop cloud billing.
- Cap account concurrency and submission volume; set provider worker limits.

Gate: real GPU transcription produces correct caption timestamps; interrupted
polling does not submit a second chargeable job automatically.

### D. Provision a staging candidate

- Verify Azure tenant/subscription identity, region, student credit protections
  and approved resource limits before creating anything.
- Provision tagged resources, least-privilege roles, encrypted disks, registry,
  secrets, HTTPS, logs, and alarms using reproducible configuration.
- Use staging DB/storage namespace and test accounts. No production data deletion.
- Configure CPU/memory/disk limits, one initial pipeline slot, bounded waiting
  queue, upload duration/size limits, and pause-intake control.
- Create RunPod endpoint with a known image/contract and hard worker maximum.
- Start from a direct-upload fixture, then test permitted YouTube imports.

Gate: no laptop/homelab dependency for direct-upload processing; replacing the
worker retains files and job accounting. A residential download agent remains
an optional dependency only if explicitly chosen.

### E. Security, reliability, quality, and cost validation

- Two-account denial tests for status, downloads, source media, edits, feedback.
- Concurrent admission/credit tests and duplicate billing webhook tests.
- Provider 429/5xx, storage failure, database outage, full disk, worker kill,
  API restart, cancellation, and stale worker finalization.
- Representative short/long uploaded videos, captioned/noncaptioned sources,
  and supported language/style fixtures. Inspect outputs, not just HTTP status.
- Expected load and bounded overload: API remains responsive and admission
  rejects safely; every accepted job ends with accounted output or failure.
- Backup restore into an isolated database; exercise application rollback.
- Measure queue delay, stage time, memory/disk, RunPod cold starts, actual cost
  per run/export, and failed-attempt costs. No invented credit-to-job estimates.

Gate: record commands, results, image digest and residual limitations. Any
critical data isolation/accounting/recovery failure blocks public processing.

### F. Cutover and Monday rollout

- Follow approved cutover policy; lower DNS TTL where useful and preserve the
  previous origin. Do not rely on DNS reversal alone as a fast rollback.
- Drain old accepted jobs without allowing two incompatible dispatchers.
- Smoke-test auth, upload, progress, output download, and feedback via public URL.
- Enable a small cohort first; raise admission only after measured capacity.
- Enable payments only after verified signature, duplicate-event and entitlement
  tests; use sandbox first and explicit authorization for any real purchase.
- On critical failures: pause intake, preserve accepted jobs, roll back code,
  reconcile attempts/credits, and communicate status.

## YouTube caveat

Azure/RunPod datacenter IPs may be blocked; yt-agent is not a guarantee. Error
strings alone do not uniquely identify IP reputation, token, cookie, or expiry
causes. Test from actual deployment and record evidence. Do not promise that a
residential connection is always reliable. Direct upload remains the supported
fallback. Do not depend on third-party public download relays for private media.

## Overnight execution limits

The orchestration host must remain running and connected; user credentials
must not expire mid-setup. No claim of unattended work after execution stops.
Maintain a progress log of verified results and blockers. Do not weaken launch
gates merely to meet Monday. If external access is unavailable, complete local
implementation and deliver exact remaining commands instead of claiming deploy.

## Latest user decisions

- Azure $100 student credit is the primary compute runway; AWS provisioning is
  superseded. Keep RunPod for GPU work, Supabase and existing frontend/storage.
- Prepare and test only; user reviews before production traffic changes.
- Good UX is a requirement, but cannot be certified from VM specs. Measure
  API responsiveness during rendering, queue delay and RunPod cold starts.
- Confirmed existing relativclips.com; $10 initial Azure cap, $75/month target,
  $3 initial RunPod cap out of $14 balance. Credits only, no paid top-ups.
  $100 Azure credit is a finite total, not a monthly grant.
- Azure + RunPod secure access request opened; earlier AWS request is superseded.
  Provisioning awaits access. No cloud resources created by this execution yet.

## Implementation update

- RunPod read-only GraphQL authentication succeeded; no existing serverless
  endpoints were returned. No GPU jobs submitted, no resources created.
- The three values supplied in the AWS card have UUID format, not AWS key
  format. Correctly labeled Azure identity fields and client secret requested.
- Added Azure ARM candidate template, Ubuntu bootstrap and resource-limited
  Compose candidate under `deploy/azure/`. Compose config and shell syntax
  validation passed. Azure-side template validation and actual image build
  remain pending; local Docker daemon is unavailable.
- Candidate listens only on loopback and NSG allows only administrator SSH;
  it cannot replace the public origin without an explicit later configuration.
- Uploaded-video and edit-stage transcription now use the provider abstraction;
  they previously bypassed RunPod. Invalid provider names now fail explicitly.
- Focused RunPod contract/routing, upload, durable queue, FCFS and task-store
  tests passed. These are local tests, not cloud end-to-end verification.
- Distributed ownership, durable uploaded sources, full image build and live
  recovery/load testing remain open. Do not label this candidate production-ready.
