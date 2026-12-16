# RelatiV · YouTube OAuth submission

**December 14, 2026 — Not yet submitted.** The signed-in Google Auth Platform console shows **External / In production**, **branding verified and shown**, and **data access not verified**. The audience counter was 4 of 100. This supersedes the Testing status in the older [internal pack](../../../docs/YOUTUBE-VERIFICATION-PACK.md). Keep public YouTube access off while preparing the review.

| Purpose | Project ID | Project number |
| --- | --- | --- |
| **Select this project** for the YouTube web client | `relativ-youtube-prod` | `714417486973` |
| Separate RelatiV Google sign-in; do not submit or change here | `relativ-auth-prod` | `428748246111` |

## Remaining review steps

1. **Configuration checked.** Both YouTube APIs are enabled. The only [web client](https://console.cloud.google.com/auth/clients?project=relativ-youtube-prod) matches the production server. The registered callback matches the URL below. The server requests exactly the three scopes listed in [Data access](https://console.cloud.google.com/auth/scopes?project=relativ-youtube-prod).
2. **Reviewer access.** Do not switch the project back to Testing or republish it. The separate backend gate is closed (YOUTUBE_OAUTH_PUBLIC=false). Confirm a [non-admin reviewer login](reviewer-account.md) can use the restricted flow and complete the [remaining checks](go-no-go.md).
3. **Recording.** Branding is already published. Use a fresh authorization on the restricted route, include the unverified-app warning and all three permissions, and demonstrate the real upload and analytics flow. Follow the [shot list](demo-checklist.md) and upload the [review recording](youtube-metadata.md) as Unlisted.
4. **Data access verification.** In Data access, use the [combined justification](scope-justifications.md) and the signed-out-tested recording URL. In [Verification Centre](https://console.cloud.google.com/auth/verification?project=relativ-youtube-prod), select Prepare for verification and review the client, branding, scopes and policy links. Supply only evidence-backed answers and reviewer instructions, not internal account lists.
5. **Submit — project owner.** Review declarations, then click **Submit for Verification** once. Record the submission date, case reference and status privately. The owner and developer contacts monitor Verification Center and email, including spam, and respond in Google's existing thread. Do not revert to Testing or change the reviewed configuration mid-review. Keep public access closed pending explicit approval of the submitted scopes and a separate rollout decision.

## Production URLs and checks

Unsigned HTTP checks on December 14, 2026. Use the final `www` URLs in Branding; authorized domain: `relativclips.com`. Operator: **80 Galaxy Media**. [CONFIRM] `support@relativclips.com` is selectable and monitored; confirm the developer contact and `legal@relativclips.com` deletion mailbox are staffed.

| Field | URL | Observed |
| --- | --- | --- |
| Home | <https://www.relativclips.com/> | 200; links to all three policies below |
| Privacy | <https://www.relativclips.com/privacy> | 200; YouTube, Limited Use and deletion |
| Terms | <https://www.relativclips.com/terms> | 200; §4 connected platforms and YouTube terms |
| Supporting disclosure | <https://www.relativclips.com/youtube-api-services> | 200; scopes, storage, sharing, retention and revocation |
| Login | <https://www.relativclips.com/login> | 200; not a login test |
| Dashboard | <https://www.relativclips.com/dashboard> | Signed-out visit ended at login |
| Authorized redirect URI, no trailing slash | `https://api.relativclips.com/api/v1/socials/oauth/youtube/callback` | 307 to apex dashboard with `oauth_error=missing_code` without parameters; [CONFIRM] real return preserves the session and opens Social accounts |

Internal working documents only. Do not paste `[CONFIRM]`, private evidence or this folder into the submission. Google guidance: [Audience](https://support.google.com/cloud/answer/15549945?hl=en) · [Branding](https://support.google.com/cloud/answer/15549049?hl=en) · [Submission](https://support.google.com/cloud/answer/13461325?hl=en) · [Review cancellations](https://support.google.com/cloud/answer/16868008?hl=en).
