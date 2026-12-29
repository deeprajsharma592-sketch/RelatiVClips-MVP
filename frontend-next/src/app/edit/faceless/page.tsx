import type { Metadata } from "next";
import EditComingSoon from "@/components/edit-workspace/EditComingSoon";
import { getEditOwner } from "../access";
import FacelessEntry from "./FacelessEntry";

export const metadata: Metadata = {
  title: "Faceless Videos · RelatiV Edit",
  description:
    "Create 2D faceless story reels with voiceover, captions, sound design, and vertical export.",
  robots: { index: false, follow: false },
};

export default async function FacelessPage() {
  const owner = await getEditOwner();
  if (!owner) return <EditComingSoon />;
  return <FacelessEntry owner={owner} />;
}
