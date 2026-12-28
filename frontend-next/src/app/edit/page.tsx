import Direct from "./studio/Direct";
import { exportDeadline } from "./playground/window";
import { playgroundAccess } from "@/lib/playground-access";
import type { Metadata } from "next";
import EditComingSoon from "@/components/edit-workspace/EditComingSoon";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";
import { getSupabasePublicConfig } from "@/lib/supabase/config";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const metadata: Metadata = {
  title: "RelatiV Edit",
  description:
    "Drop a long recording, say how you want it cut, and get a post-ready vertical short. RelatiV Edit is opening to invited creators first.",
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
  if (!getSupabasePublicConfig()) {
    return <EditComingSoon />;
  }

  let owner = "";
  try {
    const supabase = await createSupabaseServerClient();
    const { data, error } = await supabase.auth.getUser();
    if (!error && data.user?.id && playgroundAccess(data.user))
      owner = data.user.id;
  } catch {
    return <EditComingSoon />;
  }

  if (!owner) return <EditComingSoon />;
  const { workspace } = await searchParams;
  if (workspace === "studio") return <Direct owner={owner} />;
  const interactive = workspace !== "classic";
  return (
    <EditWorkspace
      interactive={interactive}
      playground
      loq={interactive && isExportSessionOpen()}
    />
  );
}
