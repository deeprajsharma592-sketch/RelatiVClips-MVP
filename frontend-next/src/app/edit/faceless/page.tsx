import { redirect } from "next/navigation";
import { getEditOwner } from "../access";
import FacelessEntry from "./FacelessEntry";

export const metadata = {
  title: "Faceless Documentary · RelatiV",
  robots: { index: false, follow: false },
};

export default async function FacelessPage() {
  const owner = await getEditOwner();
  if (!owner) redirect("/dashboard");
  return <FacelessEntry owner={owner} />;
}
