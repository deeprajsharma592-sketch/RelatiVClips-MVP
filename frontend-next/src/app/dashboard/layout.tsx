import type { ReactNode } from "react";
import styles from "./dashboard.module.css";

export default function DashboardLayout({ children }: { children: ReactNode }) {
  return <div className={`${styles.typography} bg-[#0E0F12] text-[#F2EFE9]`}>{children}</div>;
}
