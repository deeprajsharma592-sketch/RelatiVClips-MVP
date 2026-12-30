import Direct from "./studio/Direct";
import { redirect } from "next/navigation";
import { getEditOwner } from "./access";
import { exportDeadline } from "./playground/window";
import type { Metadata } from "next";
import EditComingSoon from "@/components/edit-workspace/EditComingSoon";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";

export const metadata: Metadata = {
  title: "RelatiV Edit",
  description:
    "Create vertical shorts in RelatiV Edit.",
  robots: { index: false, follow: false },
};

// Gate all workspace variants on the server before loading the editor.
function isExportSessionOpen() {
  return Date.now() < exportDeadline;
}
export default async function EditPage({
  searchParams,
}: {
  searchParams: Promise<{ workspace?: string }>;
}) {
  const { workspace } = await searchParams;
  if (!workspace) redirect("/dashboard");
  const owner = await getEditOwner();
  if (!owner) return <EditComingSoon />;
  if (workspace === "studio") return <Direct owner={owner} />;
  if (workspace === "classic") {
    return (
      <EditWorkspace
        interactive={false}
        playground
        loq={false}
      />
    );
  }
  return (
    <EditWorkspace
      interactive
      playground
      loq={isExportSessionOpen()}
    />
  );
}
