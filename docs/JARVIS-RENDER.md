# JarvisLabs Economy rendering

This integration is off by default. It covers selected YouTube segments on the
Azure premium worker only. Existing free, overflow, upload, Studio and library
asset jobs stay local. Selection and transcription stay on their current providers.

After selection and range validation, the worker takes a shared file lock before
starting parallel downloads. A single controller on the same host resumes one
dedicated paused VM. The worker sends each segment and caption metadata via SSH,
then validates the response framing, runs the existing critic and publishes to R2.
The durable child retains its lock through publication. After 45 observed idle
seconds the controller requests pause. A new lease cancels the countdown.
Transport errors use local rendering. Each clip waits up to 180 seconds
(`JL_GPU_WAIT_SECONDS`) for the ready flag, plus SSH retries and rendering. No VM is created by this code.

## Before enabling

1. Confirm grant balance, hourly rate and storage charges. Provision a dedicated
   on-demand L4 only with spending authorization. Use a persistent SSH host key. Start with the VM paused. Never share it manually.
2. On the GPU host install the same code, fonts, YuNet model, FFmpeg with NVENC,
   NVIDIA driver and backend dependencies at /srv/relativ/app and /srv/relativ/venv.
   Run as an isolated unprivileged user with no production credentials or .env.
   CUDA YuNet requires OpenCV built with CUDA DNN. Standard wheels use CPU.
   FFmpeg probes NVENC and retries software encoding when unavailable.
3. Restrict the dedicated SSH public key in authorized_keys with
   `restrict,command="/srv/relativ/app/deploy/jarvis/render.sh"`. On Azure provide
   /srv/relativ/jarvis/ssh with a private key, verified known_hosts and SSH config
   for alias relativ-gpu. Ensure UID 1001 can read it, with private key mode 0600.
   Use encrypted SSH. The render worker receives user media.
4. Provide a persistent local /srv/relativ/jarvis/control directory writable by UID
   1001. Keep JL_API_KEY only in /srv/relativ/jarvis/controller.env (0600).
   Set JL_MACHINE_ID to the original ID and JL_PILOT_END to the Unix timestamp for the admission cutoff. Use a privileged Compose invocation to read
   the root-only credential file. The December 2026 pilot allows ₹2,000 cumulatively within
   the ₹4,000 ceiling. ₹100 stays in reserve for disk costs and delayed billing.
   The controller stops at ₹8,144 remaining from the initial ₹10,044 grant or
   ₹1,900 of cumulative runtime at ₹41.31/h, whichever comes first. It rejects
   higher Noida L4 VM prices and expires January 1, 2027 at midnight IST.
   The December 17 increase retains all prior ledger time and grant usage. The allowance never automatically renews. The 30-second balance check
   fails closed. Budget stops override active jobs and the 300-second launch idle timer.
   These controls cannot cap provider-wide charges, outages or persistent disk
   charges. Keep the pilot off until a VM is required. For a read-only check,
   run the controller image with JL_CHECK_ONLY=1 and JL_CONTROL_DIR=/tmp.
5. Build the updated backend image first. From deploy/azure include
   `-f docker-compose.yml -f ../jarvis/compose.yml` on Compose commands.
   Validate config, then use `up -d --build jarvis-controller worker-premium`
   after the premium worker drains. Check heartbeat, SSH reachability after
   resume, actual provider status, runtime.json and billing. If the controller
   host fails, check and pause the VM manually. A provider outage or lost
   controller can leave a running instance billed.
6. To disable, revert the premium worker to the base Compose file after drain,
   wait for confirmed pause in JarvisLabs, then stop the controller. Preserve the
   ledger. Do not remove the overlay while a render is active.

## Timing validation

Run `python scripts/benchmark_jarvis_render.py --clips 1` and repeat with
`--clips 3` on an already authorized host. This uses a repeated 5-second local
fixture, fixed captions and no cloud lifecycle calls. Check the actual encoder
and GPU utilization on the host. The stopwatch covers local process startup,
framing, captioning, encode and response serialization. It excludes network,
selection, queue, R2 and cold resume. Verify the 30-second render goal here.
Measure 90 seconds to first preview and 120 seconds to three playable clips
separately from real submission and publication timestamps. Include transfer
time for both the source and output. Do not extrapolate from a CPU fixture.


## Concurrent users and measurements

Each Azure worker handles one leased job. Up to three remote clips may render
concurrently across workers sharing the same control directory. Do not scale
the worker count without checking Azure memory and CPU headroom for local
fallback. A single worker still queues other users. JL_OPENCV_THREADS defaults
to two threads per remote process.

Production timing fields include first_clip and third_clip from job
creation through durable publication, independent of clip rank. Batch-only
delivery records both at settlement for jobs with at least three clips.
gpu_wait covers waiting for readiness and a slot after segment download.
gpu_transfer_render includes both transfers and the remote process. These
intervals can overlap other stages. The worker logs render_ms for individual
remote clips, excluding transfer. Publication timestamps exclude browser
polling and playback startup. Use browser measurements for user-visible SLOs.

## December production pilot

Azure uses a dedicated Noida L4 VM for eligible premium YouTube segments.
The temporary worker has a 100 GB root disk billed even when paused. The
Azure systemd timer `relativ-pilot-retire.timer` retires only this disposable
pilot VM at 2026-12-19 08:00 UTC, before three days of disk charges accrue.
Do not store durable media on this VM. The timer calls `deploy/jarvis/retire.py`
with the original ID, the read-only runtime ledger for the current ID, name and deadline. It must remain installed even
when rolling back the worker. Check the timer and billing after retirement.

The production overlay uses the prebuilt controller image. Use both Compose
files during worker updates. The SSH config for relativ-gpu must include
`Include /control/gpu.conf` before the host stanza. Pin the VM's actual host
key with HostKeyAlias jl-pilot, StrictHostKeyChecking yes, ConnectionAttempts 6
and UpdateHostKeys no. Cloud-init regenerates default host keys on resume.
Configure sshd with a dedicated root-owned persistent Ed25519 host key outside
/etc/ssh and verify its fingerprint before pinning it on Azure.
The controller persists the replacement machine ID after resume and refreshes HostName from the provider after every resume. Use a
dedicated restricted SSH user. The December pilot uses encrypted SSH to the VM
public IP. No inbound HTTP service or Compute credentials are needed on the L4.
When the pilot ends, drain the worker and recreate it from the base Compose
file. Stop the controller and confirm the VM and disk are gone.

The controller reads JL_IDLE_PAUSE_SECONDS (default 45, maximum 600).
Use 300 during launch. Budget exhaustion and the pilot cutoff override idle
grace. Keep the runtime ledger and retirement timer in place across releases.

## LOQ GPU pooling

The LOQ GPU can take work that does not fit the one L4. Two independent,
opt-in paths share one exclusive slot on the LOQ:

- `JL_POOL_LOQ=1` on the Azure premium worker. Clips with an even
  `clip_index` are offered to `JL_FALLBACK_RENDER_HOST` first. The offer takes
  the inline fallback lock without blocking and allows one SSH attempt, so a
  busy, asleep or slow LOQ falls back to JarvisLabs in seconds instead of
  queueing. Rank one always stays on the L4.
- `LOQ_GPU_OVERFLOW=1` on the LOQ overflow worker. Its premium children get
  `CUDA_VISIBLE_DEVICES=0`, `FFMPEG_ENCODER=nvenc` and the local CUDA
  libraries. The spare slot is taken before the child starts and covers the
  whole job.

`backend/loq_gpu.py` owns `~/.relativ-spare-gpu.lock`, checks
`/proc` memory/load and requires at least 5 GiB free GPU memory with GPU
utilisation below 60% (`nvidia-smi`). Missing telemetry refuses the slot.
`scripts/render_loq.sh` starts the same module, so an SSH render and overflow
never share the GPU. Exit code 75 means "busy"; the workspace client treats it
as a normal fallback. Disable either path by unsetting the variable and
restarting that worker; no image rebuild is needed.
