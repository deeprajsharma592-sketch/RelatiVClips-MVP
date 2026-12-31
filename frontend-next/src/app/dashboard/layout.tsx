import { WorkspaceProvider } from "@/components/dashboard/WorkspaceDraft";
import { getEditOwner } from "../edit/access";
import { EditOwner } from "@/components/dashboard/EditAccess";
import type { ReactNode } from "react";
import styles from "./dashboard.module.css";

export default async function DashboardLayout({
  children,
}: {
  children: ReactNode;
}) {
  return (
    <div className={styles.typography}>
      <EditOwner value={await getEditOwner()}>
        <WorkspaceProvider>{children}</WorkspaceProvider>
      </EditOwner>
    </div>
  );
}
