# LOQ session safety

The LOQ user service runs `scripts/yt_cookie_keeper.py --loop` under Xvfb
with Playwright in the keeper environment. The metadata probe uses the
same `scripts/free_worker_ytdlp.sh` wrapper, Node 22 path and pinned runtime
as the free worker. Keep `scripts/yt_session_validation.py` beside the keeper.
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
   last browser check and metadata probe succeeded. It does not guarantee
   that a video can be downloaded.
4. A challenge, expired session, missing runtime or browser error leaves
   the existing file in place. The keeper waits for a new operator import.
   Do not restart it repeatedly or point a diagnostic CLI at the live file.

The keeper only imports YouTube-scoped cookies. Structural validation is
a preflight check. An explicit signed-in browser state and a successful
metadata simulation are both required. Publication uses a same-filesystem
atomic replacement with owner read-only permissions. The owner can still
replace files in the directory. This is protection against accidental writes,
not a security boundary against the host administrator.

The default canary interval is one hour and export interval is six hours.
Set CANARY_INTERVAL and EXPORT_INTERVAL in seconds. Single-run mode without
`--loop` exits unsuccessfully when no valid input is available. A first start
or a restart following a failure requires a fresh manual import. Service
status, browser output and metadata results must never contain cookie values.

To stop refreshes use `systemctl --user stop relativ-yt-keeper.service`.
The existing jar remains available. Keep the preview router and its context
manager in `backend/utils/config.py` on the same revision. Every preview
uses a new temporary file and removes it on exit, including timeouts.
Run `python -m pytest backend/tests/test_yt_session_validation.py backend/tests/test_yt_keeper_release.py backend/tests/test_ytagent_downloader.py -q`
with synthetic fixtures before rollout.
