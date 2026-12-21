import { publicPageMetadata } from "@/lib/page-metadata";
import ServicesPage from "./ServicesPage";

export const metadata = publicPageMetadata({
  title: "How RelatiV turns long video into clips",
  description:
    "See the RelatiV pipeline: source a video, set clip preferences, review selected moments, then publish or download vertical clips with captions.",
  path: "/services",
});

export default ServicesPage;
