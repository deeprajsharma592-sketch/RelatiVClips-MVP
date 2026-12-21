import { publicPageMetadata } from "@/lib/page-metadata";
import CampaignsPage from "./CampaignsPage";

export const metadata = publicPageMetadata({
  title: "Open clipping campaigns — RelatiV",
  description:
    "Browse open clipping campaigns, compare payout per verified view and submit your best clips. New campaigns are posted regularly.",
  path: "/campaigns",
});

export default CampaignsPage;
