# YouTube OAuth — production enablement plan

Status: **ready to execute** · Code on `main` is complete and verified. Only configuration is missing.
Owner split: **You** = Google Cloud console + secrets. **Me/agents** = server config, deploy, verification.

## Verified current state (from `main`)

- Backend flow exists end-to-end: `GET /api/v1/socials/oauth/youtube/authorize` → Google →
  `GET /api/v1/socials/oauth/youtube/callback` → tokens stored → channel auto-detected →
  `FRONTEND_URL/dashboard?tab=socials`.
- Scopes requested by code (exact match to the brief):
  - `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`
- Authorize URL already sends `access_type=offline` + `prompt=consent`, so a **refresh token** is
  issued on first consent and `refresh_youtube_token()` renews it.
- Callback is built as `PUBLIC_API_URL + /api/v1/socials/oauth/youtube/callback`.
- Dashboard shows "YouTube unavailable" only when `GOOGLE_CLIENT_ID/SECRET` are absent
  (`socials_router` availability flag) — no code change needed to flip it.
- `https://api.relativclips.com/health` → **200** — the redirect URI host is publicly reachable today.

## Can we reuse the Supabase Google client?

**Same Google Cloud project: yes. Same OAuth client: yes, with one edit. Supabase's token flow: no.**

- The Google client that Supabase Auth uses belongs to *your* GCP project, so you can open it in
  Cloud Console → Credentials and add our backend redirect URI alongside the Supabase callback.
- Keep the client type **Web application** (it already is).
- You cannot reuse Supabase's *authorization result*: it doesn't request YouTube scopes and never
  returns a refresh token to the app backend. Our authorize URL (above) runs its own consent —
  that's why `prompt=consent` is already set.
- The code comment warns: never mix two clients (client_id of A with secret of B). One client, both
  redirect URIs.

## Step 1 — Google Cloud (you, ~15 min)

1. **Console → APIs & Services → Library** → enable:
   - YouTube Data API v3
   - YouTube Analytics API
2. **OAuth consent screen** → type **External**:
   - App name "RelatiV", support email, logo, homepage, privacy policy (`/privacy`), ToS (`/terms`).
   - **Scopes**: add the three YouTube scopes above.
   - **Test users**: add the Google accounts you'll test with.
   - Save → note it stays in *Testing* until Google verification.
3. **Credentials → Create credentials → OAuth client ID → Web application**:
   - Authorized redirect URIs (keep existing, add):
     ```
     https://api.relativclips.com/api/v1/socials/oauth/youtube/callback
     https://<your-project-ref>.supabase.co/auth/v1/callback   (existing Supabase one)
     ```
   - No trailing slashes; URI must match byte-for-byte.
4. Copy **Client ID** + **Client secret**. Don't paste them into chat; add them to the server
   yourself (Step 2).

## Step 2 — Server config (you paste or agent writes with a secret file)

In `~/"relativ server"/.env.server` (gitignored, server-only):

```
GOOGLE_CLIENT_ID=<web client id>
GOOGLE_CLIENT_SECRET=<web client secret>
PUBLIC_API_URL=https://api.relativclips.com
FRONTEND_URL=https://relativclips.com
```

Then: `bash scripts/stack.sh restart` (backend only is enough — code is already deployed on the
server; if the frontend `next build` also needs the change, `deploy.sh --bare` covers both).

Optional alternative: `GOOGLE_OAUTH_CLIENT_FILE=/secure/path/client_secret.web.json` (the standard
Google `{"web": {...}}` download) instead of the two variables — both are supported.

## Step 3 — Verification (me, via SSH + curl)

1. `GET /api/v1/socials/connections` → `youtube: available = true`.
2. Open the authorize URL signed for an admin test user → approve → confirm redirect back to
   `/dashboard?tab=socials`.
3. DB check: `social_accounts` row for YouTube with `refresh_token` stored (never logged).
4. `fetch_youtube_channel_info` smoke test → channel handle/title shown in dashboard.
5. Publishing smoke test (unlisted/scheduled) + `fetch_youtube_analytics` on the test channel.
6. Token refresh: force `expires_at` in the past on the test row → next call refreshes via Google.
7. Confirm the dashboard's "YouTube unavailable" banner is gone for a **fresh non-test** browser.

## Step 4 — Google verification for production

The three YouTube scopes are **sensitive**; in *Testing*, only test users can connect. To open it to
all paying users:

- Submit for **verification**: privacy policy, homepage, a screencast demo of the consent + use of
  each scope, and the domain `relativclips.com` verified in Search Console.
- Expect days-to-weeks of review; plan the public "Connect YouTube" push after approval.
- Until then, keep the feature gated to team/test emails (add them as test users).

## Risks & mitigations

| Risk | Mitigation |
|---|---|
| Redirect URI mismatch (trailing slash, http vs https) | Copy-paste the exact string; I'll verify with a curl after config |
| Unverified app blocks non-test users | Gated rollout + verification submission (Step 4) |
| Supabase user ≠ YouTube channel owner | Channel auto-detect shows the channel; confirm during consent |
| Quota (YouTube Data API 10k units/day default) | Publishing/upload is the expensive call; request quota increase if scheduling many posts; monitor in Cloud Console |
| Secret leakage | `.env.server` only, never repo/chat/logs; rotate in Cloud Console if exposed |
| Rollback | Remove/unset the env vars and restart → banner returns to "YouTube unavailable"; stored tokens stay dormant |

## Effort

| Task | Time |
|---|---|
| Google Cloud + consent + client (you) | 15–30 min |
| Server env + restart (agent) | 5 min |
| End-to-end verification (agent) | 30 min |
| Google verification submission (you + me drafting the demo script) | 30 min + review wait |
