# Azure candidate deployment

Current production API and premium worker run on Azure. The provisioning notes below
describe initial setup. See the root AGENTS.md for the current network and worker roles.

## API-only publishing releases

Optional `API_IMAGE` pins the API separately from `BACKEND_IMAGE` (the premium workers).
When set, update it explicitly on subsequent API releases. Verify both tags with
`docker compose config --images` before applying. For YouTube native scheduling,
roll out the API before the calendar. Keep the social publisher on the API.
See `docs/YOUTUBE-VERIFICATION-PACK.md` for release checks.

## Verify a YouTube range release

From the reviewed release checkout in `/srv/relativ/app`, with the same Compose
environment as the deployment, run `bash scripts/check-range-deployment.sh`.
This checks the running API and premium worker files against the local release
without submitting a job. A mismatch means the service differs from the checkout
or could not be inspected. Check the image tag and the individual files before
releasing. A healthy API alone does not establish which worker code is running.
The free worker runs separately on LOQ and needs the same range changes.

## Initial provisioning
Budget: $10 initial provisioning/tests, $75/month operating target, credits
only. RunPod tests: $3 maximum, no paid top-ups. No automatic DNS cutover.

The ARM template provisions a single Ubuntu VM, VNet/subnet, NSG, disk and
public IP inside the existing `relativ-production` resource group. VM size is
required rather than guessed: verify region availability and total monthly
cost before deployment, including disk/public IP/traffic. West India is the
preferred region. It may not offer an affordable eligible SKU.

The initial NSG permits SSH only from an explicitly provided administrator
IPv4 /32. Public application traffic is intentionally unopened. The Compose
candidate binds port 9000 only to loopback; test it over an SSH tunnel. Opening
80/443, adding TLS, changing DNS or frontend routing happens after review.

## Release preparation

1. Review the working-tree changes and build a versioned Linux amd64 image.
   Do not deploy just a git clone: required new modules are currently untracked.
2. Pin the reviewed backend and bgutil images. Set `BACKEND_IMAGE`,
   `BGUTIL_IMAGE`, `PUBLIC_BACKEND_URL`, and `BACKEND_ENV_FILE` locally on the VM.
3. Deliver `.env.server` outside Git with mode 0600. It requires validated DB,
   auth, private object storage, RunPod key/endpoint and model-provider settings.
4. Run `docker compose -f deploy/azure/docker-compose.yml config --quiet`, then
   start the candidate. Never print rendered config: it contains credentials.
5. Test startup and a real job. Verify `/health` includes `db_available: true`.

Current dispatcher is single-process and CPU-heavy work still shares that
process. The Compose file does not claim to solve worker isolation. Full launch
requires the worker/storage/recovery gates in `docs/MONDAY-PRODUCTION-PLAN.md`.
Local uploads remain host-dependent until durable input storage is implemented.

No VM auto-deletion or data-destructive cleanup is configured. Deallocation
stops compute billing but disks and other resources may still incur charges.
Budget alerts alone are not a spending cap; retain student spending protection.
