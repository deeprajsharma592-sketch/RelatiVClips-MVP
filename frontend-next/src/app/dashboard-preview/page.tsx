import { notFound } from "next/navigation";
import Preview from "./Preview";

export default function HomePreview() {
  if (process.env.NODE_ENV !== "development") notFound();
  return <Preview />;
}
