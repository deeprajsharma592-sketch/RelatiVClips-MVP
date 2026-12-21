"use client";


import { useState, useRef, useEffect, type CSSProperties, type DragEvent, type FormEvent } from "react";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { Link2 } from "lucide-react";
import { getActiveProcessingTasks, submitLocalVideo, uploadVideoFile } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import BestForCreators from "./BestForCreators";
import ShatterPhrase from "./ShatterPhrase";
import { animateHeroThumbnails } from "./hero-thumbnail-transfers";
import { ChristmasSaleLink } from "./pricing/ChristmasReward";
import styles from "./HeroStudio.module.css";

const WHEEL_PHOTOS = [
  "tinted-glasses", "neon-profile", "gold-visor", "red-coat", "lime-blazer",
  "orange-visor", "chunky-knit", "purple-hoodie", "platinum-blonde", "orange-ring",
];

const HERO_PHRASES = ["personalized short clips", "clips shaped by your taste", "ready for every platform", "make every moment count"];

export default function HeroStudio() {
  const router = useRouter();
  const { user } = useAuth();
  const [url, setUrl] = useState("");
  const [pending, setPending] = useState<"upload" | "link" | null>(null);
  const [activeJobOwner, setActiveJobOwner] = useState<string | null>(null);
  const hasActiveBackendJob = !!user && activeJobOwner === user.id;

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    const sync = async () => {
      const res = await getActiveProcessingTasks();
      if (!cancelled) setActiveJobOwner(res.active ? user.id : null);
    };
    void sync();
    window.addEventListener("focus", sync);
    return () => {
      cancelled = true;
      window.removeEventListener("focus", sync);
    };
  }, [user]);
  const submitting = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const heroRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (heroRef.current) return animateHeroThumbnails(heroRef.current, styles.flyingPhoto);
  }, []);

  const startJob = async (source: string | File) => {
    if (submitting.current) return;
    if (typeof source === "string" || !user) {
      const dest = typeof source === "string"
        ? `/dashboard?${new URLSearchParams({ draftUrl: source })}`
        : "/dashboard";
      if (user) setPending("link");
      router.push(user ? dest : `/login?${new URLSearchParams({ next: dest })}`);
      return;
    }
    submitting.current = true;
    setPending("upload");
    setError(null);
    try {
      const uploaded = await uploadVideoFile(source);
      const job = await submitLocalVideo(uploaded.filePath, uploaded.fileName);
      if (!job.taskId) throw new Error("The processing service did not return a clip job.");
      router.push(`/process?${new URLSearchParams({ taskId: job.taskId })}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start processing. Try again.");
      submitting.current = false;
      setPending(null);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const source = url.trim();
    if (!source) {
      setError("Paste a YouTube link or upload a video to get started.");
      return;
    }
    void startJob(source);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (pending !== null) return;
    const file = event.dataTransfer.files[0];
    if (file) {
      if (file.type && !file.type.startsWith("video/")) {
        setError("Choose a video file to upload.");
        return;
      }
      void startJob(file);
      return;
    }
    const link = event.dataTransfer.getData("text/uri-list").split("\n").find((line) => line.trim() && !line.startsWith("#"));
    const text = (link || event.dataTransfer.getData("text/plain")).trim();
    if (text) {
      setError(null);
      setUrl(text);
    }
  };

  return (
    <>
      {/* HERO MESSAGE — use this name when referring to the homepage headline and supporting copy. */}
      <section
        ref={heroRef}
        id="homepage-hero"
        data-section-name="hero-message"
        aria-label="Hero message"
        className={`relative flex min-h-[38rem] w-full items-center justify-center overflow-hidden px-6 py-20 text-[#141519] sm:px-8 md:min-h-[calc(100svh-4rem)] md:py-20`}
      >
        <div className={styles.wheel} aria-hidden="true">
          {WHEEL_PHOTOS.map((photo, index) => (
            <Image
              key={photo}
              src={`/hero-wheel/${photo}-4x5.jpg`}
              alt=""
              width={160}
              height={200}
              loading="eager"
              unoptimized
              className={styles.photo}
              data-orbit-thumbnail
              style={{
                "--start-angle": `${-112 + index * 360 / WHEEL_PHOTOS.length}deg`,
                "--entry-delay": `${index * 62}ms`,
              } as CSSProperties}
            />
          ))}
        </div>
        <div className={styles.thumbnailLayer} data-thumbnail-layer aria-hidden="true" />
        <div className="pointer-events-none relative z-[1] mx-auto flex w-full max-w-[1500px] flex-col items-center text-center">
          <div className={`${styles.entryCopy} pointer-events-auto flex w-full flex-col items-center cursor-default`}>
            <ChristmasSaleLink />
            <h1 className="w-full max-w-[1200px] text-[clamp(2rem,6.8vw,7rem)] font-sans font-medium leading-[1.04] tracking-[-0.045em] text-[#141519] sm:leading-[0.98] sm:tracking-[-0.05em] lg:text-[clamp(3.75rem,5.8vw,5.25rem)]">
              Turn{" "}
              <span className={styles.headlineEnd}>
                <span className={styles.featuredSlot} data-thumbnail-slot="opening" aria-hidden="true" />
                any
              </span>{" "}
              footage{" "}
              <span className={styles.headlineEnd}>
                <span className={styles.featuredSlot} data-thumbnail-slot="headline" aria-hidden="true" />
                into
              </span>
              <span className="mt-3.5 flex w-full items-center text-[clamp(1.5rem,5.002vw,5.125rem)] font-medium tracking-[-0.035em] text-[#2546D8] sm:mt-5 lg:mt-4 lg:text-[clamp(2.75rem,4.25vw,3.875rem)]">
                <ShatterPhrase
                  phrases={HERO_PHRASES}
                  thumbnailSlot={<span className={`${styles.featuredSlot} ${styles.shatterSlot}`} data-thumbnail-slot="shatter" aria-hidden="true" />}
                />
              </span>
            </h1>
            <p className="mt-6 text-[clamp(1.375rem,4vw,3.875rem)] font-sans font-semibold leading-none tracking-[-0.04em] text-[#141519] sm:mt-7 lg:mt-6 lg:text-[clamp(2.25rem,3.2vw,2.875rem)]">Your taste{" "}
              <span className={styles.headlineEnd}>
                <span className={styles.featuredSlot} data-thumbnail-slot="speed" aria-hidden="true" />
                comes first
              </span>
            </p>
            <p className="mt-5 max-w-[22rem] text-[13px] leading-relaxed text-[#4B5260] sm:mt-6 sm:max-w-2xl sm:text-base lg:mt-5 lg:max-w-lg lg:text-sm">
              Paste a YouTube link or upload a video. Tell RelatiV who you’re making clips for. Our AI clip maker picks moments for that audience, adds captions and frames each cut for a phone.
            </p>
          </div>
          <div className="mt-9 w-full max-w-[64rem] pointer-events-auto md:mt-12 lg:mt-10 lg:max-w-[52rem]">
            <p className="mb-4 flex flex-wrap items-center justify-center gap-x-2 gap-y-1.5 text-center text-xs font-medium text-[#3f4652] sm:mb-3 sm:text-[13px]">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-600/10 px-2.5 py-1 font-mono text-[10px] font-bold uppercase tracking-wider text-emerald-800">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
                2 clips free
              </span>
              <span>on signup · no card required · videos up to 60 min</span>
            </p>
            <form
              onSubmit={handleSubmit}
              aria-label="Create clips"
              aria-busy={pending !== null}
              className="flex flex-wrap items-center justify-center gap-x-3 gap-y-2.5 sm:flex-nowrap sm:gap-y-3"
            >
              <div
                onDragOver={(event) => event.preventDefault()}
                onDrop={handleDrop}
                className="flex min-h-12 w-full min-w-0 items-center gap-2.5 rounded-full bg-white py-1 pl-4 pr-1 text-left text-[#141519] ring-1 ring-inset ring-black/12 shadow-[0_12px_32px_rgba(20,21,25,0.08)] focus-within:ring-2 focus-within:ring-[#2546D8] sm:min-h-14 sm:w-auto sm:flex-1 sm:gap-3 sm:py-1.5 sm:pl-5 sm:pr-1.5"
              >
                <Link2 className="size-5 shrink-0 text-[#525A69]" aria-hidden="true" />
                <input
                  type="text"
                  id="clip-source"
                  inputMode="url"
                  aria-label="YouTube video link"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="Paste a YouTube link"
                  className="min-w-0 flex-1 scroll-mt-[45svh] border-0 bg-transparent py-2 text-sm text-[#141519] placeholder:text-[#666E7D] focus:outline-none sm:text-base"
                />
                <button
                  type="submit"
                  disabled={pending !== null || hasActiveBackendJob}
                  className="inline-flex min-h-11 shrink-0 items-center justify-center whitespace-nowrap rounded-full bg-[#141519] px-4 text-sm font-semibold text-[#FAF8F3] transition hover:bg-[#272A33] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] disabled:cursor-not-allowed disabled:opacity-60 sm:px-7"
                >
                  {pending === "link" ? "Starting…" : hasActiveBackendJob ? "Processing..." : "Get clips"}
                </button>
              </div>

              <span className="text-sm text-[#596273]" aria-hidden="true">or</span>
              <input
                ref={fileInputRef}
                type="file"
                accept="video/*"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) void startJob(file);
                }}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={pending !== null}
                className="inline-flex min-h-11 shrink-0 items-center justify-center whitespace-nowrap rounded-full bg-[#EDE8DD] px-5 text-[13px] font-semibold text-[#141519] ring-1 ring-inset ring-black/12 transition hover:bg-[#E4DEC9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] disabled:cursor-wait sm:min-h-14 sm:px-7 sm:text-sm"
              >
                {pending === "upload" ? "Uploading…" : "Upload"}
              </button>
            </form>
            {error && <p role="alert" className="mt-3 text-sm font-medium text-rose-700">{error}</p>}
          </div>
          <BestForCreators />
        </div>
      </section>
    </>
  );
}
