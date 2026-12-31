import type { Metadata } from "next";
import LegalPage from "@/components/LegalPage";

export const metadata: Metadata = {
  title: "Privacy Policy — RelatiV",
  description:
    "How RelatiV collects, uses, stores, and deletes account, video, YouTube API, and connected social platform data.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="December 31, 2026">
      <p>
        RelatiV is operated by <strong>80 Galaxy Media</strong> (&quot;RelatiV&quot;,
        &quot;we&quot;, &quot;us&quot;), Bengaluru, India. This policy explains what
        we collect when you use relativclips.com and the RelatiV application, why
        we collect it, and the choices you have.
      </p>

      <section>
        <h2>Information we collect</h2>
        <ul>
          <li>
            <strong>Account information:</strong> your name, email address,
            sign-in provider, profile details, and authentication metadata.
          </li>
          <li>
            <strong>Content you submit:</strong> video links or uploads,
            transcripts, prompts, creative preferences, audience notes, generated
            clips, captions, thumbnails, and publishing captions.
          </li>
          <li>
            <strong>Connected social accounts:</strong> platform account IDs,
            handles, display names, avatars, follower counts, Page IDs, OAuth
            access and refresh tokens, and access tokens you provide for TikTok,
            LinkedIn, or Facebook. Every token is stored server-side and
            encrypted at rest, and is used only to verify the account, read
            permitted data, and publish the content you request. YouTube uploads
            happen only after you preview a clip and confirm that specific
            upload.
          </li>
          <li>
            <strong>Usage and device data:</strong> pages viewed, actions taken,
            IP address, browser and device information, error logs, and security
            events.
          </li>
          <li>
            <strong>Billing information:</strong> plan, credit balance, invoices,
            and payment status. Card and payment details are handled by our
            payment processors; we do not store full card numbers.
          </li>
        </ul>
      </section>

      <section>
        <h2>YouTube API Services</h2>
        <p>
          RelatiV uses <strong>YouTube API Services</strong>. When you connect a
          YouTube channel, you authorise RelatiV to access and use your YouTube
          data as described below. By using YouTube features in RelatiV, you also
          agree to be bound by the{" "}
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
          explains how Google handles your data.
        </p>
        <p>With your authorisation, RelatiV may access:</p>
        <ul>
          <li>your YouTube channel identity, name, handle, and avatar;</li>
          <li>your videos and Shorts metadata and upload capability;</li>
          <li>YouTube Analytics data for the connected channel; and</li>
          <li>the tokens needed to keep that connection active.</li>
        </ul>
        <p>
          We use this data to connect your channel, display channel information,
          show analytics inside RelatiV, and upload a clip you reviewed and
          confirmed. We store the connected channel ID, handle, name, avatar,
          recent video metadata, the approved upload records, and encrypted OAuth
          tokens. We do not sell YouTube API data. We do not use YouTube data for
          advertising or to train a general-purpose AI model. We share it only
          with service providers that help us run RelatiV, or when required by
          law.
        </p>
      </section>

      <section>
        <h2>YouTube uploads need your confirmation</h2>
        <p>
          RelatiV does not upload, post, comment, or reply on YouTube
          without your approval. For a scheduled release, YouTube makes the private upload public at the time you confirm. There
          is no auto-post or auto-upload setting for YouTube.
        </p>
        <p>
          Every YouTube upload follows the same flow inside RelatiV&apos;s own
          app. You open a clip, preview it, edit the title and description, choose
          the visibility, and press a confirm button that names the channel and
          states what will be posted. That confirmation is tied to your account,
          that clip, and that channel, expires in ten minutes, and can be used
          once. A failed or expired confirmation is rejected; nothing is retried
          on its own. We record each approved upload in our database with your
          user ID, the clip ID, the channel ID, the approved title, description
          and visibility, and the confirmation and upload times.
        </p>
        <p>
          RelatiV does not provide an MCP server, public API, or AI-agent
          connector that gives third parties access to your YouTube data or
          YouTube account, and YouTube OAuth tokens are never exposed to an
          external caller. Our clip-generation API processes a video URL or file
          and returns clips; it has no YouTube account, token, analytics, or
          publishing endpoint.
        </p>
      </section>

      <section>
        <h2>Revoking YouTube access</h2>
        <p>
          You can revoke RelatiV&apos;s access at any time through your{" "}
          <a
            href="https://myaccount.google.com/permissions"
            target="_blank"
            rel="noreferrer"
          >
            Google Account permissions
          </a>{" "}
          page. You can also disconnect the channel under Social accounts in
          RelatiV, which deletes the stored connection and tokens. You can email
          us to disconnect the account and delete stored YouTube data. Some data
          may remain in backups for a limited period and in records we must keep
          for legal, security, or billing reasons.
        </p>
        <p>
          For a full description of the YouTube data we access, how we store and
          share it, how long we keep it, and how to delete it, see our{" "}
          <a href="/youtube-api-services">YouTube API Services</a> page.
        </p>
      </section>

      <section>
        <h2>Google API Services Limited Use</h2>
        <p>
          RelatiV&apos;s use and transfer of information received from Google
          APIs to any other app adheres to the{" "}
          <a
            href="https://developers.google.com/terms/api-services-user-data-policy"
            target="_blank"
            rel="noreferrer"
          >
            Google API Services User Data Policy
          </a>
          , including its Limited Use requirements. We do not sell Google user
          data, use it for advertising, or use it to train general-purpose AI
          models. We do not allow humans to read Google user data unless we have
          your explicit permission for a specific support request, it is necessary
          for security or legal compliance, or the data is aggregated and
          de-identified.
        </p>
        <p>
          When you disconnect a Google account or ask us to delete your data, we
          delete the stored Google OAuth tokens and associated YouTube data within
          7 days, except for encrypted backup copies that expire on their normal
          backup schedule and records we must retain for legal, security, or
          billing reasons. You can revoke RelatiV&apos;s access immediately from
          your Google Account permissions.
        </p>
      </section>

      <section>
        <h2>How we use information</h2>
        <ul>
          <li>Provide clip generation, transcription, selection, rendering, and downloads.</li>
          <li>Connect accounts, schedule posts, publish content, and show analytics you request.</li>
          <li>Personalise results using the creative preferences and audience context you provide.</li>
          <li>Operate subscriptions, credits, invoices, and fraud prevention.</li>
          <li>Secure the service, debug failures, and improve reliability.</li>
          <li>Respond to support requests and send service or account messages.</li>
        </ul>
        <p>
          We use service providers for authentication and database hosting
          (Supabase), media storage (Cloudflare R2), GPU transcription (RunPod),
          language and vision models, email delivery, and payments. They process
          data on our behalf under their own terms and security commitments.
        </p>
      </section>

      <section>
        <h2>Third-party platforms</h2>
        <p>
          When you connect YouTube, Instagram, TikTok, LinkedIn, Facebook, or
          another platform, that platform&apos;s terms and privacy policy also
          apply. RelatiV is not endorsed by or affiliated with those platforms.
          Publishing is subject to their API rules, review status, and content
          policies.
        </p>
      </section>

      <section>
        <h2>Cookies and local storage</h2>
        <p>
          We use cookies and local storage for sign-in sessions, security,
          preferences, and basic product analytics. You can clear them in your
          browser, but some features will stop working.
        </p>
      </section>

      <section>
        <h2>Retention and deletion</h2>
        <p>
          We keep account data while your account is active. Generated clips,
          source media, and transcripts are kept according to your plan&apos;s
          retention period or until you delete them. Connected-account tokens are
          kept until you disconnect the account or ask us to delete them. Logs and
          backups are kept for a limited period for security and recovery.
        </p>
        <p>
          To request access, correction, export, or deletion, email{" "}
          <a href="mailto:legal@relativclips.com">legal@relativclips.com</a> from
          the email address on your account. We may need to verify your identity.
        </p>
      </section>

      <section>
        <h2>Your rights</h2>
        <p>
          Depending on where you live, you may have the right to access, correct,
          delete, export, or restrict processing of your personal data, and to
          object to certain processing. You may also have the right to complain to
          your local data-protection authority. We do not sell personal data.
        </p>
      </section>

      <section>
        <h2>Security</h2>
        <p>
          We use access controls, encrypted connections, and restricted
          server-side credentials. No online service is completely secure, so
          please use a strong password and protect your sign-in accounts.
        </p>
      </section>

      <section>
        <h2>Children</h2>
        <p>
          RelatiV is not intended for children under 13 (or the minimum age in
          your country). Do not create an account or submit content if you are
          under that age.
        </p>
      </section>

      <section>
        <h2>International transfers</h2>
        <p>
          Our providers may process data in countries other than yours. We use
          appropriate contractual and security measures for those transfers.
        </p>
      </section>

      <section>
        <h2>Changes and contact</h2>
        <p>
          We may update this policy as the product changes. We will post the new
          date here and, for material changes, provide an additional notice. For
          privacy questions, contact{" "}
          <a href="mailto:legal@relativclips.com">legal@relativclips.com</a> or{" "}
          <a href="mailto:support@tryrelativ.com">support@tryrelativ.com</a>.
        </p>
      </section>
    </LegalPage>
  );
}
