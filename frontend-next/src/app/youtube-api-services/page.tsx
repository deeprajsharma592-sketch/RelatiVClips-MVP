import type { Metadata } from "next";
import LegalPage from "@/components/LegalPage";

export const metadata: Metadata = {
  title: "YouTube API Services — RelatiV",
  description:
    "How RelatiV uses YouTube API Services, what YouTube data we access, how we store, share, retain, and delete it, and how to revoke access or request deletion.",
  alternates: { canonical: "/youtube-api-services" },
};

export default function YouTubeApiServicesPage() {
  return (
    <LegalPage title="YouTube API Services" updated="December 31, 2026">
      <p>
        RelatiV uses <strong>YouTube API Services</strong> to connect a YouTube
        channel you choose, read channel and video information, show analytics,
        and upload Shorts you create and approve. YouTube access is available
        only inside RelatiV&apos;s own web application; RelatiV does not provide
        an API, MCP server, or agent connector that lets other apps read your
        YouTube data or act on your channel. This page explains
        what YouTube data we access, how we use and store it, who processes it,
        how long we keep it, and how you can revoke access or ask us to delete
        it.
      </p>
      <p>
        By connecting a YouTube channel or using YouTube features in RelatiV,
        you agree to the{" "}
        <a
          href="https://www.youtube.com/t/terms"
          target="_blank"
          rel="noreferrer"
        >
          YouTube Terms of Service
        </a>
        . Google&apos;s{" "}
        <a
          href="https://policies.google.com/privacy"
          target="_blank"
          rel="noreferrer"
        >
          Privacy Policy
        </a>{" "}
        explains how Google handles your data. Our use of information received
        from Google APIs is governed by the{" "}
        <a
          href="https://developers.google.com/terms/api-services-user-data-policy"
          target="_blank"
          rel="noreferrer"
        >
          Google API Services User Data Policy
        </a>
        , including its Limited Use requirements.
      </p>

      <section>
        <h2>What YouTube data we access</h2>
        <p>
          We request access only after you choose to connect a channel and grant
          consent on Google&apos;s OAuth screen. The permissions we request are:
        </p>
        <ul>
          <li>
            <strong>Channel profile and video metadata</strong>{" "}
            (youtube.readonly): your channel ID, title, handle, avatar,
            subscriber, view, and video counts, uploads playlist, and recent
            video titles, IDs, thumbnails, publish dates, and public statistics.
          </li>
          <li>
            <strong>Upload access</strong> (youtube.upload): permission to
            upload the Shorts you create or approve in RelatiV, with the title
            and description you provide.
          </li>
          <li>
            <strong>Analytics</strong> (yt-analytics.readonly): channel and
            video metrics such as views, watch time, average view duration and
            percentage, likes, comments, and daily performance for the period
            you view.
          </li>
          <li>
            <strong>OAuth credentials</strong>: access and refresh tokens that
            keep the connection active.
          </li>
        </ul>
        <p>
          We access only the channel you connect. We do not access other
          channels, private messages, or Google Account data outside the
          permissions you grant.
        </p>
      </section>

      <section>
        <h2>How we use YouTube data</h2>
        <ul>
          <li>Verify and display the connected channel in your workspace.</li>
          <li>
            Import video metadata so you can choose source videos and see how
            clips relate to published content.
          </li>
          <li>
            Upload a Short only after you open the clip, review the exact title,
            description and visibility, and press the confirm button for that one
            upload. See <a href="#per-upload-confirmation">per-upload confirmation</a>.
          </li>
          <li>Show channel and video analytics you request inside RelatiV.</li>
          <li>Maintain, refresh, secure, and troubleshoot the connection.</li>
        </ul>
        <p>
          Each upload requires your confirmation. When you approve a scheduled
          public release, RelatiV uploads the video privately right away and
          YouTube makes it public at the time you chose. Manage or cancel that
          release in YouTube Studio. There is no automatic upload setting.
        </p>
        <p>
          We do not sell YouTube data. We do not use it for advertising, ad
          targeting, or building advertising profiles. We do not use YouTube
          data to train general-purpose AI models. We do not use YouTube data to
          determine eligibility for credit, employment, insurance, or housing.
        </p>
      </section>

      <section id="per-upload-confirmation">
        <h2>Per-upload confirmation</h2>
        <p>
          Every YouTube upload requires two deliberate actions from the signed-in
          creator inside RelatiV:
        </p>
        <ol>
          <li>
            <strong>Preview and confirm.</strong> RelatiV shows the clip, the
            destination channel, the exact title, description and visibility, and
            a confirm button that states what will be posted. Confirming creates a
            single-use approval for that clip, user and channel that expires in
            ten minutes.
          </li>
          <li>
            <strong>Publish.</strong> Only that approval can trigger the upload,
            it can be used once, and it is consumed immediately before the
            <code>videos.insert</code> call. A second attempt with the same
            approval is rejected.
          </li>
        </ol>
        <p>
          Each approval is stored in Postgres as the upload log: user ID, clip ID,
          channel ID, approved title and description, visibility, optional public release time, confirmation
          time, and whether the upload was used. You can see the resulting post,
          its status, and the YouTube link in your publishing calendar.
        </p>
        <p>
          RelatiV does not post comments, replies, community posts, live chat
          messages, playlists, or edits to existing videos. The upload scope is
          used for <code>videos.insert</code> only.
        </p>
      </section>

      <section>
        <h2>No API, MCP server, or agent access</h2>
        <p>
          YouTube access in RelatiV exists only inside RelatiV&apos;s own
          authenticated web application. RelatiV does not operate an MCP server,
          public API, or AI-agent connector that lets other applications, agents,
          or third parties read your YouTube data or take actions on your YouTube
          channel.
        </p>
        <p>
          YouTube OAuth tokens are never exposed to an external caller, never
          returned to a browser, and are not accepted by RelatiV&apos;s
          clip-generation API. Those endpoints accept a video URL or file and
          return clips; none exposes a YouTube account, token, analytics, or
          publishing action.
        </p>
      </section>

      <section>
        <h2>Storage and security</h2>
        <p>
          Connected channel details, publishing records, and OAuth tokens are
          stored in our access-controlled database (Supabase).
          Source media and generated clips are stored in Cloudflare R2. OAuth
          access and refresh tokens are encrypted at rest with a server-side key,
          never returned to your browser, never exposed through an API, and used
          only to call YouTube API Services on your behalf.
        </p>
        <p>
          We use encrypted connections, restricted server-side credentials, and
          access controls. No online service is completely secure, so protect
          your Google Account and tell us promptly if you suspect unauthorised
          access.
        </p>
      </section>

      <section>
        <h2>Sharing with subprocessors</h2>
        <p>
          We share YouTube data only with service providers that process it on
          our behalf to run RelatiV, under their own terms and security
          commitments:
        </p>
        <ul>
          <li>
            <strong>Supabase</strong> — authentication and database hosting for
            account, channel, token, and publishing records.
          </li>
          <li>
            <strong>Cloudflare R2</strong> — storage for source media, clips,
            captions, and thumbnails.
          </li>
          <li>
            <strong>RunPod</strong> — GPU transcription of source media you ask
            us to process.
          </li>
          <li>
            <strong>AI model providers</strong> — transcription, clip selection,
            captions, and related creative processing for the features you
            request.
          </li>
        </ul>
        <p>
          We may also disclose data if required by law, to protect the rights
          and safety of RelatiV or others, or as part of a merger or acquisition
          subject to this policy. We do not share YouTube data with advertisers
          or data brokers, and we do not let service providers use it for their
          own purposes.
        </p>
      </section>

      <section>
        <h2>Retention and deletion</h2>
        <p>
          OAuth tokens and connected channel details are kept while your channel
          is connected to RelatiV. Disconnecting the channel in RelatiV deletes
          the stored connection and tokens. Publishing records are kept while
          your account is active or until you delete them. Generated clips and
          related media are kept according to your plan&apos;s retention period
          or until you delete them or close your account. Analytics is
          retrieved when you view it; we do not keep a separate long-term
          analytics archive.
        </p>
        <p>
          Revoking RelatiV&apos;s access in your{" "}
          <a
            href="https://myaccount.google.com/permissions"
            target="_blank"
            rel="noreferrer"
          >
            Google Account permissions
          </a>{" "}
          stops new access. It does not automatically delete data already stored
          in RelatiV. To delete stored YouTube data, disconnect the channel in
          RelatiV or email{" "}
          <a href="mailto:legal@relativclips.com">legal@relativclips.com</a>{" "}
          from the email address on your account. We may need to verify your
          identity before completing a request.
        </p>
        <p>
          Some data may remain for a limited period in backups, security logs,
          or records we must keep for legal, tax, or fraud-prevention reasons.
        </p>
      </section>

      <section>
        <h2>Your choices and Google permissions</h2>
        <p>
          You can review or revoke RelatiV&apos;s access at any time at{" "}
          <a
            href="https://myaccount.google.com/permissions"
            target="_blank"
            rel="noreferrer"
          >
            myaccount.google.com/permissions
          </a>
          . You can also disconnect YouTube inside RelatiV, which deletes the
          stored connection. If you revoke access, YouTube features in RelatiV
          stop working until you connect again.
        </p>
      </section>

      <section>
        <h2>YouTube API Services compliance</h2>
        <p>
          <strong>
            RelatiV&apos;s use and transfer to any other app of information
            received from Google APIs will adhere to the{" "}
            <a
              href="https://developers.google.com/terms/api-services-user-data-policy"
              target="_blank"
              rel="noreferrer"
            >
              Google API Services User Data Policy
            </a>
            , including the Limited Use requirements.
          </strong>
        </p>
        <ul>
          <li>
            We request only the scopes needed for the YouTube features you use:{" "}
            <code>youtube.upload</code>, <code>youtube.readonly</code>, and{" "}
            <code>yt-analytics.readonly</code>.
          </li>
          <li>
            We use YouTube API data only to provide and improve the features
            described on this page, and we do not sell it or use it for
            advertising.
          </li>
          <li>
            We do not upload, post, comment, or reply on YouTube without a
            specific, express confirmation from the signed-in creator for that
            single clip. Each confirmation is single use and expires in minutes.
          </li>
          <li>
            We do not provide an API, MCP server, or agent connector that gives
            third parties access to YouTube API data or YouTube actions.
          </li>
          <li>
            We do not allow humans to read YouTube API data unless you give us
            permission for support, it is necessary for security or abuse
            investigation, it is required by law, or it has been aggregated and
            anonymised.
          </li>
          <li>
            We do not transfer YouTube API data to third parties except service
            providers acting on our behalf, as required by law, or as part of a
            merger or acquisition subject to this policy.
          </li>
          <li>
            We delete or de-identify YouTube API data when it is no longer
            needed for the purposes described here, when you disconnect the
            channel, or when you request deletion, subject to the limited
            exceptions above.
          </li>
        </ul>
        <p>
          RelatiV is not endorsed by or affiliated with YouTube or Google.
          YouTube is a trademark of Google LLC. This page describes our own
          practices; it is not a statement that Google has reviewed, verified,
          or approved RelatiV.
        </p>
      </section>

      <section>
        <h2>Contact</h2>
        <p>
          Questions about this page or our use of YouTube API Services:{" "}
          <a href="mailto:legal@relativclips.com">legal@relativclips.com</a> or{" "}
          <a href="mailto:support@tryrelativ.com">support@tryrelativ.com</a>.
          Operator: <strong>80 Galaxy Media</strong>, Bengaluru, India.
        </p>
      </section>

      <section>
        <h2>Related policies</h2>
        <p>
          See our <a href="/privacy">Privacy Policy</a> and{" "}
          <a href="/terms">Terms of Service</a> for the rest of our data
          practices and the terms that govern RelatiV.
        </p>
      </section>
    </LegalPage>
  );
}
