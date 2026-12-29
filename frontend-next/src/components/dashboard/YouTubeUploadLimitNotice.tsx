import { ExternalLink } from "lucide-react";

export function isYouTubeUploadLimitError(message?: string | null): boolean {
  if (!message) return false;
  return /uploadlimitexceeded|daily upload limit|channel reached its daily upload|increased daily video uploads/i.test(message);
}

export default function YouTubeUploadLimitNotice() {
  return (
    <div className="rounded-lg border border-[#E8A849]/30 bg-[#E8A849]/12 p-3 text-[11px] leading-relaxed text-[#F2EFE9]/80">
      <p className="font-semibold text-[#E8A849]">
        How to increase your YouTube daily upload limit:
      </p>
      <ol className="mt-1.5 list-decimal space-y-0.5 pl-4">
        <li>
          Open <strong className="text-[#F2EFE9]">YouTube Studio</strong> → <strong className="text-[#F2EFE9]">Settings</strong>
        </li>
        <li>
          Go to <strong className="text-[#F2EFE9]">Channel</strong> → <strong className="text-[#F2EFE9]">Feature eligibility</strong>
        </li>
        <li>
          Enable <strong className="text-[#F2EFE9]">3. Advanced features</strong> (increases daily video uploads)
        </li>
      </ol>
      <a
        href="https://studio.youtube.com/"
        target="_blank"
        rel="noopener noreferrer"
        className="mt-2 inline-flex items-center gap-1 font-semibold text-[#8BA6FF] hover:text-[#4D74FF] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] rounded"
      >
        <span>Open YouTube Studio</span>
        <ExternalLink size={11} />
      </a>
    </div>
  );
}
