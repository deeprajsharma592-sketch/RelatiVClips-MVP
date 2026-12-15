import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Scissors } from "lucide-react";
import BlogListClient from "./BlogListClient";
import { posts } from "./data";
import styles from "../editorial.module.css";

const title = "AI Video Clipping Blog: Shorts, Reels & TikTok | RelatiV";
const description = "Learn to turn long videos and podcasts into short clips. Explore worked edits, vertical framing, captions and audience feedback with RelatiV.";
const url = "https://relativclips.com/blog";
const [featured, ...library] = posts;

export const metadata: Metadata = {
  title, description,
  alternates: { canonical: "/blog" },
  openGraph: { title, description, url, type: "website", images: [featured.cover] },
  twitter: { card: "summary_large_image", title, description, images: [featured.cover] },
};

export default function BlogIndex() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "Blog",
    "@id": url + "#blog",
    name: "The RelatiV clipping blog",
    url, description,
    publisher: { "@id": "https://relativclips.com/#organization" },
    blogPost: posts.map(post => ({
      "@type": "BlogPosting",
      "@id": url + "/" + post.slug + "#article",
      url: url + "/" + post.slug,
      headline: post.title,
      datePublished: post.date,
      dateModified: post.modified ?? post.date,
    })),
  };

  return (
    <div className={styles.page}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(schema).replace(/</g, "\\u003c") }} />
      <div className={styles.wrap}>
        <header className={styles.masthead}>
          <h1>The clipping blog<span>.</span></h1>
          <p>Practical edits for creators turning long videos into YouTube Shorts, Instagram Reels and TikToks.</p>
        </header>
        <Link className={styles.feature} href={"/blog/" + featured.slug}>
          <div className={styles.podcast}>
            <Image src={featured.cover} alt="Two podcast speakers framed side by side" fill priority sizes="(max-width: 800px) 95vw, 800px" />
            <Image src={featured.cover} alt="" fill priority sizes="(max-width: 800px) 95vw, 800px" />
            <span className={styles.trim} aria-hidden="true"><Scissors size={17} />Split screen</span>
          </div>
          <div className={styles.intro}>
            <div className={styles.tag}>Featured guide</div>
            <h2>{featured.title}</h2>
            <p>{featured.dek}</p>
            <span className={styles.action}>Read the walkthrough <ArrowUpRight size={18} /></span>
          </div>
        </Link>
        <section className={styles.library}>
          <h2>More to explore</h2>
          <div className={styles.grid}>
            {library.map(post => (
              <article key={post.slug}>
                <Link href={"/blog/" + post.slug}>
                  <div className={styles.cover}>
                    <Image src={post.cover} alt="" fill sizes="(max-width: 600px) 95vw, (max-width: 900px) 45vw, 380px" />
                  </div>
                  <div className={styles.byline}>
                    <span className={styles.tag}>{post.tag}</span>
                    <span>{post.readTime} read</span>
                  </div>
                  <h3>{post.title}</h3>
                  <p>{post.dek}</p>
                </Link>
              </article>
            ))}
          </div>
        </section>
        <BlogListClient />
        <div className={styles.end}>
          <h2>Try an edit on your own footage.</h2>
          <Link className={styles.action} href="/dashboard">Open Studio <ArrowUpRight size={18} /></Link>
        </div>
      </div>
    </div>
  );
}
