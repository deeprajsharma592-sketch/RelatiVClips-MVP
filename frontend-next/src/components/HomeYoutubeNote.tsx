import Link from "next/link";
import { ArrowUpRight, ShieldCheck } from "lucide-react";

const YOUTUBE_ACCESS_RULES = [
  {
    title: "Uploads happen only after you confirm them.",
    body: "You preview the clip, edit the title and description, pick the visibility, and press a confirm button that names the channel. That confirmation covers that one clip, expires in ten minutes, and can be used once.",
  },
  {
    title: "There is no automatic posting.",
    body: "RelatiV does not upload, publish, comment, or reply on YouTube automatically or on a schedule, and there is no YouTube auto-post setting.",
  },
  {
    title: "No API or agent connector.",
    body: "RelatiV does not offer an API, MCP server, or AI-agent connector that gives third parties access to your YouTube data or account. Our clip-generation API accepts a video URL or file and returns clips; it has no YouTube account, token, analytics, or publishing access.",
  },
];

/**
 * Homepage disclosure for Google's YouTube API scope review. Every sentence
 * here matches an implemented behaviour: per-upload confirmation, no automatic
 * posting, no third-party connector, revocable access.
 */
export default function HomeYoutubeNote() {
  return (
    <section
      id="youtube-access"
      aria-labelledby="youtube-access-title"
      className="relative w-full scroll-mt-24 bg-[#F6F3EC]"
    >
      <div className="mx-auto w-full max-w-[1180px] px-5 pb-20 pt-16 sm:px-8 sm:pb-24 sm:pt-20 lg:pb-28 lg:pt-24">
        <div className="grid gap-10 border-t border-[#141519]/[0.12] pt-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:gap-20 lg:pt-14">
          <div className="lg:sticky lg:top-28 lg:self-start" data-reveal>
            <h2
              id="youtube-access-title"
              className="max-w-[420px] font-display text-[clamp(2.4rem,4.6vw,4rem)] font-semibold leading-[0.98] tracking-[-0.045em] text-[#141519] text-balance"
            >
              YouTube access stays inside RelatiV.
            </h2>
            <p className="mt-6 max-w-[360px] font-sans text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
              Connecting a channel lets RelatiV show it to you, read its
              analytics, and upload a clip you reviewed.{" "}
              <span className="font-medium text-[#141519]">
                It does not let anyone else reach your channel.
              </span>
            </p>

            <div className="mt-8 border-t border-[#141519]/[0.12] pt-5">
              <p className="font-sans text-[13px] leading-relaxed text-[#4B5260]">
                Want the full breakdown?{" "}
                <Link
                  href="/youtube-api-services"
                  className="group inline-flex items-center gap-1 border-b border-[#141519]/30 pb-0.5 font-semibold text-[#141519] transition-colors hover:border-[#2546D8] hover:text-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#2546D8]"
                >
                  YouTube API Services disclosure.
                  <ArrowUpRight
                    aria-hidden="true"
                    size={12}
                    strokeWidth={2}
                    className="transition-transform duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transition-none"
                  />
                </Link>
              </p>
            </div>
          </div>

          <div className="border-t border-[#141519]/[0.15]" data-reveal-group>
            {YOUTUBE_ACCESS_RULES.map(({ title, body }, index) => (
              <div
                key={title}
                data-reveal
                className="border-b border-[#141519]/[0.15] py-5 sm:py-6"
              >
                <div className="flex items-start gap-4">
                  <span
                    aria-hidden="true"
                    className="mt-[6px] w-6 shrink-0 font-mono text-[10px] tabular-nums leading-none text-[#8A919E]"
                  >
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div className="min-w-0 flex-1">
                    <h3 className="font-display text-[16px] font-medium leading-snug tracking-[-0.02em] text-[#141519] sm:text-[18px]">
                      {title}
                    </h3>
                    <p className="mt-2.5 max-w-[640px] pr-1 font-sans text-[14.5px] leading-relaxed text-[#4B5260] sm:pr-8 sm:text-[15px]">
                      {body}
                    </p>
                  </div>
                  <span
                    aria-hidden="true"
                    className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full border border-[#141519]/15 text-[#2546D8]"
                  >
                    <ShieldCheck size={14} strokeWidth={1.75} />
                  </span>
                </div>
              </div>
            ))}

            <p className="pt-6 font-sans text-[13px] leading-relaxed text-[#666E7D] sm:pl-10">
              You can revoke access any time at{" "}
              <a
                href="https://myaccount.google.com/permissions"
                target="_blank"
                rel="noreferrer"
                className="font-medium text-[#141519] underline decoration-[#141519]/25 underline-offset-2 transition-colors hover:text-[#2546D8] hover:decoration-[#2546D8]"
              >
                myaccount.google.com/permissions
              </a>{" "}
              or disconnect the channel in RelatiV. Also see the{" "}
              <a
                href="https://www.youtube.com/t/terms"
                target="_blank"
                rel="noreferrer"
                className="underline decoration-[#141519]/20 underline-offset-2 transition-colors hover:text-[#141519] hover:decoration-[#141519]"
              >
                YouTube Terms of Service
              </a>{" "}
              and Google&apos;s{" "}
              <a
                href="https://policies.google.com/privacy"
                target="_blank"
                rel="noreferrer"
                className="underline decoration-[#141519]/20 underline-offset-2 transition-colors hover:text-[#141519] hover:decoration-[#141519]"
              >
                Privacy Policy
              </a>
              .
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
