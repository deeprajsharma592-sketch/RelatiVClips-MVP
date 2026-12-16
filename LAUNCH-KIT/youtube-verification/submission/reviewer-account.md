# Reviewer access · RelatiV

**Internal setup — not for forwarding.** [CONFIRM] the review identity, working sign-in, allowlist membership and a pre-rendered, rights-cleared test clip. No login has been provisioned or tested by this packet.

## Two independent identities

| Check | Identity and known addresses | What is still unknown |
| --- | --- | --- |
| Google Auth Platform → Audience | External / In production as checked December 14, 2026. Google’s Testing list no longer applies. | Confirm the reviewer controls the Google channel they choose. RelatiV login eligibility remains a separate check. |
| RelatiV YouTube test access | `YOUTUBE_OAUTH_TEST_EMAILS` is a comma-separated list of **RelatiV account emails**, trimmed and lowercased; default empty. | [CONFIRM] deployed list and reviewer membership. Do not assume any Google tester is on it. |
| RelatiV admin exceptions | [Code defaults](../../../backend/utils/admin_access.py): `ADMIN_EMAILS` = `siddharth@relativclips.com`, `deepraj@relativclips.com`, `deeprajsharma@relativclips.com`; `ADMIN_EMAIL_OVERRIDES` = `deeprajsharma592@gmail.com`. | [CONFIRM] runtime overrides and admin flags. These are not reviewer credentials or proof of Google test-user status. |

The [backend gate](../../../backend/routers/socials_router.py) checks `_youtube_oauth_allowed` for availability and OAuth start. With public access off (default), only an `is_admin` user, an `is_admin_email` match or an allowlisted RelatiV email passes. A configured web client is also required. The gate protects new connections, not every operation on existing grants. Publishing in Google does not turn it off.

## Before handing off

1. The owner should allowlist the account supplied in Google's verified review thread if provided. Otherwise prepare a dedicated **non-admin** RelatiV email/password login. Confirm email verification, no staff-only MFA or invite step, usable features without checkout, one prepared clip and no linked customer channel, private media or queued posts. Never supply a founder's or Google account's credentials.
2. The backend operator confirms that login is permitted. Test from a clean session without admin privileges. In Testing only, the demo Google account must also be a Cloud test user. For production review, the reviewer authorizes a Google channel they control; the two emails do not have to match.
3. Share only the walkthrough and authorized login details through the verified review channel per [Google's in-app testing guidance](https://support.google.com/cloud/answer/13807382?hl=en). Keep credentials out of Git, public forms, the recording and metadata. After review, retire temporary access and clean up test data.

## Reviewer walkthrough — send after setup

1. Visit <https://www.relativclips.com/login>. Use **Email address → Password → Sign in** with the dedicated RelatiV login provided separately. Google sign-in here is a different integration.
2. Open **Dashboard → Social accounts → Connect YouTube**. Choose a test Google account and channel you control, ideally with existing views. Review the English Google consent screen for RelatiV and grant the three permissions for video uploads, account viewing and analytics reports. A verification warning may appear during review.
3. After returning, check the channel name and handle. In **Analytics**, switch **All platforms → YouTube** and cycle **Last 7 days** to 28 or 90 days as needed. Inspect recent videos, daily views, watch time and average retention. A new channel may have no history.
4. To perform a real test upload, open the prepared clip and choose **Publish to YouTube**. Review the clip preview and channel, check **Title** and **Description**, select **Visibility → Unlisted**, then click **Confirm and publish** once. Open the calendar entry → **View post**. Verify the title and **Unlisted** visibility in [YouTube Studio](https://studio.youtube.com/). Anyone with the link can view it.
5. Open **Social accounts → YouTube → Disconnect account**. Refresh and confirm the connection is gone. Check [Google Account permissions](https://myaccount.google.com/permissions) and remove the YouTube grant if still present. Disconnect does not delete the uploaded video; remove the test video in Studio when finished.
6. If blocked, reply in the review thread with the RelatiV sign-in email and the displayed error only. Do not send passwords, OAuth URLs, codes or tokens.

## If the reviewer is blocked — operator only

- **YouTube unavailable** or HTTP 503 “YouTube verification is in progress. Test access is limited.”: verify the signed-in RelatiV email. Have the authorized operator append only that address to `YOUTUBE_OAUTH_TEST_EMAILS`, preserve existing entries, apply through the normal configuration/restart process, and retest a fresh session before replying. Never grant admin privileges or open `YOUTUBE_OAUTH_PUBLIC` as a workaround.
- **“YouTube connections are currently unavailable.”**: check web-client configuration privately; adding an email will not fix it. If Google denies access after redirect, check Audience, project, test identity if still Testing, and user cap. Do not revert a pending production submission to Testing.
- **Missing permissions or refresh grant**: reconnect from Social accounts, grant all three, and verify the correct channel. If the prepared clip is absent or cannot be published, repair the review workspace before asking Google to retry.
