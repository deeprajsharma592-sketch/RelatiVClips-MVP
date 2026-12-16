# OAuth review recording · 2:45 shot list

These times follow the [capture plan](../video/shotlist.md), not recorded evidence or a Google time limit. Branding is already published. Use the restricted RelatiV access path and a fresh grant. Google’s Data access screen explicitly requires showing the unverified-app warning and all assigned OAuth clients (one web client). Extend the recording and update [chapters](youtube-metadata.md) if needed. Never skip consent or substitute a different upload.

## Set up off camera

- [ ] Use a clean 1080p browser capture with English narration or captions, notifications off, and Google consent language set to English. Use the production site and the YouTube web client from `relativ-youtube-prod`, not the Google login client.
- [ ] Prepare a [non-admin test login](reviewer-account.md), a dedicated channel with existing real reporting history, and a small rendered vertical clip made from owned footage suitable for a non-kids audience. Use a unique, non-personal title. Clear prior demo grants before recording if necessary to show full consent.
- [ ] Show the public OAuth client ID from a cropped client listing, not a credentials page. Mask all personal addresses, passwords, secrets, authorization codes, state, tokens, signed media links and unrelated account details. Preserve the app identity, Google host, permission text and explicit clicks. Do not show network logs.

## Record in order

| Time | Shot and action | Evidence to keep readable |
| --- | --- | --- |
| 00:00–00:10 | Show RelatiV, date, production site and matching YouTube project/client ID. | Explain: “Creators connect a channel to review performance and publish their own clips.” |
| 00:10–00:30 | From a signed-in dashboard show the unlinked channel and click **Social accounts → Connect YouTube**. | The user initiates YouTube access separately from RelatiV login. |
| 00:30–00:40 | Show the Google account/channel chooser, masking private rows. Select the dedicated channel. | Same production app, real Google flow, no assertion of approval. |
| 00:40–01:15 | Preserve any warning. Show the **entire English consent screen** at normal speed. Show app identity and language, expand permission details, scroll through all text and policy links and select each permission. | Match Google's visible wording to `youtube.upload` (manage videos), `youtube.readonly` (view account), `yt-analytics.readonly` (view analytics reports). Use [exact scopes](scope-justifications.md) as captions only; captions cannot replace Google's screen. |
| 01:15–01:30 | Click the final consent button. Follow the redirect into **Social accounts** without showing the address bar. Hold on the connected YouTube card. | Correct channel name, handle and avatar. Explain the read-only channel lookup and offline connection for scheduling. |
| 01:30–01:50 | Open the prepared clip. Click **Publish to YouTube**. Show the clip preview, the destination channel, the editable **Title** and **Description**, and explicitly select **Visibility → Unlisted**. Click **Confirm and publish** once. | Keep the clip, destination, visibility and the confirm button visible. The dialog is the only upload path; there is no schedule or auto-post control for YouTube. |
| 01:50–02:00 | Show the real result in Calendar → post details → **View post**, then the same video in YouTube Studio → Content. | Match title and video ID, show the channel and Studio **Unlisted** status after processing. Do not manually change visibility to simulate success. |
| 02:00–02:19 | Open **Analytics**, switch **All platforms → YouTube**, select a populated 7/28/90-day range, refresh. Show **Recent published content**, daily views, **Watch time**, **Avg retention** and the **Reconnect YouTube** entry point. | Recent uploads come from the Data API; daily reporting comes from the owner's Analytics report. Both connect buttons use the same grant. Show non-empty data from existing videos, not purported views on the new Short. |
| 02:19–02:39 | Return to **Social accounts → YouTube → Disconnect account**. Refresh and check [Google Account permissions](https://myaccount.google.com/permissions). | Show the connect option again. If the grant remains, document the failure, remove it manually and investigate. Do not present manual removal as automatic revocation or claim the YouTube video was deleted. |
| 02:39–02:45 | Show the [YouTube disclosure](https://www.relativclips.com/youtube-api-services) and deletion contact. | Keep `legal@relativclips.com` legible. |

## Before sharing

- [ ] Stop on a missing scope, incomplete callback, fallback-only analytics, empty chart, failed upload, Private result or unexpected retained grant. Capture sanitized evidence privately, resolve it and record again. No mock data.
- [ ] Watch the full export at 720p and 1080p. Confirm the three permissions are legible and every actual OAuth workflow is represented. [CONFIRM] no other deployed consent paths or clients for this project.
- [ ] Upload the **recording itself** separately as Unlisted. Check playback signed out without an invitation, age gate or region restriction. Save its URL and actual timestamps in the private review record.

Google reference: [Demo Video requirements](https://support.google.com/cloud/answer/13804565?hl=en).
