# YouTube OAuth Verification & API Compliance Pack

**Status:** research + documentation only. No code, Azure, DNS, production, or demo data was changed. This is not legal advice; the founder/legal owner must approve the privacy and deletion commitments before publishing them.

> **Post-fix update — December 14, 2026:** P0-A (clip inspector route/fields), P0-B (YouTube visibility selector), P0-C (forced `#Shorts`), P0-D (Google token revocation on disconnect), and the privacy/compliance-page gaps are fixed and deployed. The public YouTube API Services page is live at <https://www.relativclips.com/youtube-api-services>. The backend now gates YouTube to the allowlisted test emails until `YOUTUBE_OAUTH_PUBLIC=true`. Remaining submission gates are the real upload + analytics evidence, Search Console domain proof, reviewer account credentials, and confirming database encryption/backup retention. Update the answers below only where they still say `[CONFIRM]`.
**Prepared:** 14 December 2026
**Google Cloud project under review:** `relativ-youtube-prod` (project number `714417486973`)
**Login project (not under review):** `relativ-auth-prod` (project number `428748246111`)
**Scopes requested:**

- `https://www.googleapis.com/auth/youtube.upload`
- `https://www.googleapis.com/auth/youtube.readonly`
- `https://www.googleapis.com/auth/yt-analytics.readonly`

**Canonical production URLs:**

- Homepage: <https://www.relativclips.com/>
- Privacy: <https://www.relativclips.com/privacy>
- Terms: <https://www.relativclips.com/terms>
- OAuth redirect: `https://api.relativclips.com/api/v1/socials/oauth/youtube/callback`

> **Do not treat this document as Google approval.** Nothing here means Google has reviewed, approved, or verified RelatiV. The only source of truth for approval is the Google Auth Platform **Verification Centre** status and email from Google's OAuth review team.

**Contents:** [§0 short answer](#0-the-short-answer) · [§1 requirements](#1-what-google-requires-as-of-december-2026) · [§2 exact sequence](#2-exact-sequence-audience---publish-app---verification-centre---forms---review) · [§3 copy-paste answers](#3-copy-paste-ready-answers) · [§4 demo video](#4-demo-video-2-3-minute-script) · [§5 forms and URLs](#5-required-forms-fields-and-urls) · [§6 rejection reasons](#6-common-rejection-reasons-and-how-to-avoid-them) · [§7 go/no-go](#7-gono-go-checklists) · [§8 current gaps](#8-current-build-evidence-and-gaps) · [§9 sources](#9-official-sources) · [§10 uncertainties](#10-uncertainties-and-things-to-confirm-before-submitting)

---

## 0. The short answer

### 0.1 What is true today

- The app is in **Testing**. Google's Verification Centre says verification is not required **because Testing is exempt by design**. That is not a waiver for production.
- In Testing, only Google Cloud **test users** can connect. Their authorization and refresh token **expire seven days after consent**.
- To open YouTube to real users, you must:
  1. **Publish the app** (Audience -> Publish app).
  2. **Verify and publish the branding** (Branding -> Verify Branding -> Publish branding).
  3. **Submit data-access verification** for the three scopes (Verification Centre -> Prepare for verification).
  4. Wait for Google's review and respond to any requests.
  5. Only after approval, remove the backend test gate and roll out publicly.
- Publishing the app is **not** verification. A published but unverified app still shows the "Google hasn't verified this app" warning and is subject to a **100 new-user lifetime cap**.
- **Verification cannot be bypassed for a public YouTube product.** There is no setting, project trick, or audit that replaces OAuth verification for unrestricted public users. If "public YouTube uploads" means any member of the public can use RelatiV to upload, OAuth verification is mandatory. Test users are the only **controlled** pre-approval option. Publishing unverified is public exposure with a warning and a cap, not approval.
- The YouTube API **compliance audit** is a different process. Current YouTube documentation says public/unlisted uploads from unverified API projects are no longer restricted to private and no audit is needed within the default quota. That audit is now for **quota extension**, not a substitute for OAuth verification. See §1.5.

### 0.2 Hard blockers in the current build

These are not documentation gaps. They are reasons not to record the final demo or submit yet.

| # | Blocker | Why it matters |
|---|---|---|
| B1 | **No committed evidence of a real YouTube upload** from the app | The demo must show a real upload; mock success is not acceptable. Code inspection also shows the clip inspector posting to `/api/v1/socials/publish` with `schedule_time`, while the backend exposes `/api/v1/socials/schedule` with `scheduled_at` (`frontend-next/src/components/ClipInspectorModal.tsx:197-206`, `backend/routers/socials_router.py:551`). Confirm or fix before recording. |
| B2 | **Upload hardcodes `privacyStatus: "public"`** (`backend/services/social_publishing.py:577`) | YouTube's Required Minimum Functionality requires users to choose public, private, or unlisted. A public-only upload can fail API compliance review. |
| B3 | **The app appends `#Shorts` to the description without explicit consent** (`backend/services/social_publishing.py:567-568`) | YouTube policy says the client must not modify user-provided values before sending them unless the user explicitly consents. |
| B4 | **Disconnect deletes the database row but does not revoke the Google token** (`backend/routers/socials_router.py:507-525`) | YouTube policy requires programmatic revocation when a user revokes through the app, and deletion within 7 calendar days. |
| B5 | **No 30-day token revalidation job** | YouTube policy requires periodically reconfirming authorization and deleting data if a token cannot be refreshed. The app refreshes tokens on use, but has no scheduled revalidation. |
| B6 | **No real Analytics API evidence** and no test covering `publish_to_youtube` | The demo's analytics segment and upload segment both need live, non-empty data. A fresh test channel may show zeros. |
| B7 | **Reviewer access is gated** (`YOUTUBE_OAUTH_PUBLIC=false`, `YOUTUBE_OAUTH_TEST_EMAILS`) | Google reviewers must be able to log in, connect YouTube, and test the flow. Add the reviewer account to the app allowlist before submitting. |

> **Rule:** If any hard blocker above is still true on submission day, the status is **NO-GO**. Fix it, re-run the demo, and then submit. Do not submit a video that hides a broken flow.

### 0.3 What Google is reviewing

Google is not only checking that the consent screen appears. It is checking that:

- The app is the same app, same name, same logo, and same domain as the submission.
- The consent screen shows **all three scopes**, in English, with the app's brand visible.
- The demo shows the **end-to-end** flow and how **each** scope is used.
- The privacy policy and homepage explain the data access, use, storage, sharing, retention, and deletion.
- The requested scopes are the **minimum** needed for functionality that actually exists.
- The app complies with the Google API Services User Data Policy and the YouTube API Services Developer Policies.

---

## 1. What Google requires as of December 2026

### 1.1 The three verification types

| Verification | What it covers | Published timeline |
|---|---|---|
| **Brand verification** | App name, logo, homepage, privacy policy, terms, authorized domain ownership, developer contact | Automatic usually minutes; manual review usually **2-3 business days** |
| **Sensitive scope verification** | The three YouTube scopes and how they are used | Google's FAQ estimate: **10 business days**, not guaranteed |
| **Restricted scope verification** | Highly sensitive scopes (not these) | Google's FAQ estimate: **6 weeks** plus security assessment |

The three YouTube scopes are **sensitive**, not restricted. You should **not** need a CASA security assessment for this submission. Confirm the classification in the Google Auth Platform -> Data Access page before submitting. If the console labels any of these as restricted, stop and reassess.

All apps that integrate with Google APIs must comply with the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy) whether or not they are verified. Verification is not a substitute for compliance.

Source: [Verification requirements](https://support.google.com/cloud/answer/13464321), [OAuth verification FAQ](https://support.google.com/cloud/answer/13463817).

### 1.2 Testing vs production

| Mode | Who can authorize | Token lifetime | Verification Centre |
|---|---|---|---|
| **Testing** | Up to **100 test users** added before publishing | Test authorization and refresh token **expire 7 days after consent** | Shows "verification not required" because Testing is exempt |
| **In production, unverified** | Any Google Account, with the "Google hasn't verified this app" warning | Normal OAuth token behavior | Shows branding and data-access verification status |
| **In production, verified** | Any Google Account, no unverified warning for approved scopes | Normal | Verified |

Important consequences:

- Once you click **Publish app**, the test-user list is **no longer editable**; you cannot add new test users ("Add test users" is only for apps in testing). Add every test user before publishing.
- The **100 new-user cap** applies over the **lifetime of the project** and cannot be reset. Do not burn it on public traffic before approval.
- The backend gate (`YOUTUBE_OAUTH_PUBLIC`) is your real control after publishing. Keep it closed until approval and allowlist only the demo/reviewer accounts.
- Do **not** switch the app back to Testing while a verification request is pending. Google's system treats "In Production -> Testing" as a configuration change and may **cancel the pending request**. Repeated changes can trigger a 24-hour submission cooldown. Source: [Brand Approvals & Auto-Cancellations](https://support.google.com/cloud/answer/16868008).

Sources: [Manage App Audience](https://support.google.com/cloud/answer/15549945), [When is verification not needed](https://support.google.com/cloud/answer/13464323).

### 1.3 Verification only applies after publishing

Google's submission instructions are explicit:

- Apps in development, testing, or staging are **not applicable** for verification.
- Publish the app from Testing to Production, then click **Prepare for Verification**.
- The final step is **Submit for Verification**.

Source: [Submitting your app for verification](https://support.google.com/cloud/answer/13461325).

This is why the Verification Centre currently says verification is not required. The message will change after you publish.

### 1.4 Branding must be published before data-access verification

Google's branding documentation says:

> You must have a published branding status before you can request verification for data access (scopes).

And:

> Compliant verification results are valid for 7 days. If you do not publish within that timeframe, the status will change to "Need to re-verify."

So the practical order is:

1. Complete the Branding fields while still in Testing (saved as Draft Branding).
2. Publish the app.
3. Verify Branding -> Publish branding.
4. Submit data-access verification after the branding is published.

The 7-day clock is for clicking **Publish branding** after a compliant verification result. It is not a separate deadline for the data-access submission. Once the branding is published, it remains live; if the result sat unpublished for more than 7 days, run branding verification again.

If the final demo is recorded before the branding is published, the consent screen may show only the domain, not the RelatiV name/logo. That can trigger "your demo video does not show the same application you submitted for verification." Record the final demo **after** the branding is live.

Source: [Manage OAuth App Branding](https://support.google.com/cloud/answer/15549049), [Brand verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/brand-verification).

### 1.5 OAuth verification vs YouTube API compliance audit

These are different gates. Do not conflate them.

| Gate | Who runs it | What it gets you | Is it required for RelatiV launch? |
|---|---|---|---|
| **OAuth verification** (this pack) | Google Cloud / Trust & Safety | Removes the unverified warning for approved scopes, removes the 100-user cap, allows public users to connect | **Yes**, for public YouTube users |
| **YouTube API compliance audit** | YouTube API Services team | Quota extension and compliance review; historically lifted the "uploads locked private" restriction | **Not for public/unlisted uploads within default quota** per current YouTube docs; **yes** if you need more than 100 uploads/day or a quota extension |

Current YouTube upload guide says:

> Videos uploaded from unverified API projects aren't restricted to private viewing mode. You don't need an API Compliance Audit to upload `public` or `unlisted` videos. Use `unlisted` or `private` when uploading test videos.

Source: [Upload a Video](https://developers.google.com/youtube/v3/guides/uploading_a_video). The default quota is **100 `videos.insert` calls/day**, **100 `search.list` calls/day**, and **10,000 units/day** for other endpoints: [Quota and Compliance Audits](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits).

**Caveat / uncertainty:** the YouTube Data API revision history still contains the old 28 July 2020 entry saying uploads from unverified projects are restricted to private until an audit. The current upload guide and quota page say otherwise. Treat the upload guide/quota page as current, but verify the behavior in the Google Cloud console with a test upload before relying on it. The revision history is at <https://developers.google.com/youtube/v3/revision_history>.

**Do not tell Google "we passed the YouTube audit" as a substitute for OAuth verification.** They are separate. The audit does not remove the unverified consent screen or the 100-user cap.

> **Important distinction:** "A video can be uploaded with `privacyStatus=public`" is a YouTube Data API upload setting. "Any member of the public can use RelatiV to connect their channel and upload" is an OAuth verification question. The first does not bypass the second. RelatiV's users are the public, so the app still needs OAuth verification for public rollout; test users are the only controlled pre-approval option.

### 1.6 What "cannot be bypassed" means

| Attempted path | What it actually gives you | Why it is not a bypass |
|---|---|---|
| Stay in Testing | Up to 100 test users, 7-day tokens, no public users | Not a public launch; the feature is still closed |
| Publish app without verification | Any Google user can try, but sees the unverified warning; 100 new-user lifetime cap | Not approval; cap can be exhausted and sign-in disabled |
| Personal mode | Only the Google Account that created the app | Cannot serve other users; one-time, irreversible choice |
| Internal user type | Only users in a Google Workspace/Cloud Identity organization | RelatiV is a public product; not applicable |
| Create a new project or client to reset the cap | Prohibited cap circumvention; risks suspension | The cap is per project lifetime and cannot be reset |
| Use a service account | Only the service account's own resources | Cannot access a user's YouTube channel |
| Complete the YouTube API audit | Quota/compliance review | Does not verify OAuth scopes or remove the unverified warning |
| Ask users to click through the warning | Public users see a scary warning; cap still applies | Not acceptable for a public product; loses trust |

**Test users are the only controlled pre-approval option.** Once you publish and before approval, the only honest options are (a) keep the backend gate closed and test with allowlisted accounts, or (b) accept the unverified warning and 100-user cap with real users. Option (b) is not a launch strategy.

The backend allowlist (`YOUTUBE_OAUTH_TEST_EMAILS`) is an **application access control**, not a Google verification mechanism. It limits who can reach the YouTube connection in RelatiV, but it does not change the Google consent screen, the 100-user cap, or the need for OAuth verification.

---

## 2. Exact sequence: Audience -> Publish app -> Verification Centre -> forms -> review

### Phase 0 — Prove the product before changing any status

Do this while the app is still in Testing. Do not click Publish yet.

- [ ] Use a dedicated test Google account and a dedicated test YouTube channel. Do not use a customer channel.
- [ ] Add the test account as a Google Cloud test user in `relativ-youtube-prod`.
- [ ] Add the same email to the backend `YOUTUBE_OAUTH_TEST_EMAILS` and restart the backend.
- [ ] Connect YouTube through the real UI. Confirm the channel card shows the correct name/handle/avatar.
- [ ] Fix the P0 blockers in §8 that block a real flow: P0-A publish wiring, P0-B privacy selector, P0-C forced metadata, P0-D token revocation, P0-E revalidation.
- [ ] Upload a real rendered clip as **Unlisted**. Confirm it appears in YouTube Studio.
- [ ] Open Analyse -> YouTube. Confirm real views/watch time/retention data, not zeros or an error.
- [ ] Disconnect in the app. Confirm the card disappears, the token row is gone, and the Google grant is revoked.
- [ ] Revoke access at <https://myaccount.google.com/permissions> if the app was not already revoked. Confirm the app no longer has access.
- [ ] Record a **dry-run** demo. Do not submit it. Use it to find UI problems.
- [ ] Prepare the reviewer account and instructions (§3.10).

If you cannot complete a real upload and see real analytics, stop. There is no honest demo without them.

### Phase 1 — Configure the Google Auth Platform while still in Testing

Open the correct project. Do **not** configure the login project. If the Google Auth Platform menu labels differ, use the direct URLs below; Google occasionally renames the sections.

- Overview: <https://console.cloud.google.com/auth/overview?project=relativ-youtube-prod>
- Branding: <https://console.cloud.google.com/auth/branding?project=relativ-youtube-prod>
- Audience: <https://console.cloud.google.com/auth/audience?project=relativ-youtube-prod>
- Clients: <https://console.cloud.google.com/auth/clients?project=relativ-youtube-prod>
- Data Access: <https://console.cloud.google.com/auth/scopes?project=relativ-youtube-prod>
- Verification Centre: <https://console.cloud.google.com/auth/verification?project=relativ-youtube-prod>

Steps:

1. Confirm the project selector says `relativ-youtube-prod` / `714417486973`. If it says `relativ-auth-prod`, stop.
2. **APIs & Services -> Library**: enable **YouTube Data API v3** and **YouTube Analytics API**. Both must be enabled in this project.
3. **Clients**: confirm there is one **Web application** OAuth client used by the backend for YouTube. Its redirect URI must be exactly:
   ```
   https://api.relativclips.com/api/v1/socials/oauth/youtube/callback
   ```
   No trailing slash. No `http://`. No Supabase callback on this client. See §5.3 for why.
4. **Branding**: fill in every field from §5.1. Save. This becomes Draft Branding.
5. **Data Access**: add exactly the three scopes from §5.4. Save.
6. **Audience -> Test users**: add the three test emails from §5.2 before publishing. After publishing you cannot add them.
7. Confirm the app name, logo, homepage, privacy policy, and terms match the live site exactly.
8. Confirm `relativclips.com` is verified as a **Domain property** in Search Console by a project owner/editor (§5.6).

### Phase 2 — Publish the app

1. Go to **Audience**.
2. Confirm **User type: External**.
3. Click **Publish app**.
4. Read the confirmation. Publishing means:
   - The app is now **In production**.
   - The test-user list is no longer editable.
   - Any Google user can authorize, but sees the unverified warning and counts against the 100 new-user cap.
   - The backend gate remains your control. Keep `YOUTUBE_OAUTH_PUBLIC=false`.
5. Confirm the status now says **In production**.
6. Go to **Verification Centre**. It should now show separate **Branding status** and **Data access status** cards, not the single "verification not required" card.

**Do not toggle back to Testing during review.** That can cancel the request.

### Phase 3 — Verify and publish branding

1. Go to **Branding**.
2. Click **Verify Branding**. The automated check usually finishes in minutes.
3. If it passes, status becomes **Ready to publish**.
4. Click **Publish branding**.
5. Confirm the status is published/verified, not "Need to fix issues."
6. If it fails, read **View issues**, fix the name/logo/URL/domain, and re-verify. Do not submit data access with a broken brand.
7. Publish within **7 days** of a compliant result, or the result expires.

After this step, the Google consent screen should show **RelatiV** and the RelatiV logo, not just the domain.

### Phase 4 — Record the final demo

Record in production, with an allowlisted account, after the branding is live. See §4 for the full script and checklist.

- The consent screen will likely show the **unverified warning** because verification is not approved yet. That is expected. Show it briefly, say it is expected for this submission, and continue to the full consent screen.
- Do not hide the warning with a cut. Do not use a mock app.
- Show the app name, logo, and OAuth client ID.
- Show all three scopes expanded.
- Show a real upload and real analytics.
- Show disconnect and Google revocation.

### Phase 5 — Submit data-access verification

1. Go to **Verification Centre**.
2. Confirm **Branding status** is published/verified.
3. Under **Data access status**, click **Prepare for verification**.
4. Review the app information. It must match the branding and the live site.
5. Fill in the scope justifications from §3.2 (one per scope, or the combined field if the form uses one).
6. Add the YouTube demo video URL from §4.
7. Add the privacy policy, terms, and homepage URLs if the form asks (they should already be in branding).
8. Add the reviewer/testing instructions only if the form provides a field for them; otherwise send them in the review email thread. Do not put passwords in the form.
9. Confirm the Limited Use and data-handling declarations.
10. Click **Submit for verification** **once**.

Expect the first email within **3-5 days** at the project owners/editors and the developer contact addresses. Check spam for `api-oauth-support@google.com`.

### Phase 6 — Review, respond, and roll out

- Watch the Verification Centre status: **Verification in progress**, **Pending developer action**, **Verified**, or **Rejected**.
- Respond to Google's emails with the requested evidence. Do not argue; fix and resubmit.
- If Google asks for reviewer access, provide the account and steps from §3.10, send the password separately, and disable 2FA on the review account.
- If Google asks for a new demo, re-record with the current app, not an old build.
- After **Verified**:
  1. Confirm in Verification Centre.
  2. Test with a Google account that was never a test user.
  3. Set `YOUTUBE_OAUTH_PUBLIC=true` on the backend and remove the test-only allowlist (or keep an allowlist for staff).
  4. Deploy and restart.
  5. Confirm a non-test user can connect, upload, and see analytics.
  6. Keep the demo video and evidence available for future reviews.
- Do not change the app name, logo, or scopes without re-verification. Branding changes require a new verification request. Adding scopes requires a new data-access request.

### Phase 7 — If rejected or cancelled

- **Rejected for a fixable issue:** fix it, then resubmit all required materials. Google's FAQ says users' access to unapproved sensitive scopes may stop working after a rejection, so do not rely on the integration staying live.
- **Cancelled: Project Changes:** usually caused by switching to Testing/Internal, removing the scopes, or changing configuration mid-review. If intentional, no action; if accidental, restore production and resubmit.
- **Rejected: Timeout:** the request was idle for 90 days. Gather the requested information and resubmit.
- **Rejected: Frequent Requests:** wait at least **24 hours** before resubmitting. Repeated clicks reset the timer.
- **Do not submit more than once in a 24-hour period or more than twice a week.** Google can impose a cooldown.

Source: [Brand Approvals & Auto-Cancellations](https://support.google.com/cloud/answer/16868008).

### Timeline expectation

| Step | Realistic time |
|---|---|
| Product proof + fixes + dry-run demo | 1-3 days, depending on blockers |
| Branding verification | Minutes to 2-3 business days |
| Final demo recording | 1-2 hours |
| Data-access review | ~10 business days estimate, often longer; not guaranteed |
| Back-and-forth with Google | Add 3-10 business days per round |
| **Plan for** | **2-4 weeks**, not same-day |

---

## 3. Copy-paste-ready answers

> **Use these only after the P0 blockers and the P1 privacy/homepage fixes in §8 are complete.** They describe the compliant target state. Do not paste a claim that the product does not yet implement.

### 3.1 App purpose / description

**Short version (for a "purpose" field or reviewer note):**

```text
RelatiV is a web app for creators who turn long-form videos they own or are authorized to use into short vertical clips. With the user's permission, RelatiV connects to the user's YouTube channel to display the channel identity, upload a clip the user has reviewed and approved as a YouTube Short, and show YouTube Analytics for that channel. RelatiV does not sell YouTube data, serve ads, or use YouTube data to train general-purpose AI models.
```

**Long version (for an "app description" or "additional information" field):**

```text
RelatiV (https://www.relativclips.com), operated by 80 Galaxy Media, is a browser-based clip studio. A creator pastes a link to a long video they own or are authorized to use, or uploads a file. RelatiV transcribes it, helps select short moments, reframes them vertically, adds captions, and renders short clips.

The YouTube integration lets the creator connect their own channel, confirm which channel is connected, preview and confirm each upload of a reviewed clip as a YouTube Short, and view channel analytics inside RelatiV. We request only the three scopes needed for those features: youtube.upload to publish a Short the creator confirmed for that specific clip, youtube.readonly to read the connected channel and its video metadata, and yt-analytics.readonly to show views, watch time, average view duration/retention, likes, and comments for that channel.

RelatiV requires individual approval for each immediate upload. When creators confirm a release time, YouTube schedules publication of the private upload. RelatiV does not comment or reply on YouTube and does not offer an API, MCP server, or agent connector that gives third parties access to YouTube data or actions. Every upload requires a preview and an explicit confirmation inside RelatiV's own web app; that confirmation is single use and expires in minutes.

We do not request the broader youtube, youtube.force-ssl, or yt-analytics-monetary.readonly scopes. We do not sell YouTube data, serve ads, use it for creditworthiness, or use it to train general-purpose AI models. Users can disconnect the channel in RelatiV and revoke access through their Google Account at any time.
```

### 3.2 Why each scope is needed

Use one block per scope if the form has separate fields. If it has one combined field, concatenate them.

**`youtube.upload`**

```text
RelatiV uses https://www.googleapis.com/auth/youtube.upload only when a signed-in user opens a clip, previews it, and presses the confirm button for that one YouTube upload. The backend records a single-use approval bound to that user, clip and channel, and consumes it immediately before calling YouTube Data API v3 videos.insert with a resumable upload to post that one video to the user's own channel.

We need this write scope because youtube.readonly and yt-analytics.readonly cannot upload. The broader https://www.googleapis.com/auth/youtube scope would also allow managing other channel data we do not use, so we are not requesting it.

A scheduled public release uses a private upload immediately after consent. YouTube handles the release at the approved time. No recurring or unattended upload is enabled. The user reviews the clip and sets the title, description, and privacy status before upload. The approval expires in ten minutes, can be used once, and a failed upload is not retried without a new confirmation. The scope is used only for the user-initiated upload described above.
```

**`youtube.readonly`**

```text
RelatiV uses https://www.googleapis.com/auth/youtube.readonly to call YouTube Data API v3 channels.list with mine=true, so the user can see and confirm the YouTube channel they connected (channel ID, title, handle, avatar, subscriber/view/video counts).

We also use it to call playlistItems.list and videos.list for that channel's uploads playlist, so the analytics screen can show the user's recent videos and their public statistics.

We need this read scope because youtube.upload cannot read channel or video metadata, and yt-analytics.readonly returns analytics reports but not the channel identity or video list. We do not use this scope to read other channels or to browse YouTube generally.
```

**`yt-analytics.readonly`**

```text
RelatiV uses https://www.googleapis.com/auth/yt-analytics.readonly to call YouTube Analytics API v2 reports.query with ids=channel==MINE for the connected channel.

We request views, estimatedMinutesWatched, averageViewDuration, averageViewPercentage, likes, and comments, grouped by day, to show the creator how their Shorts are performing. The Data API's statistics do not include watch time or audience retention, and youtube.readonly cannot call the Analytics API.

We do not request yt-analytics-monetary.readonly because RelatiV does not use revenue data.
```

**If the form asks "why not narrower scopes?" add:**

```text
These three scopes are the narrowest set that supports the implemented features. Upload requires youtube.upload; reading the connected channel and its videos requires youtube.readonly; watch time and retention require the YouTube Analytics API and yt-analytics.readonly. We do not request the full youtube scope, youtube.force-ssl, or monetary analytics because those would grant access to data and actions RelatiV does not use.
```

### 3.3 How YouTube data is accessed

```text
RelatiV accesses YouTube data only after the user starts the connection from Dashboard -> Socials -> Connect YouTube and completes Google's OAuth consent screen.

We use the OAuth 2.0 authorization-code flow with offline access. The backend exchanges the authorization code, verifies that all three requested scopes were granted, and stores the access and refresh tokens server-side. If the user unchecks a scope, the callback refuses the connection with a "missing permissions" error instead of storing a partial grant.

We never ask for or store the user's Google password. API calls are server-to-server over HTTPS. We access only:

- the connected channel's identity and statistics (channels.list);
- the connected channel's uploads playlist, video metadata, and public statistics (playlistItems.list, videos.list);
- aggregated and daily YouTube Analytics reports for that channel (reports.query, ids=channel==MINE).

We do not access other channels, Gmail, Drive, Contacts, or any Google data outside these three scopes.
```

### 3.4 How YouTube data is stored

```text
Connection data is stored in RelatiV's PostgreSQL database, in the social_accounts table. The fields are: the RelatiV user ID, platform ("youtube"), YouTube channel ID, channel name and handle, avatar URL, subscriber count text, OAuth access token, refresh token, token expiry, and a small JSON metadata field containing the uploads playlist ID and channel statistics.

Upload records are stored in youtube_upload_approvals (user ID, clip ID, channel ID, approved title, description, visibility, optional UTC release time, confirmation time, expiry, use time) and linked to scheduled_posts, which holds the post title, caption, hashtags, video URL, target platforms, status, YouTube video ID/URL, and error text. OAuth access and refresh tokens are encrypted at rest.

Tokens are stored server-side only. They are not sent to the browser, placed in URLs, or logged by the application code reviewed. Database and infrastructure access is restricted to the backend service and authorized operators.

[CONFIRM BEFORE SUBMISSION: database disk encryption at rest is enabled by the database provider. There is no application-level token encryption today; if the provider does not encrypt at rest, add it before launch.]
```

### 3.5 How YouTube data is used

```text
RelatiV uses YouTube data only to provide the user-facing features the user requested:

- connect and verify the user's YouTube channel;
- show the channel identity and basic statistics in the Socials screen;
- upload a Short only after the user previewed it and confirmed that specific upload;
- show views, watch time, average view duration/retention, likes, comments, and recent videos in the Analyse screen;
- troubleshoot failed uploads or analytics calls;
- secure the service and investigate abuse.

We do not use YouTube data for advertising, retargeting, profiling, creditworthiness, lending, surveillance, or sale to data brokers. We do not use YouTube API data to train general-purpose AI models. We do not use it for any secondary purpose that is not described in our privacy policy.
```

### 3.6 How YouTube data is shared

```text
We do not sell YouTube data. We do not share it with advertisers, data brokers, information resellers, or advertising networks.

We share YouTube API data only with service providers that help us run RelatiV, under contracts and only as needed. YouTube API data (channel metadata and analytics) is stored in our database/authentication hosting (Supabase) and is not sent to LLM providers. User-submitted or user-linked video content may be processed by media storage (Cloudflare R2), compute/transcription (RunPod), and language-model providers to generate the clips the user requested. Email delivery and payment processing receive only the account/billing data needed for those services.

We may disclose data if required by law, to investigate security abuse, or as part of a merger/acquisition with the user's consent where required by Google's policy.
```

### 3.7 Retention and deletion

```text
We keep the YouTube connection (tokens, channel metadata, and statistics) while the account is connected. Analytics reports are fetched on demand and are not stored as a separate historical dataset. Channel statistics and the uploads playlist ID in the connection record are refreshed when the user opens analytics or refreshes the connection.

Upload approvals and post records are kept for the user's calendar/history until the user deletes them or requests deletion.

When the user disconnects YouTube or submits a verified deletion request, we delete the stored YouTube API data as soon as possible and within 7 calendar days. Backup copies expire on our backup rotation [CONFIRM: number of days] and are not restored except for disaster recovery. If backups cannot be purged per user within 7 days, do not claim full 7-day deletion; either shorten backup retention or document and legally review the exception. We re-check authorization at least every 30 days and delete data if the token can no longer be refreshed [REQUIRED FIX in §8].

Deleting RelatiV's stored data does not delete videos or data on YouTube. Users must delete YouTube videos in YouTube Studio or another YouTube client.
```

### 3.8 Deletion and revocation instructions (user-facing copy)

**Target-state copy.** Publish this only after P0-D (programmatic token revocation) is implemented. The app currently exposes disconnect as a trash icon in the YouTube card; after the fix, it should also revoke the Google token.

```text
How to disconnect YouTube and delete the YouTube data RelatiV stores

1. Sign in to RelatiV at https://www.relativclips.com/login.
2. Open Dashboard -> Socials.
3. Find the YouTube card and click the trash/Disconnect icon.
4. Confirm. RelatiV deletes the stored OAuth tokens, channel name, handle, avatar, and statistics from its database.
5. RelatiV also revokes its Google token, so the connection cannot be reused.

To revoke Google's grant separately:
1. Go to https://myaccount.google.com/permissions.
2. Find RelatiV.
3. Click Remove access.

To request deletion of all RelatiV data:
Email legal@relativclips.com from the email address on your RelatiV account. Use the subject "YouTube data deletion request" and include your channel URL or channel ID. We verify ownership and delete live data within 7 calendar days, then confirm by email. Backup copies expire on our backup rotation.

Deleting RelatiV's stored data does not delete your videos or data on YouTube. To delete a video, use YouTube Studio.
```

**Support macro (paste into email replies):**

```text
Subject: Re: YouTube data deletion request - RelatiV

Thanks for contacting RelatiV. To delete the YouTube data we store for your channel, please reply from the email address on your RelatiV account with your channel URL or channel ID. We will verify ownership, delete the stored OAuth tokens, channel metadata, and cached statistics, and confirm within 7 calendar days.

This does not delete videos or data on YouTube. To remove a video, use YouTube Studio. You can also revoke RelatiV's access at any time at https://myaccount.google.com/permissions.

RelatiV Support
support@relativclips.com
```

### 3.9 YouTube API Services compliance answers

Use these for a YouTube API compliance questionnaire or a reviewer follow-up. They are written to be true after the P0 blockers and the P1 privacy/homepage fixes in §8.

| Question | Answer |
|---|---|
| Does RelatiV use YouTube API Services? | Yes. YouTube Data API v3 for channel/video metadata and uploads; YouTube Analytics API v2 for channel analytics. |
| Which scopes? | `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`. No broader YouTube scopes. |
| Do you display YouTube's Terms of Service? | Yes. The Terms page links to <https://www.youtube.com/t/terms> and states that using YouTube features means agreeing to the YouTube Terms of Service. |
| Do you have a privacy policy? | Yes: <https://www.relativclips.com/privacy>. It is linked on the homepage, in the footer, and on the OAuth consent screen. |
| Do users agree to the privacy policy before using the app? | Yes. Signup requires accepting the Terms of Service and Privacy Policy; the checkbox is required and the backend rejects signup without `accept_tos`. |
| Do you link Google's Privacy Policy? | Yes: <https://policies.google.com/privacy>. |
| Do you link Google's security settings page for revocation? | Yes. The privacy policy links to the exact policy URL <https://security.google.com/settings/security/permissions> (it resolves to the Google Account permissions page). |
| How can users delete stored data? | In-app Disconnect deletes the connection and revokes the token; email legal@relativclips.com for full deletion. We delete within 7 calendar days. |
| Do you sell YouTube data? | No. |
| Do you serve ads or use data for retargeting? | No. |
| Do you use YouTube data to train AI models? | No. We do not use YouTube API data to train general-purpose, generalized, or non-personalized AI/ML models. |
| Do humans read YouTube data? | Only when the user asks for support, when necessary for security/abuse investigation, or when required by law. Otherwise access is system-to-system. |
| How is data secured? | HTTPS/TLS in transit; server-side tokens; restricted database and infrastructure access; database encryption at rest [CONFIRM]. No tokens are exposed to the browser; the application code reviewed does not log tokens. |
| How long do you keep data? | Connection data while connected; analytics fetched on demand; deletion within 7 days of disconnect/verified request; backups per rotation [CONFIRM]. |
| Do you use YouTube data to create derived metrics? | We display YouTube-provided metrics plus simple totals/averages for the connected channel. We do not create cross-channel benchmarks, sell derived metrics, or use YouTube data for advertising. [REVIEW: see §8, P2-M.] |
| Do you download YouTube audiovisual content through the API? | No. The three scopes do not grant download rights, and we do not use YouTube API Services to download videos. [CAUTION: if the product downloads user-provided YouTube URLs with yt-dlp, keep that out of the OAuth demo and get separate legal review; see §4.6.] |
| Do you collect YouTube usernames/passwords? | No. Authentication is Google OAuth 2.0; RelatiV never asks for or stores YouTube login credentials. |
| Do you offer an API service that exposes YouTube data to third parties? | No. RelatiV is an end-user application, not a YouTube API proxy or data resale service. |
| Do you scrape YouTube? | No. |
| Do you use undocumented APIs? | No. |
| Do you comply with the YouTube API Services Terms and Developer Policies? | Yes, and we will provide evidence if requested. |
| What is your quota need? | Default quota is sufficient for launch (100 uploads/day). We will request an audit/quota extension if usage exceeds it. |
| Is the app child-directed? | No. RelatiV is not directed to children under 13. Uploads are marked `selfDeclaredMadeForKids=false`. |

**Limited Use statement to add to the privacy page (Google's recommended wording):**

```text
RelatiV's use of information received from Google APIs will adhere to the Google API Services User Data Policy, including the Limited Use requirements.
```

### 3.10 Reviewer testing instructions

Send this in the review email thread, not in a public form. Do not commit passwords.

```text
Reviewer access - RelatiV YouTube integration

Login URL: https://www.relativclips.com/login
Review account: [REVIEW_ACCOUNT_EMAIL]
Password: sent separately by email
2FA: disabled on the review account

Steps:
1. Sign in with the review account using email/password. Do not use "Sign in with Google"; that is a separate login project and would show a second consent screen.
2. Open Dashboard -> Socials -> Connect YouTube.
3. Choose a test Google account and a test YouTube channel.
4. The consent screen will show "Google hasn't verified this app" because this submission is the verification request. Continue to the consent screen.
5. Confirm the consent screen shows RelatiV and all three scopes: manage your YouTube videos, view your YouTube account, and view YouTube Analytics reports.
6. Approve. You should return to RelatiV with the channel card visible.
7. Open a rendered clip -> Publish to YouTube -> preview, choose Unlisted, confirm -> publish. Confirm the video appears in YouTube Studio.
8. Open Analyse -> YouTube. Confirm views/watch time/retention or the available metrics.
9. Open Socials -> YouTube -> Disconnect. Confirm the card is removed.
10. Open https://myaccount.google.com/permissions, confirm RelatiV is listed, and remove its access.

Notes:
- The app is intentionally gated to allowlisted accounts until Google approves the verification. The review account is allowlisted.
- The reviewer account has a pre-rendered clip ready so you do not need to wait for a new render.
- If you need a different test channel or a fresh upload, reply to this email and we will prepare it.
```

---

## 4. Demo video: 2-3 minute script

> **Do not record the final demo until P0-A (working publish path) and P0-B (privacy selector) are fixed.** The script below assumes a real Unlisted upload is possible. If it is not, the correct status is NO-GO, not a mock upload.

### 4.1 What the video must contain

Google's requirements:

- The **end-to-end flow**, including the OAuth grant.
- The **same application** submitted for verification: same name, branding, and UI.
- The **complete OAuth consent screen**, with the **exact scopes** requested, in **English**.
- The app functionality that uses **each** requested scope.
- A link Google can access (YouTube unlisted is fine; Google Drive is also accepted).
- Narration or text callouts are strongly recommended.

Source: [Demo Video](https://support.google.com/cloud/answer/13804565), [Verification requirements](https://support.google.com/cloud/answer/13464321).

### 4.2 Script (target 2:45)

| Time | Screen | Narration / action |
|---|---|---|
| 0:00-0:10 | Title card: RelatiV logo, "YouTube OAuth verification demo", date, OAuth client ID `<YOUTUBE_OAUTH_CLIENT_ID>` | "This is RelatiV, a clip studio for creators. This demo shows the complete YouTube connection, upload, analytics, and deletion flow. The OAuth client ID is shown on screen." |
| 0:10-0:22 | RelatiV login page. Sign in with email/password (not Google). Dashboard loads. | "I'm signing in to RelatiV with email and password. I'm using a test creator account and a test YouTube channel." |
| 0:22-0:35 | Dashboard -> Socials. YouTube card. Click **Connect YouTube**. | "I'll open Socials and connect my YouTube channel. This starts the OAuth flow." |
| 0:35-0:50 | Google account chooser. Choose the test Google account. | "RelatiV redirects to Google. I'll choose the test channel's Google account." |
| 0:50-1:20 | Google consent screen. If the unverified warning appears, show it for 2 seconds. Then show the full consent screen. Expand **See details** / **View details** so all three scopes are visible. Point to app name, logo, privacy, terms. | "This warning is expected because this is the verification submission. Here is the full consent screen. RelatiV is requesting three scopes: manage your YouTube videos, for the upload; view your YouTube account, for the channel and video metadata; and view YouTube Analytics reports, for watch time and retention. We are not requesting full account management or revenue data." |
| 1:20-1:30 | Click **Allow/Continue**. Redirect back to RelatiV. Channel card shows name, handle, avatar. | "Google returned to RelatiV. The backend verified that all three scopes were granted, and the channel card now shows the connected channel." |
| 1:30-2:00 | Open a rendered clip. Click **Publish to YouTube**. Show the preview, the editable title and description, and the destination channel. Choose **Unlisted**. Press **Confirm and publish**. Cut to YouTube Studio showing the uploaded Short with **Unlisted** visibility. | "I'll publish a clip I already reviewed. I choose Unlisted for this test. This confirm button covers this one clip, and it expires in ten minutes. RelatiV uses the upload scope only for this user-initiated upload. The video is now in YouTube Studio, set to Unlisted." |
| 2:00-2:25 | Back in RelatiV. Analyse -> YouTube. Show views, watch time, average retention, likes/comments, recent videos. | "Back in RelatiV, the Analyse screen uses the Analytics scope to show views, watch time, average retention, likes, and comments for this channel. The video list uses the read-only YouTube Data API scope." |
| 2:25-2:45 | Socials -> YouTube -> trash/Disconnect. Confirm. Card disappears. Then Google Account -> Security -> Third-party access -> RelatiV -> Remove access. Show confirmation. | "Finally, I'll disconnect. RelatiV deletes the stored tokens and channel metadata. I'll also revoke the Google grant here. RelatiV deletes stored YouTube data within seven days of a verified request." |
| 2:45-2:55 | Closing card: RelatiV logo, privacy URL, support email. | "That's the full lifecycle. Privacy policy and support contact are on screen. Thank you." |

### 4.3 Recording checklist

**Before recording**

- [ ] App name is **RelatiV** everywhere: Google Auth Platform, homepage, consent screen, demo title card.
- [ ] Branding is verified and **published**; the consent screen shows the RelatiV name/logo.
- [ ] OAuth client is the correct Web client in `relativ-youtube-prod`; redirect URI exact.
- [ ] All three scopes are registered in Data Access and requested by the app.
- [ ] Test Google account is a test user (if still Testing) or an allowlisted production account.
- [ ] Backend `YOUTUBE_OAUTH_TEST_EMAILS` includes the RelatiV account email; backend restarted.
- [ ] Test YouTube channel has a real video and enough analytics data to show non-zero metrics.
- [ ] A rendered clip is ready in the test account; no waiting for a render on camera.
- [ ] Privacy selector is implemented; upload can be **Unlisted**.
- [ ] Disconnect revokes the Google token. Showing Google revocation separately is additional evidence, not a substitute for the app-side revoke.
- [ ] Clean browser profile: no extensions, no bookmarks bar, no notifications, no personal tabs, 100% zoom.
- [ ] Screen recording at 1080p/30fps, system audio + microphone, English.
- [ ] Google account language is English; consent screen language selector shows English.

**During recording**

- [ ] Show the app name, logo, and OAuth client ID.
- [ ] Show the complete consent screen; do not cut or speed up the scope list.
- [ ] Expand the details so all three scopes are readable.
- [ ] Show the channel card after redirect.
- [ ] Show a real upload, not a mock success message.
- [ ] Show YouTube Studio with the uploaded video and its visibility.
- [ ] Show real analytics, not zeros or placeholder charts.
- [ ] Show disconnect and Google revocation.
- [ ] Keep it under 3 minutes if possible.

**After recording**

- [ ] Watch the full video at 720p and 1080p; text must be legible.
- [ ] Confirm no secrets, tokens, client secret, API keys, or personal data are visible.
- [ ] Confirm the video does not reveal other users' channels or customer data.
- [ ] Upload to YouTube as **Unlisted** with a clear title, e.g. "RelatiV - YouTube OAuth verification demo - December 2026".
- [ ] Confirm the link opens in an incognito window without login.
- [ ] Do not delete the video after submission; Google may re-check it.
- [ ] Save the raw recording and the final URL in the evidence log (§7.4).

### 4.4 What not to show

- **Client secret, API keys, OAuth tokens, `.env` files, server terminals, database rows with tokens.** If you show the Clients page for the client ID, crop or blur the secret.
- **Other users' channels, customer names, personal Gmail inboxes, or real customer analytics.**
- **Mock data, hardcoded analytics, fake upload success, or a test harness pretending to be the app.** Google can test the live app and compare.
- **A different app, old logo, old name, or a staging deployment with different branding.**
- **The YouTube download flow, yt-dlp, "download any YouTube video" messaging, or unlicensed source footage.** The three scopes do not grant download rights, and YouTube's developer policies restrict downloading/caching audiovisual content without prior written approval.
- **Copyrighted music or footage you do not own.** Use an owned demo clip.
- **Cuts that skip the consent screen or hide scopes.** If the consent screen is cut, the demo is not credible.
- **The unverified warning edited out.** If it appears, show it briefly and explain it is expected; do not pretend the app is verified.
- **Error stack traces, 500 pages, or a broken upload.** Fix and re-record.
- **Google Cloud billing details or unrelated Google Cloud resources.** Showing the project ID is fine; showing secrets is not.
- **Browser notifications, bookmarks, extensions, or personal tabs.** Use a clean profile.

### 4.5 If the upload or analytics is empty

- **Upload fails:** do not fake it. Check the OAuth token scopes, YouTube Data API enablement, quota, video format, and redirect. Fix, retest, re-record.
- **Analytics is empty:** use a test channel with existing videos and real views; Analytics API may not return rows for a brand-new video for 24-48 hours. If the channel has no data, the demo cannot show the Analytics scope convincingly. Treat this as a blocker, not a pass.
- **Consent screen does not show all scopes:** check the app's requested scopes, the Data Access registration, and whether the user unchecked a scope. The callback rejects partial grants; fix and reconnect.
- **Consent screen shows only the domain, not RelatiV:** branding is not published. Go back to §2 Phase 3.

### 4.6 YouTube source-download caution

RelatiV's core product accepts YouTube links and may download source video for clipping. That is separate from the three OAuth scopes and from YouTube API Services data access. YouTube's developer policies prohibit downloading, importing, backing up, caching, or storing copies of YouTube audiovisual content without YouTube's prior written approval. The three scopes do **not** grant download rights.

For this verification:

- Use a locally owned/uploaded video in the demo, not a downloaded YouTube video.
- Do not show or describe yt-dlp or any downloader as part of the OAuth-authorized flow.
- Do not tell Google that the YouTube scopes authorize downloads.
- Get separate legal/compliance review for the source-download workflow before scaling it. This pack does not approve it.

Source: [YouTube API Services Developer Policies, III.E.1](https://developers.google.com/youtube/terms/developer-policies#e.-handling-youtube-data-and-content).

---

## 5. Required forms, fields, and URLs

### 5.1 Branding page

URL: <https://console.cloud.google.com/auth/branding?project=relativ-youtube-prod>

| Field | Value | Notes |
|---|---|---|
| **App name** | `RelatiV` | Must match the homepage, logo, consent screen, and demo. Do not use "YouTube" or "RelatiV for YouTube" in the app name. |
| **User support email** | `support@relativclips.com` | Must be selectable in the dropdown: a Google Account you control, or a Google Group managed by the logged-in user. If it is not selectable, use the founder's Google Account or create a Google Group. Confirm it is monitored. |
| **App logo** | `brand/relativ-app-icon-1024.png`, exported to **120x120 PNG**, under 1MB | Square, actual RelatiV mark, no Google/YouTube trademarks. Verify it matches the live favicon/logo. |
| **App home page** | `https://www.relativclips.com/` | Use the final `www` URL; it returns 200 with no redirect (verified 14 Dec 2026). The apex `https://relativclips.com/` redirects 308 to `www`; use the final URL in the form. |
| **App privacy policy** | `https://www.relativclips.com/privacy` | Live, 200, same domain, no login. Must match the link on the homepage and consent screen. |
| **App terms of service** | `https://www.relativclips.com/terms` | Live, 200, same domain. |
| **Authorized domains** | `relativclips.com` | Top private domain. Do not add `www.relativclips.com` or `api.relativclips.com` separately unless the console requires it; the root covers subdomains. Must be verified in Search Console as a **Domain property** by a project owner/editor. |
| **Developer contact information** | `support@relativclips.com`, `legal@relativclips.com`, founder Google Account | Google sends review email here. Keep it current. At least one human owner/editor must be reachable; Google recommends no more than 15. |

### 5.2 Audience page

URL: <https://console.cloud.google.com/auth/audience?project=relativ-youtube-prod>

| Field | Value | Notes |
|---|---|---|
| **User type** | `External` | Internal requires a Workspace organization; Personal is only the creator. Neither fits a public product. |
| **Publishing status** | `Testing` -> `In production` | Click **Publish app** only after Phase 0 and the pre-publish checklist pass. |
| **Test users** | `deeprajsharma780@gmail.com`, `siddharthc0505c@gmail.com`, `testclipsdeepraj@gmail.com` | Add **before** publishing. After publishing, the test-user list is no longer editable. Test authorizations expire after 7 days. |

### 5.3 Clients page

URL: <https://console.cloud.google.com/auth/clients?project=relativ-youtube-prod>

| Field | Value | Notes |
|---|---|---|
| **Application type** | `Web application` | Server-side OAuth code flow. |
| **Name** | `RelatiV Web (YouTube)` | Any clear name; must be recognizable to reviewers. |
| **Authorized JavaScript origins** | `https://www.relativclips.com` (only if your frontend calls Google directly) | The YouTube flow is backend-driven; origins may not be required. Do not add unrelated origins. |
| **Authorized redirect URIs** | `https://api.relativclips.com/api/v1/socials/oauth/youtube/callback` | Exact match, HTTPS, no trailing slash. This is the only redirect URI needed for the YouTube client. |
| **Client secret** | Never show, commit, or paste into chat | Store in the server environment/secret file. Rotate if exposed. |

**Server-side configuration to confirm (never commit these values):**

```text
GOOGLE_CLIENT_ID=<Web client ID from relativ-youtube-prod>
GOOGLE_CLIENT_SECRET=<server secret>
PUBLIC_API_URL=https://api.relativclips.com
FRONTEND_URL=https://www.relativclips.com
YOUTUBE_OAUTH_PUBLIC=false
YOUTUBE_OAUTH_TEST_EMAILS=<demo account, reviewer account, other testers>
```

Use `https://www.relativclips.com` for `FRONTEND_URL` so the callback lands on the canonical host without an extra apex-to-www redirect. Do not set `YOUTUBE_OAUTH_PUBLIC=true` before Google approves the scopes.

**Do not reuse the Supabase login client for YouTube.** The login project is `relativ-auth-prod` (`428748246111`). If the YouTube client also contains a Supabase callback (`https://<project-ref>.supabase.co/auth/v1/callback`), Google's authorized-domain rules can force you to verify `supabase.co`, which you do not own. Use a dedicated Web client in `relativ-youtube-prod` with only the backend callback. Keep the login client separate.

**All OAuth clients in the project must be production-ready.** Google's FAQ suggests deleting clients that are not ready before submitting. If there is an old/stale client in `relativ-youtube-prod`, remove it before submission. The demo must show all OAuth clients in the project; one client is simplest.

### 5.4 Data Access page

URL: <https://console.cloud.google.com/auth/scopes?project=relativ-youtube-prod>

Add exactly these three scopes. Do not add `youtube`, `youtube.force-ssl`, `yt-analytics-monetary.readonly`, or any other scope "for later."

| Scope | Consent-screen description | Justification |
|---|---|---|
| `https://www.googleapis.com/auth/youtube.upload` | Manage your YouTube videos | Publish a user-approved Short via `videos.insert`; no other write actions. |
| `https://www.googleapis.com/auth/youtube.readonly` | View your YouTube account | Read the connected channel identity, uploads playlist, video metadata, and public statistics. |
| `https://www.googleapis.com/auth/yt-analytics.readonly` | View YouTube Analytics reports for your YouTube content | Read views, watch time, average view duration/retention, likes, and comments for the connected channel. |

Paste the justifications from §3.2. If the form has a single "additional information" field, paste all three with their scope URLs.

### 5.5 Verification Centre

URL: <https://console.cloud.google.com/auth/verification?project=relativ-youtube-prod>

Field labels can change between console versions. Map by content, not by exact label.

| Field / step | What to provide |
|---|---|
| **Branding status** | Must show published/verified. If it says "Need to fix issues," fix branding before data access. |
| **Data access status** | `Needs verification` / `Prepare for verification`. |
| **Scope justification** | §3.2, one per scope. |
| **Demo video URL** | YouTube **Unlisted** link from §4. Do not use a private video Google cannot open. |
| **App purpose / description** | §3.1. |
| **Data access/use/storage/sharing/retention/deletion** | §3.3-§3.7. Use the exact claims you can support. |
| **Limited Use declaration** | Confirm; add the statement in §3.9 to the privacy page. |
| **Privacy policy URL** | `https://www.relativclips.com/privacy` |
| **Terms URL** | `https://www.relativclips.com/terms` |
| **Homepage URL** | `https://www.relativclips.com/` |
| **Contact email** | `support@relativclips.com` and the developer contact. |
| **Additional documentation links** | Up to 3, if the form allows: privacy, terms, homepage. Do not upload this internal pack. |
| **Reviewer instructions** | Send via email thread, not the public form. Use §3.10 without the password. |

### 5.6 Search Console / authorized domain verification

Google requires:

- The authorized domain must be verified by a Google Account that is a **Project Owner** (or Editor) on the Google Cloud project.
- Use the **Domain property (DNS-level)** method, not a URL-prefix or "Site" property.
- A Domain property covers `www`, `api`, and other subdomains.

Steps (founder action; this pack does not change DNS):

1. Sign in to <https://search.google.com/search-console> with the Google Account that is an owner/editor on `relativ-youtube-prod`.
2. Add property -> **Domain** -> `relativclips.com`.
3. Add the provided DNS TXT record at the registrar.
4. Click **Verify**.
5. Confirm the property is verified and the account is a project owner/editor.
6. If the domain was previously verified by a different account, add that account as a project owner or re-verify with the correct account. Google's system will not recognize ownership from an unrelated account.

Source: [Domain Verification](https://support.google.com/cloud/answer/13804266), [Brand verification: authorized domains](https://developers.google.com/identity/protocols/oauth2/production-readiness/brand-verification#authorized-domains).

### 5.7 Legal pages: current status and required changes

Live check on 14 Dec 2026:

| URL | Status | Notes |
|---|---|---|
| `https://www.relativclips.com/` | 200, no redirect | Public, describes the product, footer links privacy/terms. |
| `https://www.relativclips.com/privacy` | 200, no redirect | Has a YouTube API Services section, Google Privacy Policy link, YouTube ToS link, revocation link, retention/deletion summary. |
| `https://www.relativclips.com/terms` | 200, no redirect | Links YouTube ToS and Google Privacy Policy; states users agree to YouTube ToS when using YouTube features. |
| `https://api.relativclips.com/health` | 200 | Redirect host reachable. |

**Gaps to fix before submission (content changes, not code in this task):**

- [ ] Add the exact Limited Use statement from §3.9.
- [ ] Add a **7-calendar-day** deletion commitment for YouTube API data after disconnect/verified request.
- [ ] Add the exact Google security settings link `https://security.google.com/settings/security/permissions` (the current page uses `https://myaccount.google.com/permissions`; both resolve, but the policy names the former).
- [ ] Add a sentence about human access: staff do not read YouTube data except for support with consent, security, or legal requirements.
- [ ] Add backup retention period (confirm the real number; do not invent it).
- [ ] Add 30-day token revalidation/deletion statement **after** the scheduled job exists.
- [ ] Add a YouTube-specific retention line: tokens/channel metadata while connected; analytics fetched on demand; scheduled post records until deleted.
- [ ] Add a short in-product YouTube data notice next to **Connect YouTube**, with links to the privacy policy and YouTube's Terms of Service. Suggested copy: "RelatiV will access your channel name, videos, and analytics to publish clips you approve and show their performance. You can disconnect at any time. By connecting, you agree to our Privacy Policy and YouTube's Terms of Service."
- [ ] Add a public homepage section explaining the YouTube connection and why the scopes are requested. Suggested copy:

```text
Publish to YouTube, on your terms
Connect your channel to review the clips RelatiV makes, publish a Short you approve, and see how it performs. RelatiV requests only the YouTube upload, channel read, and analytics read permissions needed for those features. We never post without your approval. Read our Privacy Policy.
```

- [ ] Confirm the privacy policy is linked on the homepage and matches the consent-screen URL exactly.
- [ ] Confirm the privacy policy is HTML on a dedicated page, not a PDF or iframe.

### 5.8 Developer contact and review email

- **User support email:** `support@relativclips.com` (or a selectable Google Account/Group).
- **Developer contact:** add `support@relativclips.com`, `legal@relativclips.com`, and the founder's Google Account.
- **Project owners/editors:** ensure at least one human owner/editor is reachable. Google sends review email to these addresses.
- **Check spam** for `api-oauth-support@google.com`.
- **Respond within Google's deadlines.** A request can time out after **90 days** of inactivity.

---

## 6. Common rejection reasons and how to avoid them

These are drawn from Google's published "Examples of Common Issues" and verification requirements. They are not a guarantee of approval, but each is preventable.

| # | Likely finding | Why it happens | How to avoid it in this submission |
|---|---|---|---|
| 1 | "We are unable to access the video link" | Private video, expired Drive link, restricted YouTube video | Upload as **Unlisted** on YouTube; test in incognito; keep it available after submission. |
| 2 | "Your demo video does not show the same application" | Demo uses staging, old logo/name, or a different app | Record in production after branding is published; use the same RelatiV name/logo/UI as the consent screen. |
| 3 | "Your demo does not show the OAuth consent screen workflow" | Video starts after consent, or cuts the scope list | Show the full consent screen; expand details; show all three scopes; do not cut. |
| 4 | "The video does not sufficiently demonstrate functionality" | Only shows connection, not upload/analytics | Show connect -> upload -> analytics -> disconnect/revoke; narrate each scope. |
| 5 | "The consent screen does not show the requested scopes" | Scopes missing from Data Access, or user unchecked one | Register exactly three scopes; reconnect; expand the consent details. |
| 6 | "The consent screen language is not English" | Google account language is not English | Switch the Google account/consent screen language to English before recording. |
| 7 | "Scope justification is insufficient" | Generic "we need YouTube access" text | Use §3.2: exact API calls, user-facing feature, why narrower scopes fail. |
| 8 | "Scopes are for future enhancements" | Requesting scopes/features not implemented | Do not request anything not shown in the demo; remove unused scopes/clients. |
| 9 | "Scopes on the consent screen differ from the submission" | Code requests a scope not registered, or vice versa | Register exactly the three scopes; search the code for any other Google scopes; remove them. |
| 10 | "Privacy policy is unresponsive / improperly formatted" | PDF, iframe, login wall, 404 | Keep the HTML page at `/privacy`, public, 200, no login. |
| 11 | "Privacy policy is not associated with the app/brand" | Hosted on a different domain or missing the app/company name | Host on `relativclips.com`; name RelatiV and 80 Galaxy Media; link from homepage and consent screen. |
| 12 | "Privacy policy does not state what data is accessed / how it is used / shared / protected / retained / deleted" | Generic policy | Add the specific YouTube section from §3.3-§3.7; include Google data, storage, sharing, security, retention, deletion. |
| 13 | "Privacy policy says data is used for ads/AI training/sale" | Boilerplate or broad AI language | State no sale, no ads, no general AI training; keep the Limited Use statement. |
| 14 | "Homepage is unresponsive / behind login / does not describe the app" | Marketing page with login-only content | Keep public homepage; add a YouTube connection/data-use section; link privacy. |
| 15 | "Homepage URL redirects to a different domain" | Apex -> www redirect | Use the final `https://www.relativclips.com/` URL in the form. |
| 16 | "Homepage does not link to privacy policy" | Footer link missing or hidden | Add a visible footer/header privacy link; confirm it matches the consent screen. |
| 17 | "App name/logo does not match the submission" | Old logo, different name, or generic logo | Use RelatiV and the actual app icon everywhere; verify branding before recording. |
| 18 | "App name/logo impersonates Google/YouTube" | Using YouTube marks in the app name/logo | Use RelatiV; use YouTube name/icon only descriptively, following branding guidelines. |
| 19 | "Authorized domain is not verified" | URL-prefix only, wrong account, or missing DNS | Verify `relativclips.com` as a **Domain property** with a project owner/editor. |
| 20 | "Request exceeds authorized domain limit" | More than 10 domains | Use only `relativclips.com`; remove unused redirects/origins/domains. |
| 21 | "Reviewer cannot log in / test the app" | Login wall, 2FA, no credentials, backend gate | Provide a review account, disable 2FA, allowlist the account, send instructions/password separately. |
| 22 | "App is in Testing" | Submitting before publishing | Publish app first; verification only applies to production. |
| 23 | "Verification request cancelled" | Switched back to Testing/Internal, removed scopes, changed config mid-review | Do not toggle status or scopes during review. Fix before submitting. |
| 24 | "Rejected: Frequent Requests" | Multiple submissions in a short period | Submit once; wait 24 hours after a rejection/cooldown. |
| 25 | "Rejected: Timeout" | Did not respond to Google for 90 days | Monitor email/Verification Centre; respond promptly. |

---

## 7. Go/no-go checklists

### 7.1 Before clicking **Publish app**

**Hard gates — if any is unchecked, NO-GO.**

- [ ] The YouTube integration works end-to-end in Testing with an allowlisted test account.
- [ ] A real rendered clip was uploaded from the app to a test channel and appears in YouTube Studio.
- [ ] The upload can be set to **Unlisted** (privacy selector implemented).
- [ ] The app does not append/modify title/description without explicit user consent.
- [ ] Real Analytics API data appears in the app for the test channel (not zeros, not mocked).
- [ ] Disconnect deletes the stored connection and revokes the Google token.
- [ ] A 30-day token revalidation/deletion job exists (or a documented manual process with evidence).
- [ ] The privacy policy includes access/use/storage/sharing/retention/deletion, the Limited Use statement, the 7-day deletion commitment, human access, and the exact Google security link.
- [ ] The homepage is public, describes the product, and links the privacy policy.
- [ ] `relativclips.com` is verified as a **Domain property** in Search Console by a project owner/editor.
- [ ] The OAuth client is a dedicated Web client in `relativ-youtube-prod` with the exact redirect URI, no Supabase callback, and no stale clients.
- [ ] YouTube Data API v3 and YouTube Analytics API are enabled in the project.
- [ ] The three scopes are registered in Data Access; no extra Google scopes are requested by the code.
- [ ] Branding fields are complete and match the live site; logo is 120x120, square, <1MB, no Google/YouTube marks.
- [ ] Test users are added (before publishing) and the backend allowlist matches.
- [ ] The reviewer account is ready, allowlisted, 2FA off, with a pre-rendered clip and instructions.
- [ ] The backend gate `YOUTUBE_OAUTH_PUBLIC=false` will remain closed after publishing.
- [ ] There is no public traffic that could burn the 100-user cap.

**If all hard gates pass**, publish. If not, stay in Testing.

### 7.2 Before clicking **Submit for verification**

**Hard gates — if any is unchecked, NO-GO.**

- [ ] App status is **In production**.
- [ ] Branding is **verified and published**, and the consent screen shows RelatiV + logo.
- [ ] Branding is published/verified. If you just completed a new branding verification, you published the compliant result within 7 days. If it sat unpublished for longer, re-verify and publish before submitting. If branding was already published, no action.
- [ ] Data Access has exactly the three scopes; justifications are pasted.
- [ ] The final demo video is 2-3 minutes, English, shows all three scopes, a real upload, real analytics, and disconnect/revoke.
- [ ] The demo URL is an accessible YouTube **Unlisted** link; it opens in incognito.
- [ ] The demo shows the same app/name/logo as the submission.
- [ ] No secrets, tokens, customer data, or mock data appear in the video.
- [ ] The privacy/terms/homepage URLs return 200 without login and match the consent screen.
- [ ] The privacy policy has the Limited Use statement and 7-day deletion commitment, with no backup-retention contradiction.
- [ ] The Connect YouTube card shows a short YouTube data notice with privacy and YouTube ToS links.
- [ ] The developer contact/support email is monitored, and the project owner/editor list is current.
- [ ] The reviewer account is allowlisted and the instructions/password are ready to send.
- [ ] The evidence log (§7.4) is complete.
- [ ] You have not submitted the same request multiple times; you are submitting once.

### 7.3 After approval

- [ ] Verification Centre shows **Verified**.
- [ ] Test with a Google Account that was never a test user.
- [ ] Set `YOUTUBE_OAUTH_PUBLIC=true` and deploy/restart.
- [ ] Confirm a non-test user can connect, upload an unlisted Short, and see analytics.
- [ ] Confirm the unverified warning is gone for the approved scopes.
- [ ] Monitor the 100 uploads/day quota; request an audit/quota extension if needed.
- [ ] Keep the demo video and evidence for future reviews.
- [ ] Do not change app name/logo/scopes without re-verification.
- [ ] Revisit privacy policy and data processes annually.

### 7.4 Evidence log (fill after recording)

| Evidence | Required | Location / URL | Status |
|---|---|---|---|
| Consent screen recording (full, all 3 scopes) | Yes | `[path/URL]` | `[ ]` |
| Final demo video (YouTube Unlisted) | Yes | `[URL]` | `[ ]` |
| Uploaded Short URL (Unlisted) | Yes | `[URL]` | `[ ]` |
| YouTube Studio screenshot showing visibility | Yes | `[path]` | `[ ]` |
| Analytics screenshot with channel + date | Yes | `[path]` | `[ ]` |
| OAuth callback success (no tokens) | Yes | `[path]` | `[ ]` |
| Disconnect confirmation | Yes | `[path]` | `[ ]` |
| Google permissions revocation | Yes | `[path]` | `[ ]` |
| Search Console Domain property | Yes | `[path]` | `[ ]` |
| Branding status screenshot | Yes | `[path]` | `[ ]` |
| Data Access scopes screenshot | Yes | `[path]` | `[ ]` |
| Privacy/terms/homepage 200 checks | Yes | `[date/output]` | `[ ]` |
| Reviewer account + instructions | Yes | `[secure location]` | `[ ]` |
| Submission confirmation / case ID | Yes | `[email/URL]` | `[ ]` |

**Do not fill this table with guesses.** If an item is missing, it is a blocker, not a pass.

---

## 8. Current build: evidence and gaps

This section is a factual review of the repository at the time of this document. It is not a code change request in this task; it is a list of what must be true before submission.

### 8.1 What exists

| Area | Evidence |
|---|---|
| OAuth start/callback | `backend/routers/socials_router.py:222` (`/oauth/{platform}/start`), `:253` (`/oauth/{platform}/callback`) |
| Scopes | `backend/services/social_publishing.py:48-52` — exactly the three scopes |
| OAuth URL | `build_google_oauth_url` with `access_type=offline`, `prompt=consent` (`backend/services/social_publishing.py:768`) |
| Token refresh | `refresh_youtube_token` (`backend/services/social_publishing.py:81`) |
| Channel info | `fetch_youtube_channel_info` (`backend/services/social_publishing.py:116`) |
| Analytics | `fetch_youtube_analytics` (`backend/services/social_publishing.py:223`) |
| Upload | `publish_to_youtube` (`backend/services/social_publishing.py:554`) |
| Connection storage | `social_accounts` table (`backend/database/models.py:418`) |
| Scheduled posts | `scheduled_posts` table (`backend/database/models.py:442`) |
| Test gate | `YOUTUBE_OAUTH_PUBLIC` / `YOUTUBE_OAUTH_TEST_EMAILS` (`backend/routers/socials_router.py:63-70`) |
| Signup TOS acceptance | `accept_tos` required (`backend/routers/auth_router.py:312`); checkbox (`frontend-next/src/app/(auth)/signup/page.tsx:302`) |
| Legal pages | `frontend-next/src/app/privacy/page.tsx`, `frontend-next/src/app/terms/page.tsx`; live 200 on 14 Dec 2026 |

### 8.2 Gaps

| ID | Severity | Gap | Action before submission |
|---|---|---|---|
| P0-A | **Blocker** | Clip inspector posts to `/api/v1/socials/publish` with `schedule_time`; backend route is `/api/v1/socials/schedule` and expects `scheduled_at` (`ClipInspectorModal.tsx:197-206`, `socials_router.py:551`) | Confirm the actual publish path; fix the endpoint/field wiring or use the working path in the demo. Do not record a broken flow. |
| P0-B | **Blocker** | Upload hardcodes `privacyStatus: "public"` (`social_publishing.py:577`) | Add a public/private/unlisted selector and pass the user's choice. YouTube RMF requires it. |
| P0-C | **Blocker** | App appends `#Shorts` to the description without consent (`social_publishing.py:567-568`) | Remove the automatic append, or add explicit user consent and show it in the UI. |
| P0-D | **Blocker** | Disconnect deletes the row but does not call Google's revoke endpoint (`socials_router.py:507-525`) | Call `https://oauth2.googleapis.com/revoke` with the token on disconnect, then delete the row. |
| P0-E | **Blocker** | No scheduled 30-day token revalidation/deletion | Add a job that refreshes/validates tokens and deletes data when a token cannot be refreshed. |
| P0-F | **Blocker** | No committed real upload/analytics evidence; no test for `publish_to_youtube` | Run a live test, record the evidence, and add a regression test if possible. |
| P1-G | High | Privacy page lacks the exact Limited Use statement, 7-day deletion, human access, backup retention, and exact Google security link | Update the privacy page copy; confirm the legal owner approves. |
| P1-H | High | Homepage does not explain the YouTube channel connection or why the scopes are requested | Add the public section in §5.7. |
| P1-I | High | Tokens are plain `Text` columns; no application-level encryption | Confirm database disk encryption at rest; consider application-level encryption/secret manager. |
| P1-J | High | Reviewer access is gated and not yet prepared | Create the review account, allowlist it, disable 2FA, prepare a clip and instructions. |
| P1-K | Medium | Disconnect is a trash icon with a vague title | Rename to "Disconnect & delete data"; show a confirmation that explains what is deleted. |
| P1-L | Medium | No in-product YouTube data notice near Connect YouTube | Add the short notice and links in §5.7. |
| P2-M | Medium | Analytics view computes totals/averages from API data | Review YouTube's derived-metrics policy; avoid proprietary scores/benchmarks from YouTube data. If needed, use the audit/quota form. |
| P2-N | Medium | 100 uploads/day quota | Monitor usage; request an audit/quota extension when needed. |
| P2-O | Low | No incremental auth, granular permission UX, or Cross-Account Protection (RISC) | Post-approval hardening; not a blocker for these three scopes. |

### 8.3 Claims that must not be made

- Do not say "Google verified RelatiV" until the Verification Centre says **Verified**.
- Do not say "the app is approved for public YouTube uploads" while it is in Testing or unverified production.
- Do not say "we passed the YouTube audit" as a substitute for OAuth verification.
- Do not say "users can connect without limits" before the 100-user cap is removed.
- Do not say "we delete data within 7 days" unless the deletion process and backups actually meet that commitment.
- Do not say "we revoke the token on disconnect" until the revoke call is implemented.
- Do not say "we do not modify user content" while the app appends `#Shorts`.
- Do not present mock analytics or a mock upload as real evidence.

---

## 9. Official sources

All links accessed 14 December 2026.

### OAuth verification

- [Verification requirements](https://support.google.com/cloud/answer/13464321)
- [Submitting your app for verification](https://support.google.com/cloud/answer/13461325)
- [When is verification not needed](https://support.google.com/cloud/answer/13464323)
- [OAuth verification FAQ](https://support.google.com/cloud/answer/13463817)
- [Manage App Audience](https://support.google.com/cloud/answer/15549945)
- [Manage OAuth App Branding](https://support.google.com/cloud/answer/15549049)
- [Manage App Data Access](https://support.google.com/cloud/answer/15549135)
- [Brand verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/brand-verification)
- [Demo Video](https://support.google.com/cloud/answer/13804565)
- [App Privacy Policy](https://support.google.com/cloud/answer/13806988)
- [App Homepage](https://support.google.com/cloud/answer/13807376)
- [App Identity & Branding](https://support.google.com/cloud/answer/13804963)
- [Domain Verification](https://support.google.com/cloud/answer/13804266)
- [Requesting Minimum Scopes](https://support.google.com/cloud/answer/13807380)
- [In-app Testing](https://support.google.com/cloud/answer/13807382)
- [Brand Approvals & Auto-Cancellations](https://support.google.com/cloud/answer/16868008)

### Google API and YouTube policies

- [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)
- [YouTube API Services Terms of Service](https://developers.google.com/youtube/terms/api-services-terms-of-service)
- [YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies)
- [Requirements for Minimum Functionality](https://developers.google.com/youtube/terms/required-minimum-functionality)
- [YouTube Data API upload guide](https://developers.google.com/youtube/v3/guides/uploading_a_video)
- [YouTube Data API quota and compliance audits](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits)
- [YouTube Data API revision history](https://developers.google.com/youtube/v3/revision_history)
- [OAuth 2.0 scopes for Google APIs](https://developers.google.com/identity/protocols/oauth2/scopes)
- [OAuth 2.0 web server flow](https://developers.google.com/identity/protocols/oauth2/web-server)
- [Token revocation](https://developers.google.com/identity/protocols/oauth2/web-server#tokenrevoke)
- [YouTube Analytics metrics](https://developers.google.com/youtube/analytics/metrics)
- [YouTube Data API videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert)
- [Search Console](https://search.google.com/search-console/about)
- [Google API branding guidelines](https://about.google/brand-resource-center/guidance/apis/)

---

## 10. Uncertainties and things to confirm before submitting

1. **Which project owns the backend OAuth client?** The brief separates `relativ-youtube-prod` (YouTube) from `relativ-auth-prod` (login). This pack assumes the YouTube client is a dedicated Web client in `relativ-youtube-prod`. Confirm the server's `GOOGLE_CLIENT_ID`/`GOOGLE_OAUTH_CLIENT_FILE` points to that client, not the login project's client. If it points to the login project, create a new Web client in `relativ-youtube-prod` and update the server configuration before submitting. Do not guess from the client ID prefix.
2. **Does the current client have a Supabase callback?** If yes, remove it from the YouTube client and use a separate client. Authorized-domain verification for `supabase.co` is not something RelatiV can satisfy.
3. **Is `support@relativclips.com` selectable as the User Support Email?** Google requires a Google Account or a Google Group managed by the logged-in user. If it is not in the dropdown, use the founder's Google Account or create a Google Group.
4. **Is `relativclips.com` verified as a Domain property, by a project owner/editor?** A URL-prefix verification is not sufficient. Confirm in Search Console.
5. **Does the test channel have real analytics data?** A fresh channel/video may show zeros for 24-48 hours. If it has no data, the demo cannot demonstrate `yt-analytics.readonly` convincingly. Treat as a blocker.
6. **Does the UI actually publish?** Code inspection shows a frontend/backend endpoint mismatch. Confirm the working path before recording. If the UI cannot upload, the demo is impossible.
7. **What is the real backup retention period?** The privacy policy says "limited period" but the form needs a concrete answer. Confirm operations and use the real number; do not invent 30 days. If backups retain YouTube API data longer than 7 days, either implement a per-user purge within 7 days or get legal review before claiming 7-day deletion.
8. **Is database encryption at rest enabled?** The policy expects data secure at rest. Confirm the provider's disk encryption; application-level token encryption is not implemented today.
9. **Are these scopes classified as sensitive, not restricted?** The public docs and scope descriptions indicate sensitive. Confirm in the console. If any is restricted, a security assessment may be required; stop and reassess.
10. **Is the YouTube upload audit/private-lock still in effect?** Current upload guide says no audit is needed for public/unlisted uploads within default quota; the revision history still has the old 2020 private-lock entry. Verify with a test upload and the console. Regardless, this audit is **not** a substitute for OAuth verification.
11. **Will Google accept `myaccount.google.com/permissions` instead of `security.google.com/settings/security/permissions`?** Both resolve to the same Google Account permissions page. Use the exact policy link to avoid the question.
12. **What happens to existing test-user tokens after publishing?** Google says test authorizations expire 7 days after consent. After publishing, reconnect the demo account and confirm a fresh token before recording. Do not assume old test tokens survive.
13. **Is the 100-user cap already partially consumed?** Check the OAuth user cap in the console. The cap is lifetime and cannot be reset. Keep the backend gate closed to avoid burning it.
14. **Does the app have a real account-deletion path?** There is no `DELETE /users/me` route. The privacy policy relies on email. Google allows a request mechanism, but the 7-day process must be real and staffed. If not, add an endpoint or a documented manual runbook.
15. **Does the app request any Google scopes outside the three?** Search the code and the login flow. The YouTube client must request exactly the three. The login project's Google Sign-In scopes are separate and should not appear in the YouTube consent screen.
16. **Will the reviewer see a second Google consent screen for login?** If the reviewer signs in with Google, they may see the login project's consent screen first. Use email/password for the review account, or narrate that login is separate from YouTube authorization.
17. **Is there any real customer data in the demo account?** Remove it. Use a dedicated test account/channel and an owned clip.
18. **Has the legal owner approved the privacy/terms copy changes?** The pack provides copy, not legal advice. Have the founder/legal owner review before publishing.
19. **Where is the data hosted, and which subprocessors receive it?** Confirm the current Supabase/R2/RunPod regions and the payment/email subprocessors. Update the privacy policy if the actual list differs from §3.6.

---

## Appendix A — Data map (for forms and reviewer questions)

| API call | Data | Stored where | Used for |
|---|---|---|---|
| `channels.list` (`mine=true`, parts `snippet,statistics,contentDetails`) | Channel ID, title, handle, avatar, subscriber/view/video counts, uploads playlist ID | `social_accounts.platform_account_id`, `account_name`, `account_handle`, `avatar_url`, `followers_text`, `extra_metadata` | Channel card, analytics header |
| `playlistItems.list` (uploads playlist, `contentDetails,snippet`) | Recent video IDs, titles, publish dates, thumbnails | Not persisted as a separate table; returned to the UI | Recent videos in Analyse |
| `videos.list` (`snippet,statistics,contentDetails`) | Video metadata, views, likes, comments, duration | Not persisted as a separate table; returned to the UI | Video list and stats |
| `reports.query` (`channel==MINE`, daily metrics) | Views, estimated minutes watched, average view duration, average view percentage, likes, comments | Not persisted as a separate history; returned to the UI | Analytics charts/summary |
| `videos.insert` (resumable) | Claimed per-upload approval + video file + previewed title/description/privacy | Approval row in `youtube_upload_approvals`; post record in `scheduled_posts`; YouTube video ID/URL in `publish_results` | Publish a Short |
| Google OAuth token endpoint | Access token, refresh token, expiry | `social_accounts.access_token`, `refresh_token`, `expires_at` | Authenticated API calls; refresh |

## Appendix B — Scope and API checklist

- [ ] `youtube.upload` is used only for `videos.insert` on explicit user action.
- [ ] `youtube.readonly` is used only for `channels.list`, `playlistItems.list`, and `videos.list` on the connected channel.
- [ ] `yt-analytics.readonly` is used only for `reports.query` with `channel==MINE`.
- [ ] No `youtube`, `youtube.force-ssl`, `yt-analytics-monetary.readonly`, Gmail, Drive, or Contacts scopes are requested by the YouTube client.
- [ ] No YouTube API data is sent to LLM providers, ad networks, or data brokers.
- [ ] No YouTube audiovisual content is downloaded through the API.
- [ ] No tokens are logged or exposed to the browser.
- [ ] Disconnect revokes the token and deletes stored data.
- [ ] A 30-day revalidation/deletion job exists.
- [ ] The privacy policy and homepage describe all of the above.

## Calendar release check (31 December 2026)

Deploy the API before the calendar. Confirm the nullable youtube_publish_at timestamp on both scheduled_posts and youtube_upload_approvals. The upload queue still uses the immediate scheduled_at. The calendar displays the public release time. Require a zoned time more than ten minutes ahead and compare the approval response before submitting. Confirm the returned private visibility and publishAt before recording youtube_scheduled. Never retry automatically or claim public visibility from elapsed time. Manage changes in YouTube Studio. Record this flow in verification materials before any resubmission. Roll back the UI first and drain approved transfers before rolling back the API.
