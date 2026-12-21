import type { Metadata } from "next";

type PublicPageMetadata = {
  title: string;
  description: string;
  path: `/${string}` | "/";
};

const OG_IMAGE = {
  url: "/og-image.png",
  width: 1200,
  height: 630,
  alt: "RelatiV — personalized AI video clipping",
};

/**
 * Metadata for public marketing pages that live behind a client component.
 *
 * Next.js only reads `metadata` from server components, so each route keeps a
 * small `page.tsx` wrapper and renders its interactive body from a sibling
 * client file. Sharing the Open Graph and Twitter defaults here keeps those
 * pages from silently inheriting the homepage card.
 */
export function publicPageMetadata({ title, description, path }: PublicPageMetadata): Metadata {
  return {
    title,
    description,
    alternates: { canonical: path },
    openGraph: {
      title,
      description,
      url: path,
      siteName: "RelatiV",
      locale: "en_US",
      type: "website",
      images: [OG_IMAGE],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: ["/twitter-card.png"],
    },
  };
}
