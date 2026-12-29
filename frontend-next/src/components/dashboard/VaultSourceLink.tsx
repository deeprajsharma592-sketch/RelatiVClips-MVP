import { ExternalLink } from "lucide-react";

export default function VaultSourceLink({
  href,
  elevated = true,
}: {
  href?: string;
  elevated?: boolean;
}) {
  if (!href) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`${elevated ? "relative z-20 " : ""}inline-flex min-h-8 items-center gap-1 rounded text-xs font-medium text-[#4D74FF] underline-offset-4 transition hover:text-[#7694FF] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]`}
    >
      YouTube source
      <ExternalLink size={13} aria-hidden="true" />
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}
