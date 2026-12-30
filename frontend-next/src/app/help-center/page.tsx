import { StudioPage, type StudioPageProps } from "@/components/dashboard/StudioPage";
import { publicPageMetadata } from "@/lib/page-metadata";
import HelpCenterPage from "./HelpCenterPage";

export const metadata = publicPageMetadata({
  title: "Help center and support — RelatiV",
  description:
    "Answers on processing, credits, YouTube uploads, captions and account data. Search common questions or contact the RelatiV support team.",
  path: "/help-center",
});

export default async function Page({ searchParams }: StudioPageProps) {
  return (
    <StudioPage studio={(await searchParams).from === "dashboard"}>
      <HelpCenterPage />
    </StudioPage>
  );
}
