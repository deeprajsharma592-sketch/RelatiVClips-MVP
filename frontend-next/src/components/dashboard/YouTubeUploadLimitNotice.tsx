import { ExternalLink } from "lucide-react";

export function isYouTubeUploadLimitError(message?: string | null): boolean {
  if (!message) return false;
  return /uploadlimitexceeded|daily upload limit|channel reached its daily upload|increased daily video uploads/i.test(message);
}

export default function YouTubeUploadLimitNotice() {
  return (
    <div className="rounded-lg border border-amber-300/60 bg-amber-50 p-3 text-[11px] leading-relaxed text-[#4B3812]">
      <p className="font-semibold text-[#141519]">
        How to increase your YouTube daily upload limit:
      </p>
      <ol className="mt-1.5 list-decimal space-y-0.5 pl-4">
        <li>
          Open <strong>YouTube Studio</strong> → <strong>Settings</strong>
        </li>
        <li>
          Go to <strong>Channel</strong> → <strong>Feature eligibility</strong>
        </li>
        <li>
          Enable <strong>3. Advanced features</strong> (increases daily video uploads)
        </li>
      </ol>
      <a
        href="https://studio.youtube.com/"
        target="_blank"
        rel="noopener noreferrer"
        className="mt-2 inline-flex items-center gap-1 font-semibold text-[#2546D8] hover:underline"
      >
        <span>Open YouTube Studio</span>
        <ExternalLink size={11} />
      </a>
    </div>
  );
}
