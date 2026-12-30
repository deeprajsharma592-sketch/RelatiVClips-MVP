"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { useRouter, useSearchParams } from "next/navigation";
import { motion, AnimatePresence, MotionConfig } from "framer-motion";
import {
  Loader2,
  CheckCircle2,
  Eye,
  EyeOff,
  AlertCircle,
  Pause,
  Play,
} from "lucide-react";
import { signup, signInWithGoogle } from "@/lib/auth";
import { authPageHref, safeAuthDestination } from "@/lib/auth-destination";
import ReferralField from "@/components/ReferralField";
import LoginVideoMontage from "../login/LoginVideoMontage";
import styles from "../login/login.module.css";

function SignupForm() {
  const router = useRouter();
  const search = useSearchParams();
  const nextPath = safeAuthDestination(search.get("next"));
  const destination = nextPath || "/dashboard";
  const loginHref = authPageHref("/login", nextPath);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [socialLoading, setSocialLoading] = useState<string | null>(null);
  const [backendOffline, setBackendOffline] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(true);
  const [userPaused, setUserPaused] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReducedMotion(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  const handleGoogleSignIn = async () => {
    setSocialLoading("google");
    setSubmitError(null);

    try {
      await signInWithGoogle(destination);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Google sign-up is unavailable right now.");
      setSocialLoading(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !email.trim() || !password) return;
    if (password.length < 8) {
      setSubmitError("Password must be at least 8 characters long.");
      return;
    }
    if (!acceptedTerms) {
      setSubmitError("Please accept the Terms of Service and Privacy Policy to continue.");
      return;
    }

    setSubmitting(true);
    setSubmitError(null);
    setBackendOffline(false);

    try {
      const result = await signup({
        name: name.trim(),
        email: email.trim().toLowerCase(),
        password,
        role: "creator",
        accept_tos: acceptedTerms,
        redirectTo: destination,
      });

      setSuccess(true);
      setNeedsVerification(Boolean(result.needsEmailVerification));
      if (!result.needsEmailVerification) {
        setTimeout(() => router.push(destination), 1000);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "";
      if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
        setBackendOffline(true);
        setSubmitError("RelatiV could not connect to account services. Please retry in a moment.");
      } else {
        setSubmitError(msg || "Sign up could not be completed. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <MotionConfig reducedMotion="user">
      <div
        data-auth-shell
        className={`dark ${styles.splitShell} selection:bg-white/20 selection:text-white`}
      >
        {/* Left Opaque Charcoal Auth Panel */}
        <section className={styles.formPane}>
          <div className={styles.formCenter}>
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.36, ease: [0.16, 1, 0.3, 1] }}
              className={styles.formStack}
            >
              <div className="flex justify-center">
                <Link href="/" className={styles.brandLockup} aria-label="RelatiV home">
                  <Image
                    src="/editor-buddy/agent.png"
                    alt=""
                    width={1205}
                    height={1305}
                    unoptimized
                    className={styles.brandLogoImg}
                  />
                  <span className={styles.brandWordmark}>RelatiV</span>
                </Link>
              </div>

              {success ? (
                <motion.div
                  initial={{ scale: 0.96, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  className={styles.successBox}
                >
                  <div className="w-14 h-14 rounded-2xl bg-emerald-500/15 text-emerald-400 flex items-center justify-center mx-auto border border-emerald-500/30 mb-4">
                    <CheckCircle2 className="w-7 h-7" aria-hidden="true" />
                  </div>
                  <h1 className="text-2xl font-semibold text-white font-display tracking-tight mb-2">
                    {needsVerification ? "Check your email" : "Your account is ready"}
                  </h1>
                  <p className="text-sm text-[#a6a6ae] leading-relaxed mb-5">
                    {needsVerification
                      ? `We sent a confirmation link to ${email}. Verify your address to complete your registration.`
                      : "Opening your creator studio..."}
                  </p>
                  {needsVerification && (
                    <Link href={loginHref} className={styles.submitBtn}>
                      Proceed to Sign in
                    </Link>
                  )}
                </motion.div>
              ) : (
                <>
                  <h1 className={styles.heading}>Create your account</h1>

                  {/* Google OAuth Button */}
                  <button
                    type="button"
                    onClick={handleGoogleSignIn}
                    disabled={socialLoading !== null || submitting}
                    className={styles.googleBtn}
                  >
                    {socialLoading === "google" ? (
                      <Loader2 className="w-4 h-4 animate-spin text-[#b4b4bb]" aria-hidden="true" />
                    ) : (
                      <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                        <path
                          fill="#4285F4"
                          d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                        />
                        <path
                          fill="#34A853"
                          d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                        />
                        <path
                          fill="#FBBC05"
                          d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                        />
                        <path
                          fill="#EA4335"
                          d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                        />
                      </svg>
                    )}
                    <span>Continue with Google</span>
                  </button>

                  <div className={styles.divider} aria-hidden="true">
                    <span className={styles.dividerLine} />
                    <span>or</span>
                    <span className={styles.dividerLine} />
                  </div>

                  {/* Error Notification */}
                  <AnimatePresence>
                    {submitError && (
                      <motion.div
                        initial={{ opacity: 0, y: -6 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -6 }}
                        className="mb-3.5 p-3 rounded-xl border border-red-400/30 bg-red-950/45 text-xs text-red-100 flex items-start gap-2.5"
                        role="alert"
                      >
                        <AlertCircle className="w-4 h-4 text-red-300 shrink-0 mt-0.5" aria-hidden="true" />
                        <div className="flex-1">
                          <p>{submitError}</p>
                          {backendOffline && (
                            <p className="mt-1 text-red-200/75">
                              Account services are reconnecting. Please retry in a moment.
                            </p>
                          )}
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  {/* Registration Form */}
                  <form onSubmit={handleSubmit} noValidate className={styles.formFields}>
                    <div>
                      <label htmlFor="signup-name" className="sr-only">
                        Full name
                      </label>
                      <input
                        id="signup-name"
                        type="text"
                        required
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="Full name"
                        disabled={submitting}
                        autoComplete="name"
                        className={styles.input}
                      />
                    </div>

                    <div>
                      <label htmlFor="signup-email" className="sr-only">
                        Email address
                      </label>
                      <input
                        id="signup-email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="Enter email address"
                        disabled={submitting}
                        autoComplete="email"
                        className={styles.input}
                      />
                    </div>

                    <div>
                      <div className={styles.fieldMetaRow}>
                        <label htmlFor="signup-password" className={styles.fieldLabel}>
                          Password
                        </label>
                        <span className="text-[11.5px] text-[#7d7d84]">Min 8 characters</span>
                      </div>
                      <div className="relative">
                        <input
                          id="signup-password"
                          type={showPassword ? "text" : "password"}
                          required
                          minLength={8}
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          placeholder="Create password"
                          disabled={submitting}
                          autoComplete="new-password"
                          className={`${styles.input} ${styles.inputPassword}`}
                        />
                        <button
                          type="button"
                          onClick={() => setShowPassword(!showPassword)}
                          aria-label={showPassword ? "Hide password" : "Show password"}
                          className="absolute right-3 top-1/2 -translate-y-1/2 p-1 rounded-md text-[#8f8f97] hover:text-white transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-white"
                        >
                          {showPassword ? (
                            <EyeOff className="w-4 h-4" aria-hidden="true" />
                          ) : (
                            <Eye className="w-4 h-4" aria-hidden="true" />
                          )}
                        </button>
                      </div>
                    </div>

                    <label className={styles.termsCheck}>
                      <input
                        type="checkbox"
                        required
                        checked={acceptedTerms}
                        onChange={(e) => setAcceptedTerms(e.target.checked)}
                      />
                      <span>
                        I agree to RelatiV&apos;s{" "}
                        <Link href="/terms">Terms of Service</Link> and{" "}
                        <Link href="/privacy">Privacy Policy</Link>.
                      </span>
                    </label>

                    <button
                      type="submit"
                      disabled={submitting || socialLoading !== null}
                      className={styles.submitBtn}
                    >
                      {submitting ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin text-[#141414]" aria-hidden="true" />
                          <span>Creating account...</span>
                        </>
                      ) : (
                        <span>Create account</span>
                      )}
                    </button>
                  </form>

                  <div className={styles.referralWrap}>
                    <ReferralField />
                  </div>

                  <div className={styles.switchRow}>
                    Already have an account?{" "}
                    <Link href={loginHref} className={styles.switchLink}>
                      Sign in
                    </Link>
                  </div>
                </>
              )}
            </motion.div>
          </div>

          <footer className={styles.leftFooter}>
            <span>© RelatiV</span>
          </footer>
        </section>

        {/* Right Diagonal Streaming R2 Video Wall */}
        <aside className={styles.showcasePane} aria-label="Creator clip reel preview">
          <LoginVideoMontage reducedMotion={reducedMotion} userPaused={userPaused} />
          {!reducedMotion && (
            <button
              type="button"
              onClick={() => setUserPaused((v) => !v)}
              aria-pressed={userPaused}
              aria-label={userPaused ? "Play background videos" : "Pause background videos"}
              className={styles.motionToggle}
            >
              {userPaused ? (
                <>
                  <Play className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Play</span>
                </>
              ) : (
                <>
                  <Pause className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Pause</span>
                </>
              )}
            </button>
          )}
        </aside>
      </div>
    </MotionConfig>
  );
}

export default function SignupPage() {
  return (
    <Suspense fallback={<div data-auth-shell className="min-h-[100svh] bg-[#181818]" />}>
      <SignupForm />
    </Suspense>
  );
}
