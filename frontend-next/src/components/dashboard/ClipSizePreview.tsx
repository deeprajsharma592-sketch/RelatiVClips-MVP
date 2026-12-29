import { useState, type ReactNode } from "react";
import { Check, ImageOff } from "lucide-react";
import { clipSizes, type ClipRatio } from "@/lib/clipSize";
import { getYouTubeThumbnail, getYouTubeThumbnailFallback } from "@/lib/youtube";

type Props = {
  url: string;
  ratio: ClipRatio;
  disabled?: boolean;
  onChange: (ratio: ClipRatio) => void;
  children: ReactNode;
};

export default function ClipSizePreview({ url, ratio, onChange, children, disabled }: Props) {
  const [src, setSrc] = useState(() => getYouTubeThumbnail(url));
  const fallback = getYouTubeThumbnailFallback(url);
  const [width, height] = clipSizes[ratio];
  const image = src ? `url("${src}")` : undefined;

  return (
    <aside className="flex flex-col gap-4 rounded-2xl border border-[#F2EFE9]/[0.08] bg-[#15171C] p-4 text-[#F2EFE9] md:sticky md:top-0">
      <fieldset disabled={disabled} className="disabled:opacity-60 disabled:[&_button]:cursor-not-allowed">
        <legend className="mb-3 flex w-full items-center justify-between text-sm font-semibold text-[#F2EFE9]">
          Clip size
          <span className="text-xs font-medium tabular-nums text-[#F2EFE9]/[0.62]">{width} × {height}</span>
        </legend>
        <div className="grid grid-cols-4 gap-1.5">
          {(Object.keys(clipSizes) as ClipRatio[]).map((size) => {
            const [w, h] = clipSizes[size];
            return (
              <button key={size} type="button" onClick={() => onChange(size)}
                aria-pressed={size === ratio}
                className="relative flex h-19 cursor-pointer flex-col items-center justify-end gap-1.5 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/70 pb-2 text-xs font-semibold tabular-nums text-[#F2EFE9]/80 transition hover:border-[#F2EFE9]/[0.16] hover:bg-[#1D2028] hover:text-[#F2EFE9] aria-pressed:border-[#4D74FF] aria-pressed:bg-[#4D74FF]/[0.14] aria-pressed:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none">
                <span aria-hidden className="rounded-[3px] border-[1.5px] border-current bg-[#F2EFE9]/[0.08]"
                  style={{ width: 32 * w / Math.max(w, h), height: 32 * h / Math.max(w, h) }} />
                {size}
                {size === ratio && <Check aria-hidden size={13} strokeWidth={3} className="absolute right-1 top-1 rounded-full bg-[#4D74FF] p-0.5 text-[#F2EFE9]" />}
              </button>
            );
          })}
        </div>
      </fieldset>
      <div aria-label={`Preview, ${ratio}`} role="img"
        style={{ aspectRatio: width / height, maxWidth: 390 * width / height }}
        className="relative mx-auto w-full overflow-hidden rounded-xl border border-[#F2EFE9]/[0.08] bg-[#0E0F12]">
        {src ? (
          <>
            <div className="absolute inset-0 scale-125 bg-cover bg-center brightness-75 blur-xl" style={{ backgroundImage: image }} />
            <div className="relative mx-auto h-full aspect-[9/16] bg-cover bg-center" style={{ backgroundImage: image }} />
          </>
        ) : <ImageOff className="absolute inset-0 m-auto text-[#F2EFE9]/40" />}
      </div>
      <div className="flex items-center gap-3 border-y border-[#F2EFE9]/[0.08] py-3">
        {src && (
          // Native image lets us detect YouTube's 120px missing-thumbnail placeholder.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt="Source video thumbnail" className="aspect-video w-28 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12] object-cover"
            onLoad={(event) => {
              if (event.currentTarget.naturalWidth <= 120) setSrc(src === fallback ? null : fallback);
            }}
            onError={() => setSrc(src === fallback ? null : fallback)} />
        )}
        <div className="min-w-0">
          <p className="text-xs font-semibold text-[#F2EFE9]">Source video</p>
          <a href={url} target="_blank" rel="noreferrer" title={url}
            className="mt-1 block truncate rounded text-xs text-[#F2EFE9]/[0.62] transition hover:text-[#4D74FF] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">{url.replace(/^https?:\/\/(www\.)?/, "")}</a>
        </div>
      </div>
      {children}
    </aside>
  );
}
