import type { Metadata } from "next";
import EditComingSoon from "@/components/edit-workspace/EditComingSoon";
import { getEditOwner } from "../access";
import TalkingHeadEntry from "./TalkingHeadEntry";

export const metadata: Metadata = {
  title: "Talking Head Edits · RelatiV Edit",
  description:
    "Upload a talking-head recording for a clean base cut, personalized creative directions, and vertical export.",
  robots: { index: false, follow: false },
};

export default async function TalkingHeadPage() {
  const owner = await getEditOwner();
  if (!owner) return <EditComingSoon />;
  return <TalkingHeadEntry owner={owner} />;
}
