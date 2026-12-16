# Scope justifications · RelatiV

The live Data access page has one 1,000-character field for the two sensitive scopes, youtube.readonly and youtube.upload. Google classifies yt-analytics.readonly as non-sensitive in this project. Show all three in the video. The separate paragraphs below are supporting detail.

## Combined justification — paste only this paragraph

RelatiV lets creators publish clips to their own YouTube channel and review performance. We request access only when a creator chooses Connect YouTube. With youtube.readonly, channels.list(mine=true) identifies the authorized channel so creators can check the destination. We use playlistItems.list and videos.list to show recent uploads and engagement. Public lookups cannot identify which channel the creator authorized. With youtube.upload, videos.insert uploads one clip only after the creator previews it, checks the title, description and visibility, and presses a confirm button that names the channel. That confirmation is single use and expires in ten minutes. Read-only access cannot upload. RelatiV does not upload on a schedule or from an auto-post setting. We do not need broader channel management permissions. With yt-analytics.readonly, reports.query displays the creator's daily watch time and retention, which public counters do not provide.

## App purpose

RelatiV is a web-based clip studio operated by 80 Galaxy Media. Creators turn footage they own or have permission to use into short captioned videos. Creators who choose to connect YouTube can confirm their channel, view its recent uploads and performance, and publish a clip they previewed and confirmed for that one upload. RelatiV requests offline access so it can refresh the connection for analytics and for the upload the creator just confirmed. Nothing is uploaded automatically or on a schedule.

## `https://www.googleapis.com/auth/youtube.upload`

When a creator opens a rendered clip, reviews the preview, edits the title and description, chooses the visibility, and presses Confirm and publish for that clip and channel, RelatiV records a single-use approval, then sends the video and the metadata the creator just saw to the connected channel using a resumable YouTube Data API v3 videos.insert upload. The approval is consumed immediately before the upload and a second attempt is rejected. RelatiV uses the returned video ID to link the post to YouTube. Read-only access cannot upload a video. We need upload permission, not broader permission to manage the channel, edit existing videos or delete them.

## `https://www.googleapis.com/auth/youtube.readonly`

RelatiV calls channels.list with mine=true after consent to identify the creator's authorized channel, show its name, handle and avatar in Social accounts, and locate its uploads playlist. In Analytics, playlistItems.list and videos.list supply recent video titles, thumbnails and engagement counts. This lets the creator check the publishing destination and review recent content. Public lookups cannot establish which channel the creator authorized. The Analytics reports endpoint also requires this read scope. No channel write access is needed for these features.

## `https://www.googleapis.com/auth/yt-analytics.readonly`

When a creator opens Analytics and selects YouTube and a date range, RelatiV calls YouTube Analytics API v2 reports.query for channel==MINE, grouped by day. We use the results to show daily views, watch time and average retention so the creator can see how much of their content viewers watched. The report also requests average view duration, likes and comments. Public video counters do not supply the owner's date-specific watch time or percentage viewed. We need read-only non-monetary reports, not revenue data or permission to modify the channel.

## Evidence for the operator — not form copy

- [OAuth and API implementation](../../../backend/services/social_publishing.py): `YOUTUBE_SCOPES`, `build_google_oauth_url`, `fetch_youtube_channel_info`, `fetch_youtube_analytics`, `execute_scheduled_post`, `publish_to_youtube` (requires a claimed approval), `youtube_approval`.
- [Router](../../../backend/routers/socials_router.py): `start_oauth`, `oauth_callback`, `get_analytics` and calendar routes. The callback checks for missing permissions when Google returns a scope list and requires a refresh token.
- [Calendar](../../../frontend-next/src/components/dashboard/CalendarView.tsx), [YouTube publish dialog](../../../frontend-next/src/components/dashboard/YouTubePublishDialog.tsx) and [Analytics](../../../frontend-next/src/components/dashboard/AnalyseView.tsx) show the corresponding controls. The dialog is the only upload entry point. The visible retention value is an average of daily percentages, not a separate per-video retention curve.
- Google references: [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert) · [reports.query](https://developers.google.com/youtube/analytics/reference/reports/query). Production server scope list and Google registration matched on December 14, 2026.
