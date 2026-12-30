import type { ReactNode } from "react";
import "./studio-page.css";

export type StudioPageProps = { searchParams: Promise<{ from?: string }> };

export function StudioPage({ studio, children }: { studio: boolean; children: ReactNode }) {
  if (!studio) return children;
  return <div data-studio-page data-theme="black">{children}</div>;
}
