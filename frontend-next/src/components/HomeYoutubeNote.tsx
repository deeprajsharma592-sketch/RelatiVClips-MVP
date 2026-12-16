import Link from "next/link";
import { ArrowUpRight, ShieldCheck } from "lucide-react";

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
      <div className="mx-auto w-full max-w-[1180px] px-5 py-16 sm:px-8 sm:py-20 lg:py-24">
        <div className="grid gap-8 border-t border-[#141519]/[0.12] pt-10 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-16 lg:pt-12">
          <div>
            <p className="flex items-center gap-3 font-mono text-[10px] font-medium uppercase tracking-[0.18em] text-[#2546D8]">
              <span aria-hidden="true" className="h-px w-8 bg-[#2546D8]" />
              YouTube access / 01
            </p>
            <h2
              id="youtube-access-title"
              className="mt-4 text-balance text-[clamp(1.6rem,2.6vw,2.2rem)] font-semibold leading-[1.08] tracking-[-0.04em] text-[#141519]"
            >
              YouTube access stays inside RelatiV.
            </h2>
            <p className="mt-4 max-w-md text-sm leading-relaxed text-[#4B5260]">
              Connecting a channel lets RelatiV show it to you, read its
              analytics, and upload a clip you reviewed. It does not let anyone
              else reach your channel.
            </p>
          </div>

          <div className="space-y-5 text-sm leading-relaxed text-[#3D4351]">
            <div className="flex gap-3">
              <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-[#2546D8]" />
              <p>
                <strong className="font-semibold text-[#141519]">
                  Uploads happen only after you confirm them.
                </strong>{" "}
                You preview the clip, edit the title and description, pick the
                visibility, and press a confirm button that names the channel.
                That confirmation covers that one clip, expires in ten minutes,
                and can be used once.
              </p>
            </div>
            <div className="flex gap-3">
              <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-[#2546D8]" />
              <p>
                <strong className="font-semibold text-[#141519]">
                  There is no automatic posting.
                </strong>{" "}
                RelatiV does not upload, publish, comment, or reply on YouTube
                automatically or on a schedule, and there is no YouTube auto-post
                setting.
              </p>
            </div>
            <div className="flex gap-3">
              <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-[#2546D8]" />
              <p>
                <strong className="font-semibold text-[#141519]">
                  No API or agent connector.
                </strong>{" "}
                RelatiV does not offer an API, MCP server, or AI-agent connector
                that gives third parties access to your YouTube data or account.
                Our clip-generation API accepts a video URL or file and returns
                clips; it has no YouTube account, token, analytics, or publishing
                access.
              </p>
            </div>
            <p className="text-xs leading-relaxed text-[#666E7D]">
              You can revoke access any time at{" "}
              <a
                href="https://myaccount.google.com/permissions"
                target="_blank"
                rel="noreferrer"
                className="font-medium text-[#2546D8] underline decoration-[#2546D8]/30 underline-offset-2 hover:decoration-[#2546D8]"
              >
                myaccount.google.com/permissions
              </a>{" "}
              or disconnect the channel in RelatiV. Read our{" "}
              <Link
                href="/youtube-api-services"
                className="inline-flex items-center gap-1 font-medium text-[#2546D8] underline decoration-[#2546D8]/30 underline-offset-2 hover:decoration-[#2546D8]"
              >
                YouTube API Services disclosure <ArrowUpRight className="size-3" />
              </Link>
              , the{" "}
              <a
                href="https://www.youtube.com/t/terms"
                target="_blank"
                rel="noreferrer"
                className="underline decoration-[#141519]/20 underline-offset-2 hover:decoration-[#141519]"
              >
                YouTube Terms of Service
              </a>
              , and Google&apos;s{" "}
              <a
                href="https://policies.google.com/privacy"
                target="_blank"
                rel="noreferrer"
                className="underline decoration-[#141519]/20 underline-offset-2 hover:decoration-[#141519]"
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
