import { useState, type ReactNode } from "react";
import registry from "@/lib/caption_styles.json";
import styles from "./CaptionExample.module.css";
import { Check, ImageOff } from "lucide-react";
import { clipSizes, type ClipRatio } from "@/lib/clipSize";
import { getYouTubeThumbnail, getYouTubeThumbnailFallback } from "@/lib/youtube";

type Props = {
  preset?: keyof typeof registry.presets;
  language?: string;
  position?: string;
  accent?: string;
  url: string;
  ratio: ClipRatio;
  disabled?: boolean;
  onChange: (ratio: ClipRatio) => void;
  children: ReactNode;
};

export default function ClipSizePreview({ url, ratio, onChange, children, disabled, preset, language, position, accent }: Props) {
  const style = preset && registry.presets[preset];
  const words = language === "hi" ? ["कहानी", "शुरू हुई"] : language === "hinglish" ? ["Kahani", "shuru hui"] : ["It all", "started"];
  const top = position === "upper" ? 25 : position === "lower" ? 75 : position === "middle" ? 50 : (style?.position.y_percent ?? .62) * 100;
  const [src, setSrc] = useState(() => getYouTubeThumbnail(url));
  const fallback = getYouTubeThumbnailFallback(url);
  const [width, height] = clipSizes[ratio];
  const image = src ? `url("${src}")` : undefined;

  return (
    <aside className="contents text-white md:sticky md:top-0 md:flex md:flex-col md:gap-4 md:rounded-2xl md:bg-[#17191f] md:p-4">
      <fieldset disabled={disabled} className="order-1 min-w-0 disabled:opacity-60 disabled:[&_button]:cursor-not-allowed">
        <legend className="mb-3 flex w-full items-center justify-between text-sm font-bold">
          Clip size
          <span className="text-xs font-medium tabular-nums text-white/70">{width} × {height}</span>
        </legend>
        <div className="grid grid-cols-4 gap-1.5">
          {(Object.keys(clipSizes) as ClipRatio[]).map((size) => {
            const [w, h] = clipSizes[size];
            return (
              <button key={size} type="button" onClick={() => onChange(size)}
                aria-pressed={size === ratio}
                className="relative flex h-19 cursor-pointer flex-col items-center justify-end gap-1.5 rounded-xl border border-white/10 bg-white/5 pb-2 text-xs font-semibold hover:bg-white/10 aria-pressed:border-white aria-pressed:bg-white/15 focus-visible:outline-2 focus-visible:outline-offset-2">
                <span aria-hidden className="rounded-[3px] border-[1.5px] border-current bg-white/10"
                  style={{ width: 32 * w / Math.max(w, h), height: 32 * h / Math.max(w, h) }} />
                {size}
                {size === ratio && <Check aria-hidden size={13} strokeWidth={3} className="absolute right-1 top-1 rounded-full bg-white p-0.5 text-black" />}
              </button>
            );
          })}
        </div>
      </fieldset>
      <div aria-label={`Preview, ${ratio}`} role="img"
        style={{ aspectRatio: width / height, containerType:"inline-size", maxWidth: `min(${290 * width / height}px, ${34 * width / height}dvh)` }}
        className="relative order-2 mx-auto w-full overflow-hidden rounded-xl bg-black/40">
        {src ? (
          <>
            <div className="absolute inset-0 scale-125 bg-cover bg-center brightness-75 blur-xl" style={{ backgroundImage: image }} />
            <div className="relative h-full w-full bg-cover bg-center brightness-75" style={{ backgroundImage: image }} />
          </>
        ) : <ImageOff className="absolute inset-0 m-auto text-white/50" />}
        {style && <div aria-hidden key={style.id + language} className={styles.sample} data-effect={style.animation.type}
          style={{top:top+"%", fontFamily:language === "hi" ? "Noto Sans Devanagari Bold" : style.font.family,
            fontWeight:style.font.weight, textTransform:style.case === "upper" ? "uppercase" : "none",
            WebkitTextStroke:style.outline_px ? "0.7px black" : undefined}}>
          <span>{words[0]}</span>{preset === "stack" ? <br /> : " "}
          <span style={{animationDelay:".18s",color:accent || style.colors.accent}}>{words[1]}</span>
        </div>}
      </div>
      {src && (
        // Native image lets us detect YouTube's missing-thumbnail placeholder.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" hidden
          onLoad={event => {
            if (event.currentTarget.naturalWidth <= 120) setSrc(src === fallback ? null : fallback);
          }}
          onError={() => setSrc(src === fallback ? null : fallback)} />
      )}
      <div className="order-4 space-y-3">
        {children}
      </div>
    </aside>
  );
}
