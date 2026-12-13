# Test Accounts — RelatiV

> **Status 2026-12-12:** production sign-in is **Supabase Auth**. The legacy
> email/password accounts (`deepraj@test.com`, `brand@test.com`,
> `clipper@test.com`, `admin@relativclips.com`) are **retired**. Their passwords
> live only in the old application database and `POST /api/v1/auth/login`
> returns `410 {"detail":"Sign in is managed by Supabase Auth"}` by design.

## How authentication works now

1. The browser signs in with Supabase (`signInWithPassword` on `/login`).
2. Supabase returns an access token; the frontend calls FastAPI with
   `Authorization: Bearer <access_token>` (or the Vercel `/api/proxy/*` route
   mints the bearer server-side).
3. FastAPI verifies the token with Supabase, then links the Supabase identity to
   the existing `public.users` row by lowercased email. A first-time identity is
   inserted as `role=creator` with the onboarding credit grant.

Implications for QA:

- A test account must exist in **Supabase Auth**, not just in `public.users`.
- An unconfirmed Supabase user cannot use the API until the email is confirmed.
- `TEST-ACCOUNTS.md` old credentials must never be used for demos again.

## Create a working test identity

**Dashboard (fastest):** Supabase → Authentication → Users → *Add user* →
enable **Auto Confirm User** → set a strong test password.

**Or SQL (backend/admin only, never from a browser):**

```sql
-- after creating the user in Supabase Auth, confirm it
update auth.users
set email_confirmed_at = now(), updated_at = now()
where email = 'qa-creator@your-test-domain.com' and email_confirmed_at is null;
```

The `auth.users` trigger mirrors the identity into `public.users`. To test a
non-creator role, update the app row and add the matching profile row:

```sql
update public.users set role = 'brand' where email = 'qa-brand@your-test-domain.com';
insert into brand_profiles (user_id, company_name, website, industry)
select id, 'QA Brand', 'https://example.com', 'D2C'
from public.users where email = 'qa-brand@your-test-domain.com'
on conflict (user_id) do nothing;
```

Use dedicated `qa-*` addresses. Do not reuse a personal inbox, and do not commit
real passwords. Rotate or delete QA identities after a demo.

## Smoke test (5 min)

```bash
# 1. Login through Supabase (replace the URL/key with your project's public values)
curl -s -X POST "$SUPABASE_URL/auth/v1/token?grant_type=password" \
  -H "apikey: $SUPABASE_PUBLISHABLE_KEY" -H "Content-Type: application/json" \
  -d '{"email":"qa-creator@your-test-domain.com","password":"<test password>"}'

# 2. Use the returned access_token against the API
curl -s https://api.relativclips.com/api/v1/auth/me \
  -H "Authorization: Bearer <access_token>"

# 3. Expected: role, credit_balance, plan_tier, is_verified=true
```

## Notes

- `/plans` currently sells creator tiers at **$7.99 / $14.99 / $29.99**; the old
  brand ($1K/$5K/Custom) copy in earlier versions of this file is obsolete.
- Account lockout, bcrypt, and the `relativ_session` cookie described in older
  versions applied to the retired legacy login. Supabase manages password
  hashing, sessions, and email verification now.
- API authorization is still enforced by FastAPI on every protected route,
  independent of which auth provider issued the token.
