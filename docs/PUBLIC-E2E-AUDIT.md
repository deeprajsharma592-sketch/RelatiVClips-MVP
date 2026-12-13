# Public E2E Audit — www.relativclips.com / api.relativclips.com

Date: 2026-12-12, ~15:01–15:06 UTC. Read-only HTTP audit. No data written, no clip jobs, no accounts created. Brand credentials were read from `TEST-ACCOUNTS.md` and are deliberately not reproduced here.
Result: **P0 = 0, P1 = 2, P2 = 5, P3 = 2.** Marketing pages and proxy GETs are healthy, but the authenticated brand path could **not** be verified: live auth rejects the documented brand login, and the legacy `/api/v1/auth/login` endpoint is disabled (410).

## 1. Pages (Vercel)
| Path | Status | Notes |
|---|---|---|
| `/` | 200 | Title “RelatiV — AI Clips Shaped by Your Taste”; hero renders |
| `/login` | 200 | Correct route, but SSR HTML has **no form fields**; UI is client-rendered only |
| `/signup` | 200 | Same client-only shell; no email/password inputs in HTML |
| `/plans` | 200 | Creator tiers $7.99 / $14.99 / $29.99; 100 / 300 / 1,000 clips. No brand $1K/$5K/Custom tiers |
| `/process` | 200 | Marketing/upload page shell renders |
| `/account` | 307 | → `https://www.relativclips.com/signup?next=%2Faccount` (P2-2) |

## 2. Authentication
| Probe | Status / result |
|---|---|
| `GET api.../api/v1/auth/me` (no cookie) | **401** `{"detail":"Not authenticated"}` |
| `POST api.../api/v1/auth/login` (brand, correct password) | **410** `{"detail":"Sign in is managed by Supabase Auth"}` |
| `POST <supabase>/auth/v1/token?grant_type=password` (brand) | **400** `invalid_credentials` — one attempt only, no retry |
| `GET api.../api/v1/auth/me` during first 2 min | **503** “Database unavailable — running in memory-only mode” (transient, P2-4) |
| `POST api.../api/v1/auth/logout` (no session) | **204**, but **no `Set-Cookie`** clearing header (P2-1) |
| Brand dashboard data endpoint via Vercel proxy, logged out | **401** |

- Legacy login is intentionally disabled because Supabase Auth is primary; the public `/login` page calls Supabase directly (`signInWithPassword`). No `relativ_session` cookie can be issued, so the requested cookie-jar login → me → logout → session-death sequence is **not testable** here.
- Cookie attributes are code-verified only: `HttpOnly`, `Secure` (defaults true when `COOKIE_SECURE` unset), `SameSite=Lax`, `Path=/`. No live `Set-Cookie` was observed for a real login.
- The documented brand account is **not usable on the live auth path** (P1-1). No account was created and no password reset was attempted, per instructions.

## 3. Vercel proxy
| Probe | Status / result |
|---|---|
| `GET /api/proxy/health` | **200** `{"status":"healthy","version":"2.0.0",...}` (~0.6–0.8 s) |
| `GET /api/proxy/api/v1/intake/counts` | **200** `{"clipper_applications":0,"brand_contacts":0,"campaign_quotes":0}` |
| `OPTIONS` preflight, `Origin: https://www.relativclips.com` | **204**, ACAO exact, credentials true |
| `OPTIONS` preflight, `Origin: https://evil.example` / `null` | **204**, ACAO **reflects the arbitrary origin**, credentials true (P1-2) |
| `POST /api/proxy/api/v1/auth/login` with `{}` | **422** → POST body reaches FastAPI; proxy forwarding works |
| `POST /api/proxy/api/v1/auth/login` with brand body | **410** after recovery, **502** during the restart window |
| Cookie forwarding | Code forwards only `relativ_session` + `relativ_admin_2fa`, then mints a Supabase bearer; not live-provable (Supabase mode fails closed with a generic 401) |

- During the restart window the proxy returned a Cloudflare **502** page for `loq.relativclips.com` while `GET /api/proxy/health` stayed 200 (P2-4). Direct `https://loq.relativclips.com` returns **403 Cloudflare Access** without a service token, as expected; the proxy’s service token works because POSTs reach the API.

## 4. Negative checks
- Unauthenticated `/api/v1/auth/me`: **401** direct and via proxy. ✅
- Logged-out `/brands/dashboard`, `/creators/dashboard`, `/clippers/dashboard`: **307** → `/signup?next=...`; `/dashboard`: **307** → `/login?next=%2Fdashboard` (inconsistent, P2-2).
- `/api/v1/debug-db`: **404** `{"detail":"Not found"}` ✅. `/debug/*` also 404 despite appearing in `openapi.json`.
- `/admin`: **200** public shell (“Securing the control room…”); gate is client-side only (P2-5).

## Findings
**P1-1 — Documented brand test account rejected by live auth.** `TEST-ACCOUNTS.md` credentials return Supabase `400 invalid_credentials`; legacy login returns 410. Authenticated brand E2E (profile, dashboard, logout/session death) is unverifiable. Fix the fixture or the runbook before demos/QA.

**P1-2 — Proxy reflects any CORS origin with credentials.** `frontend-next/src/app/api/proxy/[...path]/route.ts` sets `Access-Control-Allow-Origin` to the raw request `Origin` and `Allow-Credentials: true`, including `null`. Any site can make credentialed cross-origin calls to `/api/proxy/*` and read responses. SameSite=Lax limits cookie attachment, but this is a clear misconfiguration; allowlist the two RelatiV origins.

**P2-1 — Logout never sends the cookie-clearing header.** `POST /api/v1/auth/logout` returns 204 with zero `Set-Cookie`. The handler calls `clear_session_cookie(response)` then returns a fresh `Response(204)`, dropping the header. Server-side revocation still works; the dead HttpOnly cookie lingers in the browser.

**P2-2 — Logged-out protected routes redirect to `/signup`, not `/login`.** `/account` and the three role dashboards go to `/signup?next=…`, while `/dashboard` goes to `/login?next=…`. Confusing for returning users.

**P2-3 — `/login` and `/signup` ship empty SSR shells.** No form markup, no “Welcome back”, no inputs in server HTML (client component + `useSearchParams` Suspense bailout). No-JS users and crawlers see only nav/footer; both pages also reuse the homepage title.

**P2-4 — Health ignores DB readiness; restart gap.** At 15:01–15:03 UTC `/health` returned 200 while `/api/v1/auth/me` returned 503 and proxied POSTs returned 502. It self-recovered and stayed healthy for 12/12 polls afterwards, but `/health` cannot serve as a readiness probe. Add a DB ping or a separate `/ready`.

**P2-5 — `/admin` serves a 200 shell to anonymous users.** No server-side gate; the passkey/2FA wall is client-side. API authorization still applies, but the route should 307/403 at the edge for defence in depth.

**P3-1 — Docs drift.** `TEST-ACCOUNTS.md` describes brand pricing ($1K/$5K/Custom) and a legacy cookie login flow that no longer exist on `/plans` or in production auth.

**P3-2 — Header gaps.** `api.relativclips.com` sends no HSTS; `www` has HSTS/XFO/nosniff but no CSP.

## Reproduction (no secrets)
```bash
curl -s -o /dev/null -w '%{http_code}\n' https://www.relativclips.com/{,login,signup,plans,process}
curl -s -w '\n%{http_code}\n' https://api.relativclips.com/api/v1/auth/me
curl -s -w '\n%{http_code}\n' https://api.relativclips.com/api/v1/debug-db
curl -s -w '\n%{http_code}\n' https://www.relativclips.com/api/proxy/api/v1/intake/counts
curl -s -D - -o /dev/null -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' https://www.relativclips.com/api/proxy/api/v1/auth/login
curl -s -w '\n%{http_code}\n' -H 'content-type: application/json' --data '{"email":"<brand email>","password":"<brand password>"}' https://api.relativclips.com/api/v1/auth/login
```
Limitations: no authenticated session was obtained, so live cookie flags, proxy cookie forwarding, brand dashboard content and true logout/session-death were not observed; one failed Supabase password attempt was made and lockout behaviour was not exercised. Read-only throughout.
