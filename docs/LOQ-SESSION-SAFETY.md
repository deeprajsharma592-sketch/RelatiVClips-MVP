# LOQ session safety

The LOQ user service runs `scripts/yt_cookie_keeper.py --loop` under Xvfb
with Playwright in the keeper environment. The audio probe runs
`scripts/yt_media_probe.py` with the listener venv, yt-agent options, Node 22
and FFmpeg. Keep it and `scripts/yt_session_validation.py` beside the keeper.
Use a short authorized CANARY_URL. The probe requests a test sample, requires
100 ms of decoded audio, discards the sample and never starts a clipping job.
Production uses `--browser-profile` with the dedicated operator profile.
After manual sign-in, close the interactive browser and signal readiness
with `touch ~/.relativ-youtube-login-ready` as the service user. The file
import workflow below applies only to deployments without browser profile mode.
The older YTDLP_BIN and PROFILE_DIR overrides no longer control this service.

## Operator workflow

1. Use an authorized session. Complete any verification manually in the
   provider's browser UI. Never send session data through chat, logs or Git.
2. If an import is needed, securely stage a complete Netscape export on LOQ,
   owner-only, and atomically rename it into the configured IMPORT_PATH.
   The default is `cookies.import.txt` under RELATIV_ROOT. The keeper consumes
   that file once. Keep any necessary backup in secure storage.
3. Check `systemctl --user is-active relativ-yt-keeper.service` and the
   sanitized state in STATUS_PATH (default `~/.relativ-yt-status.json`).
   A running service may be waiting for input. Only `verified` means the
   last browser check and audio probe succeeded. It does not guarantee
   that a video can be downloaded.
4. A rejected live session stops automatic reuse. A rejected replacement
   preserves the prior verified file. Browser and probe errors trigger retries.
   Do not restart it repeatedly or point a diagnostic CLI at the live file.

The keeper only imports YouTube-scoped cookies. Structural validation is
a preflight check. An explicit signed-in browser state and a successful
audio decode are both required. Publication uses a same-filesystem
atomic replacement with owner read-only permissions. The owner can still
replace files in the directory. This is protection against accidental writes,
not a security boundary against the host administrator.

## Media runtime on LOQ

The audio probe and both residential listeners
import yt-agent from the repository's `venv`. In that environment, pair
`yt-dlp==2026.12.12` with `yt-dlp-ejs==0.9.0` as pinned in
`backend/requirements.txt`. Keep Node 22 on the listener PATH in
`scripts/start_residential.sh`. The adapter passes `js_runtimes={"node": {}}`
to yt-dlp for authenticated full-source and window requests. JS-less and
iOS methods stay unauthenticated.

If the keeper is healthy but only storyboards appear or the n challenge
fails, check the listener environment before replacing the session.

```bash
venv/bin/python -m pip show yt-dlp yt-dlp-ejs | grep -E '^(Name|Version):'
PATH="$PWD/venv/bin:$HOME/node22/bin:/usr/local/bin:/usr/bin:/bin" node --version
```

After updating dependencies, restart each idle listener. Check authenticated
`/health` on both ports, then use `download_segment` on an uncached authorized
source and request a five-second range through the Azure bridge. Verify H.264
and AAC with ffprobe. A cache hit alone does not exercise challenge solving.

## Recovery and monitoring

Each successful check publishes the exact candidate tested. The shorter of
CANARY_INTERVAL and EXPORT_INTERVAL sets the cadence (default 900 seconds). Check for existing CANARY_INTERVAL or EXPORT_INTERVAL overrides on
the user service. Three attempts include the initial check, then retries
after 30 and 60 seconds. After exhaustion, only a verified session may retry
after a 900-second cooldown. The loop accepts a new import during waits.
RECOVERY_ATTEMPTS, RECOVERY_BACKOFF, RECOVERY_BACKOFF_MAX and RECOVERY_COOLDOWN
control this behavior. Single-run mode skips automatic retries.

The status file records file identity for restart recovery. Replacing or
editing the live file invalidates that identity. A first start with no
verified state, an incomplete session, or an explicit live sign-out requires
a new authorized import. A restart alone cannot restore missing credentials.

## Staged rollout

1. Run the offline tests below. On LOQ install the keeper, validator, media probe and
   health script together. Keep the listener runtime. Restart
   the keeper with `systemctl --user restart relativ-yt-keeper.service`.
2. Follow the import steps above when required. Check
   `python3 scripts/yt_keeper_health.py` after verification and again after
   a full check interval. Exit zero requires a verified status no older
   than 20 minutes with audio_verified set to true. Match --max-age-seconds to any custom check interval.
3. From the LOQ repository root, install the optional user timer below.
   The unit assumes the default LOQ checkout and status path. Override
   WorkingDirectory and STATUS_PATH if the keeper uses custom paths.

```bash
install -Dm644 deploy/systemd/relativ-yt-health.{service,timer} -t ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now relativ-yt-health.timer
systemctl --user start relativ-yt-health.service
journalctl --user -u relativ-yt-health.service -n 10
```

The timer checks every five minutes and reports failures to systemd and
the journal. External paging needs an existing alert receiver. Route repeated
failures to operations and verify delivery before relying on it. One check
can overlap startup. Confirm the next check before escalating a transient.

## Customer handling and follow-up

Keep uploads open. Studio offers the original file picker for recognized
YouTube media errors. The worker already retries eligible transient failures.
Never replay an explicit sign-in failure or create another paid job without
the customer's consent. Verify reservation and refund ledger entries before
confirming reimbursement. Collect task ID and time only, never login data.

Successful canary audio does not guarantee access to other videos. Compare actual
yt-agent completions and failures across distinct videos. A single 403 or
an unhealthy keeper alone must not disable submissions. A media CDN 403 is
retried once at the job level after 30 seconds because it is usually a stale
player/PO-token moment; a format-unavailable result stays terminal. Before automating
a pause, validate multi-source detection in observation mode, confirm a
recovery probe using an authorized source through yt-agent, and test that
the pause occurs before credit reservation. Keep upload independent.

For rollback disable the timer with
`systemctl --user disable --now relativ-yt-health.timer`, restore the prior
keeper, health check and validator together, and restart the keeper. Never roll back the
live session file from Git.

To stop refreshes use `systemctl --user stop relativ-yt-keeper.service`.
The existing jar remains available. Keep the preview router and its context
manager in `backend/utils/config.py` on the same revision. Every preview
uses a new temporary file and removes it on exit, including timeouts.
Run `python -m pytest backend/tests/test_yt_session_validation.py backend/tests/test_yt_keeper_*.py backend/tests/test_ytagent_downloader.py -q`
with synthetic fixtures before rollout.

### Studio duration lookup

Deploy both matching downloader variants before the API. The existing
authenticated bridge serves GET /preview with an 11-character video_id.
It reads public watch-page metadata without cookies or media. Only a matching
video ID with a positive duration is usable. The API retries transport failures
and transient HTTP responses once after 250 ms, then uses its existing fallback
providers. Successful previews share a 15-minute cache per API process (512
entries). Concurrent requests for one ID share a lookup. Failures are uncached.
A working preview does not establish browser sign-in or download availability.
Verify the bridge rejects unauthenticated requests and check a known duration
from the API process without submitting a generation job.

### Trimmed transcription audio

Roll out both listeners before the Azure workers. The bridge sends `window=1`
for transcription audio and video segments up to 600 seconds by default.
For a cold audio request, LOQ caches the audio track separately and FFmpeg
slices it at the requested absolute timestamps. The legacy wire selector
still ends in `/best`. Strip that muxed fallback on LOQ and propagate audio
errors directly so a sign-in challenge stays HTTP 422 and transient retries
stay within the bridge deadline. Verify a long audio trim and a short video
window via authenticated `/download` and decode both before submitting jobs.
