import { notFound, redirect } from "next/navigation";

export default function LegacyHomePreview() {
  if (process.env.NODE_ENV !== "development") notFound();
  redirect("/dashboard-preview");
}
