import { redirect } from "next/navigation";

// The launch site no longer has a public-beta surface. Keep the old URL
// working for inbound links without exposing pre-launch messaging.
export default function BetaPage() {
  redirect("/");
}
