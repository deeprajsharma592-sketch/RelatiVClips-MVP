import { StudioPage, type StudioPageProps } from "@/components/dashboard/StudioPage";
import AccountPage from "./AccountPage";

export default async function Page({ searchParams }: StudioPageProps) {
  return (
    <StudioPage studio={(await searchParams).from === "dashboard"}>
      <AccountPage />
    </StudioPage>
  );
}
