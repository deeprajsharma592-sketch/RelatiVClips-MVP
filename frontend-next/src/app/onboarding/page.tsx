"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  Sparkles,
  ArrowRight,
  Check,
  Mic,
  Gamepad2,
  Tv,
  GraduationCap,
  Layers,
  Share2,
  Zap,
  Play,
  Film,
  Video,
} from "lucide-react";
import Link from "next/link";
import { YoutubeIcon, TiktokIcon, InstagramIcon } from "@/components/dashboard/SocialAccountsView";

export default function OnboardingPage() {
  const router = useRouter();

  const [step, setStep] = useState<1 | 2 | 3>(1);

  // Selections
  const [archetype, setArchetype] = useState<string>("podcast");
  const [captionStyle, setCaptionStyle] = useState<string>("kinetic");
  const [youtubeUrl, setYoutubeUrl] = useState<string>("");
  const [selectedSocials, setSelectedSocials] = useState<string[]>(["youtube", "tiktok"]);

  const ARCHETYPES = [
    {
      id: "podcast",
      title: "Podcast & Interviews",
      desc: "Turn-taking dialogue, thoughtful insights, complete narrative statements",
      icon: Mic,
      color: "from-cyan-500/15 to-blue-500/15 border-cyan-700/25 text-cyan-800",
      pill: "High Retention",
    },
    {
      id: "streamer",
      title: "Streamer & Reactions",
      desc: "Facecam reactions, high decibel spikes, laughter, chat callouts",
      icon: Tv,
      color: "from-purple-500/15 to-pink-500/15 border-purple-700/25 text-purple-800",
      pill: "Viral TikTok",
    },
    {
      id: "gaming",
      title: "Gaming Clutches",
      desc: "Rapid gameplay highlights, clutch kills, hype team comms",
      icon: Gamepad2,
      color: "from-amber-500/15 to-orange-500/15 border-amber-700/25 text-amber-800",
      pill: "Fast Paced",
    },
    {
      id: "educational",
      title: "Educational & Talks",
      desc: "How-to steps, clear explanations, visual analogies, tutorial flow",
      icon: GraduationCap,
      color: "from-emerald-500/15 to-teal-500/15 border-emerald-700/25 text-emerald-800",
      pill: "High Saves",
    },
  ];

  const CAPTION_STYLES = [
    {
      id: "kinetic",
      name: "Kinetic Punch",
      preview: "THIS CHANGED EVERYTHING",
      styleClass: "font-black uppercase text-amber-300 drop-shadow-[0_2px_10px_rgba(0,0,0,0.8)]",
      desc: "High-contrast bold font with pop animations for maximum hook",
    },
    {
      id: "editorial",
      name: "Editorial Serif",
      preview: "The quiet truth about discipline.",
      styleClass: "font-serif italic text-white drop-shadow-md",
      desc: "Sleek, sophisticated Vogue typography for founders and thinkers",
    },
    {
      id: "neon",
      name: "Cyber Neon",
      preview: "NEXT LEVEL OUTPUT",
      styleClass: "font-sans font-black bg-gradient-to-r from-pink-400 to-cyan-400 bg-clip-text text-transparent",
      desc: "Glowing gradient neon for aesthetic reels and tech shorts",
    },
    {
      id: "karaoke",
      name: "Word-by-Word",
      preview: "Watch every single word pop",
      styleClass: "font-sans font-extrabold text-cyan-300",
      desc: "Real-time subtitle highlighting synchronized to speech rhythm",
    },
  ];

  const handleFinish = () => {
    if (youtubeUrl.trim()) {
      router.push(`/dashboard?url=${encodeURIComponent(youtubeUrl.trim())}`);
    } else {
      router.push("/dashboard");
    }
  };

  return (
    <div className="min-h-screen bg-[#F6F3EC] text-[#141519] flex flex-col justify-between selection:bg-[#2546D8] selection:text-white">
      {/* Top Bar */}
      <header className="h-16 border-b border-[#141519]/10 bg-[#FAF8F3]/90 px-6 sm:px-12 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-400 to-purple-600 flex items-center justify-center text-black font-black text-sm">
            R
          </span>
          <span className="font-bold text-[#141519] tracking-tight">RelatiV</span>
        </Link>

        {/* Step Indicator */}
        <div className="flex items-center gap-2">
          {[1, 2, 3].map((s) => (
            <div
              key={s}
              className={`h-1.5 rounded-full transition-all duration-300 ${
                s === step
                  ? "w-8 bg-cyan-400"
                  : s < step
                  ? "w-4 bg-[#2546D8]"
                  : "w-4 bg-[#141519]/15"
              }`}
            />
          ))}
        </div>
      </header>

      {/* Main Form Center */}
      <main className="flex-1 max-w-3xl w-full mx-auto px-6 py-12 flex flex-col justify-center">
        <AnimatePresence mode="wait">
          {/* ── STEP 1: ARCHETYPE SELECTION ── */}
          {step === 1 && (
            <motion.div
              key="step-1"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="space-y-8"
            >
              <div className="space-y-2 text-center">
                <span className="text-[11px] font-bold uppercase tracking-wider text-[#0E7490] bg-[#0E7490]/10 px-3 py-1 rounded-full border border-[#0E7490]/25">
                  Step 1 of 3
                </span>
                <h1 className="text-3xl sm:text-4xl font-display font-bold text-[#141519] tracking-tight">
                  What kind of content do you make?
                </h1>
                <p className="text-sm text-[#4B5260] max-w-md mx-auto">
                  RelatiV tunes its virality scoring, reframe model, and pacing to your exact niche.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {ARCHETYPES.map((arch) => {
                  const Icon = arch.icon;
                  const isSelected = archetype === arch.id;
                  return (
                    <button
                      key={arch.id}
                      type="button"
                      onClick={() => setArchetype(arch.id)}
                      className={`p-5 rounded-2xl border text-left transition-all duration-200 relative overflow-hidden flex flex-col justify-between space-y-3 cursor-pointer ${
                        isSelected
                          ? `bg-gradient-to-br ${arch.color} shadow-lg ring-1 ring-cyan-400/50`
                          : "border-[#141519]/10 bg-white hover:bg-[#FAF8F3] hover:border-[#141519]/25 shadow-xs"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <div className="w-10 h-10 rounded-xl bg-[#F6F3EC] border border-[#141519]/10 flex items-center justify-center text-[#141519]">
                          <Icon className="w-5 h-5" />
                        </div>
                        <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-[#EDE8DD] text-[#4B5260]">
                          {arch.pill}
                        </span>
                      </div>

                      <div>
                        <h3 className="font-bold text-base text-[#141519]">{arch.title}</h3>
                        <p className="text-xs text-[#4B5260] mt-1 leading-relaxed">
                          {arch.desc}
                        </p>
                      </div>

                      {isSelected && (
                        <div className="absolute top-4 right-4 w-5 h-5 rounded-full bg-cyan-400 text-black flex items-center justify-center">
                          <Check className="w-3 h-3 stroke-[3]" />
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>

              <div className="flex justify-end pt-4">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-xs bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] transition shadow-sm cursor-pointer"
                >
                  <span>Continue to Styling</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </motion.div>
          )}

          {/* ── STEP 2: STYLING & SUBTITLES ── */}
          {step === 2 && (
            <motion.div
              key="step-2"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="space-y-8"
            >
              <div className="space-y-2 text-center">
                <span className="text-[11px] font-bold uppercase tracking-wider text-purple-400 bg-purple-500/10 px-3 py-1 rounded-full border border-purple-500/20">
                  Step 2 of 3
                </span>
                <h1 className="text-3xl sm:text-4xl font-display font-bold text-[#141519] tracking-tight">
                  Choose your signature caption style
                </h1>
                <p className="text-sm text-[#4B5260] max-w-md mx-auto">
                  Every short-form clip will automatically be stamped with high-retention animated subtitles.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {CAPTION_STYLES.map((cap) => {
                  const isSelected = captionStyle === cap.id;
                  return (
                    <button
                      key={cap.id}
                      type="button"
                      onClick={() => setCaptionStyle(cap.id)}
                      className={`p-5 rounded-2xl border text-left transition-all duration-200 relative flex flex-col justify-between space-y-4 cursor-pointer ${
                        isSelected
                          ? "border-cyan-400/60 bg-cyan-500/10 shadow-lg ring-1 ring-cyan-400/40"
                          : "border-[#141519]/10 bg-white hover:bg-[#FAF8F3] hover:border-[#141519]/25 shadow-xs"
                      }`}
                    >
                      {/* Subtitle Preview Box */}
                      <div className="h-20 rounded-xl bg-[#141519] border border-[#141519]/15 flex items-center justify-center p-3 text-center">
                        <span className={cap.styleClass}>{cap.preview}</span>
                      </div>

                      <div>
                        <h3 className="font-bold text-sm text-[#141519]">{cap.name}</h3>
                        <p className="text-xs text-[#4B5260] mt-0.5">{cap.desc}</p>
                      </div>

                      {isSelected && (
                        <div className="absolute top-4 right-4 w-5 h-5 rounded-full bg-cyan-400 text-black flex items-center justify-center">
                          <Check className="w-3 h-3 stroke-[3]" />
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center justify-between pt-4">
                <button
                  type="button"
                  onClick={() => setStep(1)}
                  className="text-xs text-[#4B5260] hover:text-[#141519] transition cursor-pointer"
                >
                  ← Back
                </button>

                <button
                  type="button"
                  onClick={() => setStep(3)}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-xs bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] transition shadow-sm cursor-pointer"
                >
                  <span>Continue to Launch</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </motion.div>
          )}

          {/* ── STEP 3: INSTANT FIRST VIDEO OR LAUNCH ── */}
          {step === 3 && (
            <motion.div
              key="step-3"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="space-y-8"
            >
              <div className="space-y-2 text-center">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[#4B5260] bg-white px-2.5 py-1 rounded-md border border-[#141519]/10">
                  Step 3 of 3
                </span>
                <h1 className="text-3xl sm:text-4xl font-display font-bold text-[#141519] tracking-tight">
                  Ready to generate your first viral clip?
                </h1>
                <p className="text-xs sm:text-sm text-[#4B5260] max-w-md mx-auto">
                  Paste a YouTube video link now to start auto-clipping, or head straight into your Creative Studio.
                </p>
              </div>

              <div className="rounded-xl border border-[#141519]/10 bg-white p-6 space-y-5 shadow-sm">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold uppercase tracking-wider text-[#4B5260]">
                    Paste YouTube Link (Optional)
                  </label>
                  <input
                    type="url"
                    value={youtubeUrl}
                    onChange={(e) => setYoutubeUrl(e.target.value)}
                    placeholder="https://www.youtube.com/watch?v=..."
                    className="w-full rounded-lg bg-[#FAF8F3] border border-[#141519]/15 px-3.5 py-2.5 text-xs text-[#141519] placeholder-[#666E7D] focus:outline-none focus:border-[#2546D8]"
                  />
                </div>

                <div className="space-y-2">
                  <label className="text-xs font-semibold uppercase tracking-wider text-[#4B5260]">
                    Connect Channels
                  </label>
                  <div className="grid grid-cols-3 gap-2.5">
                    <div className="p-2.5 rounded-lg border border-[#141519]/10 bg-[#FAF8F3] flex items-center gap-2 text-xs text-[#141519]">
                      <div className="w-5 h-5 rounded bg-red-600 flex items-center justify-center text-white shrink-0">
                        <YoutubeIcon className="w-3 h-3" />
                      </div>
                      <span className="font-medium text-xs truncate">YouTube</span>
                    </div>

                    <div className="p-2.5 rounded-lg border border-[#141519]/10 bg-[#FAF8F3] flex items-center gap-2 text-xs text-[#141519]">
                      <div className="w-5 h-5 rounded bg-zinc-900 border border-white/20 flex items-center justify-center text-white shrink-0">
                        <TiktokIcon className="w-3 h-3" />
                      </div>
                      <span className="font-medium text-xs truncate">TikTok</span>
                    </div>

                    <div className="p-2.5 rounded-lg border border-[#141519]/10 bg-[#FAF8F3] flex items-center gap-2 text-xs text-[#141519]">
                      <div className="w-5 h-5 rounded bg-zinc-800 border border-white/20 flex items-center justify-center text-white shrink-0">
                        <InstagramIcon className="w-3 h-3" />
                      </div>
                      <span className="font-medium text-xs truncate">Instagram</span>
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={handleFinish}
                  className="w-full py-2.5 px-4 rounded-lg font-bold text-xs bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] transition shadow-sm cursor-pointer flex items-center justify-center gap-1.5"
                >
                  <Sparkles className="w-3.5 h-3.5 text-black" />
                  <span>
                    {youtubeUrl.trim()
                      ? "Start AI Processing & Open Studio"
                      : "Launch Studio Dashboard"}
                  </span>
                </button>
              </div>

              <div className="flex items-center justify-between pt-2">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="text-xs text-[#4B5260] hover:text-[#141519] transition cursor-pointer"
                >
                  ← Back
                </button>

                <button
                  type="button"
                  onClick={() => router.push("/dashboard")}
                  className="text-xs text-[#4B5260] hover:text-[#141519] underline transition cursor-pointer"
                >
                  Skip to Dashboard
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </main>

      {/* Footer */}
      <footer className="h-14 border-t border-[#141519]/10 px-6 sm:px-12 flex items-center justify-between text-xs text-[#666E7D]">
        <span>© 2026 RelatiV Clips MVP</span>
        <span>Obsidian Taste Edition</span>
      </footer>
    </div>
  );
}
