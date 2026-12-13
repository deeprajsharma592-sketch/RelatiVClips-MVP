import type { Metadata } from "next";
import DemosDirectory from "@/components/demos/DemosDirectory";

export const metadata: Metadata = {
  title: "Explore Demo Clips — RelatiV",
  description:
    "Browse real long-form videos turned into vertical shorts by RelatiV across Business, Tech, Documentary, Entertainment, Gaming, Music, and Podcast.",
  alternates: { canonical: "/demos" },
  openGraph: {
    url: "/demos",
    title: "Explore Demo Clips — RelatiV",
    description:
      "See real long-form videos turned into vertical shorts by RelatiV.",
  },
};

export default function DemosPage() {
  return <DemosDirectory />;
}
