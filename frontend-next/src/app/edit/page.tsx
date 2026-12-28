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

/**
 * Public by design: signed-out visitors see the coming-soon page, not a login
 * wall. The workspace itself stays behind the beta allowlist, which the client
 * checks against `/api/v1/edit/access` after a verified session.
 */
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

  let verified = false;
  let owner = "";
  let playground = false;
  try {
    const supabase = await createSupabaseServerClient();
    const { data } = await supabase.auth.getUser();
    verified = Boolean(data.user);
    playground = playgroundAccess(data.user);
    owner = data.user?.id ?? "";
  } catch {
    // An auth outage must not turn the public page into an error screen.
    verified = false;
  }

  if (!verified) {
    return <EditComingSoon />;
  }

  if (playground && owner && (await searchParams).workspace === "studio")
    return <Direct owner={owner} />;
  const interactive =
    playground && (await searchParams).workspace !== "classic";
  const loq = interactive && isExportSessionOpen();
  return (
    <EditWorkspace
      interactive={interactive}
      playground={playground}
      loq={loq}
    />
  );
}
