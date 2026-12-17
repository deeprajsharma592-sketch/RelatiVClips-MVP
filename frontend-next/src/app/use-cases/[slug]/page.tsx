import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import UseCaseHero from "@/components/use-cases/UseCaseHero";
import UseCaseDemos from "@/components/use-cases/UseCaseDemos";
import UseCaseArticle from "@/components/use-cases/UseCaseArticle";
import UseCaseComparison from "@/components/use-cases/UseCaseComparison";
import RelatedUseCases from "@/components/use-cases/RelatedUseCases";
import { USE_CASES, getUseCase } from "@/lib/useCases";

interface UseCasePageProps {
  params: Promise<{ slug: string }>;
}

export function generateStaticParams() {
  return USE_CASES.map((useCase) => ({ slug: useCase.slug }));
}

export async function generateMetadata({ params }: UseCasePageProps): Promise<Metadata> {
  const { slug } = await params;
  const useCase = getUseCase(slug);
  if (!useCase) return {};

  return {
    title: useCase.seo.title,
    description: useCase.seo.description,
    alternates: { canonical: `/use-cases/${useCase.slug}` },
    openGraph: {
      title: useCase.seo.title,
      description: useCase.seo.description,
      url: `/use-cases/${useCase.slug}`,
      type: "article",
      images: [{ url: "/og-image.png", width: 1200, height: 630, alt: useCase.seo.title }],
    },
    twitter: {
      card: "summary_large_image",
      title: useCase.seo.title,
      description: useCase.seo.description,
      images: ["/og-image.png"],
    },
  };
}

export default async function UseCasePage({ params }: UseCasePageProps) {
  const { slug } = await params;
  const useCase = getUseCase(slug);
  if (!useCase) notFound();

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "WebPage",
    name: useCase.seo.title,
    description: useCase.seo.description,
    url: `${PUBLIC_ORIGIN}/use-cases/${useCase.slug}`,
    isPartOf: { "@type": "WebSite", name: "RelatiV", url: PUBLIC_ORIGIN },
    about: {
      "@type": "SoftwareApplication",
      name: "RelatiV",
      applicationCategory: "MultimediaApplication",
      operatingSystem: "Web",
    },
  };

  return (
    <main className="min-h-screen bg-[#F6F3EC] text-[#141519] selection:bg-[#2546D8] selection:text-white">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }}
      />
      <UseCaseHero
        eyebrow={useCase.eyebrow}
        titleLead={useCase.titleLead}
        titleAccent={useCase.titleAccent}
        description={useCase.description}
        inputPlaceholder={useCase.inputPlaceholder}
        sourceNote={useCase.sourceNote}
      />
      <UseCaseDemos useCase={useCase} />
      <UseCaseArticle useCase={useCase} />
      <UseCaseComparison useCase={useCase} />
      <RelatedUseCases current={useCase} />
    </main>
  );
}
