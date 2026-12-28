import Direct from "./studio/Direct";
import { exportDeadline } from "./playground/window";
import { playgroundAccess } from "@/lib/playground-access";
import type { Metadata } from "next";
import EditLanding from "@/components/edit-workspace/EditLanding";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";
import { getSupabasePublicConfig } from "@/lib/supabase/config";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const metadata: Metadata = {
  title: "RelatiV Edit",
  description: "Trim scenes, animate titles and export an MP4 in your browser.",
  robots: { index: false, follow: false },
};

function isExportSessionOpen() {
  return Date.now() < exportDeadline;
}
export default async function EditPage({
  searchParams,
}: {
  searchParams: Promise<{ workspace?: string }>;
}) {
  if (!getSupabasePublicConfig()) {
    return <EditLanding />;
  }

  let verified = false;
  let owner = "";
  let playground = false;
  try {
    const supabase = await createSupabaseServerClient();
    const { data } = await supabase.auth.getUser();
    verified = Boolean(
      data.user?.email_confirmed_at && !data.user.is_anonymous,
    );
    playground = playgroundAccess(data.user);
    owner = data.user?.id ?? "";
  } catch {
    // An auth outage must not turn the public page into an error screen.
    verified = false;
  }

  if (!verified || !owner) {
    return <EditLanding />;
  }

  const { workspace } = await searchParams;
  if (workspace !== "classic" && (!playground || workspace === "studio"))
    return <Direct owner={owner} tester={playground} />;
  const interactive = playground && workspace !== "classic";
  const loq = interactive && isExportSessionOpen();
  return (
    <EditWorkspace
      interactive={interactive}
      playground={playground}
      loq={loq}
    />
  );
}
