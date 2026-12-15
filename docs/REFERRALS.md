# Get Free Credits

Use the Studio sidebar or mobile Invite button. GET /api/v1/referrals/me provisions
a stable code on first access and reports awarded referrals and their historical
credit amounts. The default reward is 200 credits. Set REFERRAL_REWARD_CREDITS
to a positive integer in the backend environment and recreate the API to change
future awards. No frontend pricing changes or worker restarts are needed.

The signup and login forms store the optional code in a 24-hour SameSite=Lax
cookie shared across RelatiV subdomains. Supabase still verifies the login.
AuthContext posts to /api/v1/referrals/claim after profile verification. Success
or a permanent rejection clears the cookie. Network failures retry on a later
session refresh. A referral does not block login.

Only newly provisioned Supabase accounts get a deadline based on the trusted
Auth creation timestamp. The `auth.users` trigger writes that deadline at
signup, the column default covers inserts that omit it, and startup repairs a
missing deadline for identities younger than 24 hours so an older trigger
cannot strand new accounts. Existing database rows stay ineligible. A verified friend must claim within 24 hours, before any task
or previous participation.
The referrer can invite multiple friends. Both user rows are locked in ID order.
The referral, balance increment and referral_reward transaction commit together;
the referred user and ledger reference are unique. Duplicate claims return 409.

Deploy the API before the frontend. Startup adds nullable columns, a unique
index and the referrals table. RLS is enabled and browser roles have no direct
access. Check /ready, /health and anonymous 401 responses for both endpoints.
Run python -m pytest backend/tests/test_referrals.py and the frontend Vitest
suite. To roll back, restore the previous API image; retain additive columns,
referral history and ledger entries. Never exercise rewards on real accounts
as a smoke test.
