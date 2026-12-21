# YouTube session keeper (LOQ)

YouTube challenges anonymous downloads with:

```
Sign in to confirm you’re not a bot
```

The keeper keeps a dedicated account’s browser session warm and exports a
yt-dlp cookie jar automatically. It never stores a password and never automates
the Google login.

## One-time setup

1. Use a dedicated Google account for RelatiV downloads (not a personal one).
   Keep 2FA enabled.
2. Log in to YouTube on a machine with a display using a fresh browser profile.
3. Export cookies including HttpOnly for `youtube.com` and `google.com`. The jar
   must contain `SID`, `HSID`, `SSID`, `APISID`, `SAPISID`, `LOGIN_INFO`.
   `yt-dlp --cookies-from-browser brave --cookies /tmp/yt-cookies.txt ...`
   reads the browser database directly and includes HttpOnly cookies.
4. Copy the file to LOQ:

   ```bash
   scp yt-cookies.txt relativserver:"relativ server/cookies.import.txt"
   ssh relativserver 'chmod 600 "relativ server/cookies.import.txt"'
   ```

The keeper polls for `cookies.import.txt` every 30 seconds. It validates the
auth cookie names before importing; anonymous exports are renamed to
`.rejected-*` and never overwrite a working jar.

## LOQ service

- `relativ-yt-keeper.service` (systemd user) runs Playwright Chromium under
  Xvfb with a persistent profile at `~/.relativ-yt-profile` (mode 700).
- On import it verifies the YouTube session, writes `cookies.txt` (mode 600),
  and runs a yt-dlp canary (`jNQXAC9IVRw` by default).
- Re-exports cookies every 6 hours (`EXPORT_INTERVAL`) and runs the canary
  every hour (`CANARY_INTERVAL`).
- Status: `~/.relativ-yt-status.json` with `ok`, `signed_in`, `canary_ok`,
  `canary`, and the auth cookie names.
- If the session expires, the keeper archives the jar as `.expired-*` and waits
  for a new import. It does not attempt a login.
- The bridge (`backend/ytdlp-server.py`) and yt-agent read `COOKIES_PATH` per
  request, so refreshed jars apply without restarting the bridge.

## Commands

```bash
systemctl --user status relativ-yt-keeper
systemctl --user restart relativ-yt-keeper
journalctl --user -u relativ-yt-keeper -f
cat ~/.relativ-yt-status.json
```

Manual run (for debugging):

```bash
xvfb-run -a ~/yt-keeper-venv/bin/python \
  "scripts/yt_cookie_keeper.py" --loop
```

## Failure policy

- Missing or stale cookies fail fast as `YOUTUBE_AUTH_EXPIRED`; they are not
  retried for 15 minutes.
- Keep the upload path as the guaranteed alternative for users.
- Refresh cookies manually when the canary fails; no password automation.
