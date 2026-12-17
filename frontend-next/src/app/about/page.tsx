import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { getDemoSource } from "@/lib/demo-clips";
import styles from "../editorial.module.css";

const title = "About RelatiV | AI Video Clipping for Creators";
const description = "RelatiV turns podcasts, streams and long videos into vertical clips. See how creator preferences guide AI selection, review sample edits and explore publishing options.";
const url = `${PUBLIC_ORIGIN}/about`;
const demo = getDemoSource("4IOAbfXuv9s");
const images = [demo?.thumb ?? "/og-image.png"];

export const metadata: Metadata = {
  title, description,
  alternates: { canonical: "/about" },
  openGraph: { title, description, url, type: "website", images },
  twitter: { card: "summary_large_image", title, description, images },
};

const questions = [
  {
    question: "Does RelatiV learn my editing style?",
    answer: <>Your taste profile describes the audience you want to reach and the moments you prefer. RelatiV uses those preferences to guide clip selection. For instance, a teacher might favor a complete explanation over a surprising one-liner. <Link href="/features/creator-taste">See how creator taste works.</Link></>,
  },
  {
    question: "Does it use my channel analytics?",
    answer: <>When you connect a supported account, you can review available performance data in Analytics. Metrics depend on the platform and permissions. You describe your intended audience yourself. A connected account doesn’t automatically change your taste profile.</>,
  },
  {
    question: "How many clips can I make?",
    answer: <>Go includes up to 100 base clips per month, Pro Studio up to 300 and Max up to 1,000. Optional AI polish and remakes use extra credits. Source length limits apply. <Link href="/plans">Compare current plans.</Link></>,
  },
  {
    question: "Can I earn money from clipping?",
    answer: <>The <Link href="/campaigns">campaign marketplace</Link> connects brands with clippers. Each brief sets its own requirements and payment terms. Check eligibility, permitted footage and how views qualify before you edit.</>,
  },
];

export default function AboutPage() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "AboutPage",
    name: "About RelatiV",
    url, description,
    mainEntity: { "@id": `${PUBLIC_ORIGIN}/#organization` },
    about: {
      "@type": "SoftwareApplication",
      name: "RelatiV",
      applicationCategory: "MultimediaApplication",
      operatingSystem: "Web",
      url: `${PUBLIC_ORIGIN}/`,
      description,
      featureList: ["Personalized clip selection", "Automatic captions", "Vertical reframing", "Post scheduling"],
    },
  };

  return (
    <div className={styles.page}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(schema).replace(/</g, "\\u003c") }} />
      <div className={styles.wrap}>
        <header className={styles.about}>
          <div>
            <div className={styles.tag}>About RelatiV</div>
            <h1>One video. <br />Many ways <br />to <span>cut it.</span></h1>
            <p>RelatiV is an AI video clipper that turns podcasts, streams and interviews into captioned vertical videos. Your creative preferences help it choose which moments to suggest.</p>
            <Link className={styles.action} href="/dashboard">Start clipping <ArrowUpRight size={18} /></Link>
          </div>
          {demo && (
            <figure>
              <Link href={"/demos/" + demo.id} className={styles.reel}>
                <div className={styles.strip}>
                  {demo.clips.slice(0, 3).map(clip => (
                    <div key={clip.id}>
                      <Image src={clip.thumb} alt={clip.title} fill priority sizes="(max-width: 800px) 29vw, 190px" />
                      <span>{clip.durationLabel}</span>
                    </div>
                  ))}
                </div>
                <div className={styles.timeline} aria-hidden="true" />
                <strong>Watch the cuts <ArrowUpRight size={18} /></strong>
              </Link>
              <figcaption>From a {demo.durationLabel} tour of The Futur HQ with Chris Do. <a href={demo.url}>Original video</a></figcaption>
            </figure>
          )}
        </header>
        <section className={styles.split}>
          <h2>Why we built RelatiV</h2>
          <div className={styles.copy}>
            <p>Ask two editors to clip the same interview. One keeps the guest’s funniest story. The other spots a quiet explanation that answers a question their subscribers ask every week.</p>
            <p>We built RelatiV to make that choice easier to express. Tell it who you’re making videos for and what makes a moment worth keeping. It can search the transcript and prepare cuts while you decide which ones sound like you.</p>
            <Link href="/blog/build-a-creative-taste-brief">Write a brief for your next edit</Link>
          </div>
        </section>
        <section className={styles.split}>
          <h2>From recording to short</h2>
          <ol className={styles.steps}>
            <li><h3>Find a complete thought</h3><p>Paste a YouTube link or upload a recording you have rights to use. RelatiV transcribes it and suggests moments with a beginning and an ending.</p></li>
            <li><h3>Check the vertical cut</h3><p>Review the 9:16 framing and captions in Studio. Check names, speaker changes and any setup a new viewer needs to understand the payoff.</p></li>
            <li><h3>Publish and review</h3><p>Download from Clip Vault or schedule to a connected account. Use <Link href="/blog/audience-feedback-without-losing-your-voice">audience feedback</Link> to decide what you want to change next time.</p></li>
          </ol>
        </section>
        <section className={styles.split}>
          <h2>Creator questions</h2>
          <div className={styles.answers}>
            {questions.map(item => (
              <details key={item.question}>
                <summary>{item.question}</summary>
                <p>{item.answer}</p>
              </details>
            ))}
          </div>
        </section>
        <div className={styles.end}>
          <div><h2>Talk to the team</h2><p>RelatiV is operated by 80 Galaxy Media. <Link href="/privacy">How we handle your data</Link></p></div>
          <Link className={styles.action} href="/contact">Contact us <ArrowUpRight size={18} /></Link>
        </div>
      </div>
    </div>
  );
}
