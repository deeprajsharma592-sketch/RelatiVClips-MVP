import Link from "next/link";
import { ArrowRight } from "lucide-react";

export default function LaunchBadge() {
  return (
    <Link
      href="/blog/relativ-2-0-launch"
      className="inline-flex min-h-11 items-center gap-2 rounded-full border border-[#2546D8]/25 bg-[#FAF8F3] px-4 text-xs font-semibold text-[#2546D8] hover:border-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-4 sm:text-sm"
    >
      RelatiV 2.0 Open Beta <ArrowRight size={15} aria-hidden />
    </Link>
  );
}
