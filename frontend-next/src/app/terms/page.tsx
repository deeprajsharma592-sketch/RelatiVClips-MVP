import type { Metadata } from "next";
import LegalPage from "@/components/LegalPage";

export const metadata: Metadata = {
  title: "Terms of Service — RelatiV",
  description:
    "The terms that govern your use of RelatiV, including accounts, clips, connected platforms, payments, and acceptable use.",
  alternates: { canonical: "/terms" },
};

export default function TermsPage() {
  return (
    <LegalPage title="Terms of Service" updated="December 31, 2026">
      <p>
        These Terms of Service (&quot;Terms&quot;) are an agreement between you
        and <strong>80 Galaxy Media</strong> (&quot;RelatiV&quot;, &quot;we&quot;,
        &quot;us&quot;) for use of relativclips.com and the RelatiV application.
        By creating an account or using RelatiV, you agree to these Terms and our{" "}
        <a href="/privacy">Privacy Policy</a>.
      </p>

      <section>
        <h2>1. Accounts</h2>
        <p>
          You must provide accurate account information, keep your credentials
          secure, and be old enough to enter a binding contract in your country.
          You are responsible for activity under your account. Tell us promptly
          if you believe your account has been compromised.
        </p>
      </section>

      <section>
        <h2>2. The service</h2>
        <p>
          RelatiV helps you turn long-form video into short clips by combining
          transcript analysis, AI-assisted moment selection, captions, reframing,
          rendering, and publishing tools. Features, limits, supported platforms,
          and availability can change.
        </p>
        <p>
          AI output can be wrong, incomplete, or unsuitable. You are responsible
          for reviewing every clip, caption, crop, claim, and timestamp before
          publishing. RelatiV does not guarantee views, reach, revenue, or
          platform approval.
        </p>
      </section>

      <section>
        <h2>3. Your content and permissions</h2>
        <p>
          You keep ownership of the video, audio, images, text, and other content
          you submit. You grant RelatiV a limited licence to host, process,
          transcribe, analyse, render, store, and publish that content only to
          provide the features you request.
        </p>
        <p>
          You must have the rights and permissions needed to upload, clip, and
          publish the content. Do not submit content that infringes copyright,
          privacy, publicity, or other rights, or that violates applicable law or
          a platform&apos;s rules.
        </p>
      </section>

      <section>
        <h2>4. Connected platforms</h2>
        <p>
          When you connect YouTube, Instagram, TikTok, LinkedIn, Facebook, or
          another platform, you authorise RelatiV to access the account and
          perform the actions you request, such as uploading, scheduling, and
          reading analytics. You must comply with that platform&apos;s terms,
          developer policies, and content rules.
        </p>
        <p>
          YouTube uploads are different: each one requires you to preview the
          clip and confirm that specific upload inside RelatiV. When you confirm a scheduled release, RelatiV uploads privately and YouTube publishes at your chosen time. RelatiV does not post
          comments or replies on your behalf.
        </p>
        <p>
          We are not affiliated with or endorsed by those platforms. A platform
          may reject, remove, limit, or change access to content or APIs at any
          time. We are not responsible for platform decisions, outages, account
          restrictions, or changes to third-party services.
        </p>
        <p>
          YouTube features use YouTube API Services. By using them, you agree to
          the{" "}
          <a
            href="https://www.youtube.com/t/terms"
            target="_blank"
            rel="noreferrer"
          >
            YouTube Terms of Service
          </a>{" "}
          and Google&apos;s{" "}
          <a
            href="https://policies.google.com/privacy"
            target="_blank"
            rel="noreferrer"
          >
            Privacy Policy
          </a>
          .
        </p>
      </section>

      <section>
        <h2>5. Plans, credits, and payments</h2>
        <p>
          Paid plans and credit packs are described on our pricing page. Prices,
          taxes, renewal terms, and included limits are shown at checkout.
          Credits are consumed when we reserve capacity for a job, with unused
          per-clip reservations refunded when fewer clips are produced and failed
          jobs refunded as described in the product.
        </p>
        <p>
          Unless required by law or expressly stated at purchase, payments are
          non-refundable. You are responsible for applicable taxes. We may change
          prices or plan limits with notice before your next renewal.
        </p>
      </section>

      <section>
        <h2>6. Acceptable use</h2>
        <ul>
          <li>Do not break the law, infringe rights, or violate platform policies.</li>
          <li>Do not upload malware, attempt unauthorised access, or disrupt the service.</li>
          <li>Do not use RelatiV to create deceptive, harassing, hateful, or sexually exploitative content.</li>
          <li>Do not resell or scrape the service except as expressly permitted in writing.</li>
          <li>Do not circumvent credit, usage, security, or rate limits.</li>
        </ul>
        <p>
          We may suspend or terminate accounts that violate these Terms or create
          risk for RelatiV, our users, or third parties.
        </p>
      </section>

      <section>
        <h2>7. Intellectual property</h2>
        <p>
          RelatiV, its software, design, brand, and documentation are owned by us
          or our licensors. These Terms do not give you ownership of RelatiV. You
          may not copy, modify, distribute, or reverse engineer the service except
          as allowed by law.
        </p>
      </section>

      <section>
        <h2>8. Disclaimers</h2>
        <p>
          RelatiV is provided &quot;as is&quot; and &quot;as available&quot;. To
          the maximum extent permitted by law, we disclaim implied warranties of
          merchantability, fitness for a particular purpose, non-infringement, and
          uninterrupted or error-free operation.
        </p>
      </section>

      <section>
        <h2>9. Limitation of liability</h2>
        <p>
          To the maximum extent permitted by law, RelatiV and its directors,
          employees, and suppliers will not be liable for indirect, incidental,
          special, consequential, or punitive damages, or for lost profits,
          revenue, data, goodwill, or platform access. Our aggregate liability
          for claims relating to the service will not exceed the amount you paid
          us in the twelve months before the claim.
        </p>
      </section>

      <section>
        <h2>10. Indemnity</h2>
        <p>
          You agree to defend and indemnify RelatiV against claims, losses, and
          expenses arising from your content, your use of the service, your
          connected accounts, or your breach of these Terms or third-party rights.
        </p>
      </section>

      <section>
        <h2>11. Termination</h2>
        <p>
          You may stop using RelatiV at any time. We may suspend or end access for
          violations, legal requirements, security risks, or discontinuation of
          the service. Provisions that by their nature should survive termination,
          including payment, ownership, disclaimers, and liability limits, will
          survive.
        </p>
      </section>

      <section>
        <h2>12. Governing law</h2>
        <p>
          These Terms are governed by the laws of India. The courts in Bengaluru,
          Karnataka will have exclusive jurisdiction, subject to any mandatory
          consumer rights that apply where you live.
        </p>
      </section>

      <section>
        <h2>13. Changes and contact</h2>
        <p>
          We may update these Terms as the product changes. We will post the new
          date here and provide additional notice for material changes. Continued
          use after an update means you accept the revised Terms. Questions:{" "}
          <a href="mailto:legal@relativclips.com">legal@relativclips.com</a> or{" "}
          <a href="mailto:support@tryrelativ.com">support@tryrelativ.com</a>.
        </p>
      </section>
    </LegalPage>
  );
}
