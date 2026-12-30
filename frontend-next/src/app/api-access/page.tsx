import { StudioPage, type StudioPageProps } from "@/components/dashboard/StudioPage";
import { publicPageMetadata } from "@/lib/page-metadata";
import ApiAccessPage from "./ApiAccessPage";

export const metadata = publicPageMetadata({
  title: "Video clipping API for developers | RelatiV",
  description: "Explore REST examples for generating vertical video clips with captions and face tracking, and contact RelatiV about API access.",
  path: "/api-access",
});

export default async function Page({ searchParams }: StudioPageProps) {
  return (
    <StudioPage studio={(await searchParams).from === "dashboard"}>
      <ApiAccessPage />
    </StudioPage>
  );
}
