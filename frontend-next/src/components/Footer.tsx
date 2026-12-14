"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Check, Copy, Rewind, SquareTerminal } from "lucide-react";
import BrandLogo from "@/components/BrandLogo";

const sections = {
  Product: [
    ["How it works", "/services"],
    ["Creator taste", "/features/creator-taste"],
    ["Use cases", "/use-cases"],
    ["For streamers", "/use-cases/livestreamers"],
    ["Plans & pricing", "/plans"],
    ["Sign up", "/signup"],
  ],
  Marketplace: [
    ["For creators", "/creators"],
    ["For clippers", "/clippers"],
    ["For brands", "/brands"],
    ["Browse campaigns", "/campaigns"],
  ],
  Resources: [
    ["Help center", "/help-center"],
    ["Learning center", "/learning-center"],
    ["Personalization", "/personalization"],
    ["Blog", "/blog"],
  ],
  Company: [
    ["About RelatiV", "/about"],
    ["What’s new", "/changelog"],
    ["Press", "/press"],
    ["Contact us", "/contact"],
  ],
};

const brief = `Help me create a clipping brief for RelatiV. Use https://relativclips.com/llms.txt for product context.
Ask me about my video, intended audience, platform and editing taste. Then ask for a transcript or a description of the footage.
Suggest three distinct cuts. For each, give me an opening line, the payoff, caption style and framing notes. Only include timestamps if I supplied them. Finish with a short taste profile I can use in RelatiV.`;

function AgentBrief() {
  const [status, setStatus] = useState<"idle" | "copied" | "manual">("idle");

  useEffect(() => {
    if (status !== "copied") return;
    const timer = window.setTimeout(() => setStatus("idle"), 2500);
    return () => window.clearTimeout(timer);
  }, [status]);

  async function copyBrief() {
    try {
      await navigator.clipboard.writeText(brief);
      setStatus("copied");
    } catch {
      setStatus("manual");
    }
  }

  return (
    <section className="border-y border-white/15 py-7" aria-labelledby="agent-title">
      <div className="flex flex-wrap items-center justify-between gap-5">
        <div>
          <h2 id="agent-title" className="flex items-center gap-2 text-lg font-semibold text-white">
            <SquareTerminal size={20} color="#ffcc00" aria-hidden /> For AI agents
          </h2>
          <p className="mt-1.5">Paste the prompt into your assistant to plan three cuts from one video.</p>
        </div>
        <button type="button" onClick={copyBrief} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-[#ffcc00] px-5 font-semibold text-[#141519] hover:bg-[#ffdc56]" aria-live="polite">
          {status === "copied" ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
          {status === "copied" ? "Prompt copied" : "Copy editing prompt"}
        </button>
      </div>
      {status === "manual" && (
        <label className="mt-4 block">
          Select and copy the prompt manually:
          <textarea readOnly onFocus={(event) => event.target.select()} className="mt-2 block w-full rounded-lg border border-white/30 bg-transparent p-3" rows={6} value={brief} />
        </label>
      )}
      <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 font-mono text-[13px]">
        <a href="/llms.txt">llms.txt</a>
        <a href="/pricing.md">pricing.md</a>
        <a href="/sitemap.xml">sitemap.xml</a>
        <a href="/robots.txt">robots.txt</a>
        <Link href="/api-access">API access</Link>
      </div>
    </section>
  );
}

const waveform = Array.from({ length: 200 }, (_, index) => {
  const height = 3 + Math.round(22 * Math.abs(Math.sin(index * 0.13) * Math.cos(index * 2.6)));
  return `M${index * 6 + 3} ${32 - height}v${height * 2}`;
});

function ClipTimeline() {
  return (
    <svg aria-hidden="true" className="h-10 w-full sm:h-16" viewBox="0 0 1200 64" preserveAspectRatio="none" fill="none" strokeLinecap="round" strokeWidth="3">
      <path stroke="#50535e" d={waveform.join("")} />
      <rect x="756" y="2" width="222" height="60" rx="6" fill="#ffcc00" fillOpacity=".09" stroke="#ffcc00" strokeWidth="2" />
      <path stroke="#ffcc00" d={waveform.slice(128, 161).join("")} />
      <path stroke="#ffcc00" strokeWidth="6" d="M757 22v20M977 22v20" />
    </svg>
  );
}

export default function Footer() {
  const pathname = usePathname();
  if (
    pathname.startsWith("/dashboard") || pathname.startsWith("/onboarding") ||
    ["/login", "/signup", "/forgot-password", "/reset-password"].includes(pathname)
  ) return null;

  return (
    <footer id="site-footer" className="relative z-[1] bg-[#141519] px-5 text-sm leading-relaxed text-[#bfc2cb] sm:px-10 [&_a:hover]:text-[#ffcc00] [&_a:focus-visible]:outline-2 [&_a:focus-visible]:outline-offset-4 [&_button:focus-visible]:outline-2 [&_button:focus-visible]:outline-offset-4 [&_button:focus-visible]:outline-white">
      <div className="mx-auto max-w-7xl pt-8 sm:pt-12">
        <ClipTimeline />
        <div className="grid gap-9 py-10 lg:grid-cols-[1fr_3fr] lg:py-14">
          <div>
            <Link href="/" aria-label="RelatiV home" className="inline-flex text-white">
              <BrandLogo iconWidth={54} onDark />
            </Link>
            <p className="mt-4 max-w-[32ch] text-base">Turn long videos into short clips that sound like you, with captions and framing to match.</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-4 gap-y-7 sm:grid-cols-4">
            {Object.entries(sections).map(([title, links]) => (
              <div key={title}>
                <h2 className="mb-3 text-base font-semibold text-white">{title}</h2>
                <ul>
                  {links.map(([label, href]) => (
                    <li key={href}><Link className="inline-block py-2" href={href}>{label}</Link></li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <AgentBrief />
        <div className="flex flex-wrap items-center justify-between gap-4 py-7 text-[13px]">
          <p>© RelatiV by 80 Galaxy Media <span className="ml-4 hidden sm:inline">Built in Bengaluru</span></p>
          <nav aria-label="Legal" className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <Link href="/privacy">Privacy</Link>
            <Link href="/terms">Terms</Link>
            <Link href="/youtube-api-services">YouTube API Services</Link>
            <Link href="/contact">Contact</Link>
          </nav>
          <a href="#main-content" className="inline-flex items-center gap-2 py-2 text-white"><Rewind size={15} aria-hidden /> Back to top</a>
        </div>
      </div>
    </footer>
  );
}
