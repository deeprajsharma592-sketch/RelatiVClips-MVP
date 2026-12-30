"use client";

import { useState, useCallback, useEffect, Suspense } from "react";
import Link from "next/link";
import Image from "next/image";
import { useSearchParams } from "next/navigation";
import { motion, AnimatePresence, MotionConfig } from "framer-motion";
import { Eye, EyeOff, AlertCircle, Loader2, Pause, Play } from "lucide-react";
import { login, signInWithGoogle } from "@/lib/auth";
import { authPageHref, safeAuthDestination } from "@/lib/auth-destination";
import ReferralField from "@/components/ReferralField";
import LoginVideoMontage from "./LoginVideoMontage";
import styles from "./login.module.css";

function LoginForm() {
  const search = useSearchParams();
  const nextPath = safeAuthDestination(search.get("next"));
  const signupHref = authPageHref("/signup", nextPath === "/account" ? null : nextPath);

  const [email, setEmail] = useState(() => search.get("email") || "");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [socialLoading, setSocialLoading] = useState<string | null>(null);
  const [backendOffline, setBackendOffline] = useState(false);
  const [error, setError] = useState<string | null>(() =>
    search.get("auth_error") === "confirmation" || search.get("auth_error") === "configuration"
      ? "We couldn’t finish signing you in. Please try again."
      : null
  );
  const [reducedMotion, setReducedMotion] = useState(true);
  const [userPaused, setUserPaused] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReducedMotion(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  const emailValid = email ? /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) : null;

  const handleGoogleSignIn = async () => {
    setSocialLoading("google");
    setError(null);

    try {
      await signInWithGoogle(nextPath || "/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Google sign-in is unavailable right now.");
      setSocialLoading(null);
    }
  };

  const onSubmit = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (submitting) return;
      if (!emailValid) {
        setError("Please enter a valid email address.");
        return;
      }
      if (password.length < 6) {
        setError("Password must be at least 6 characters.");
        return;
      }
      setSubmitting(true);
      setError(null);
      try {
        await login({ email: email.trim().toLowerCase(), password });
        // A full navigation makes the freshly-created Supabase session
        // immediately available to the dashboard's server/client guards.
        window.location.assign(nextPath || "/dashboard");
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Invalid email or password.";
        if (msg.includes("502") || msg.includes("503") || msg.includes("504") || msg.toLowerCase().includes("fetch")) {
          setBackendOffline(true);
          setError("RelatiV's account service is temporarily unavailable. Please try again shortly.");
        } else if (msg.toLowerCase().includes("401") || msg.toLowerCase().includes("invalid")) {
          setError("Invalid email or password. Try again, or reset below.");
        } else if (msg.toLowerCase().includes("locked")) {
          setError("Account locked after too many attempts. Try again in 15 minutes.");
        } else {
          setError(msg);
        }
      } finally {
        setSubmitting(false);
      }
    },
    [email, password, emailValid, submitting, nextPath]
  );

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

              <h1 className={styles.heading}>Welcome back</h1>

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
                {error && (
                  <motion.div
                    initial={{ opacity: 0, y: -6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6 }}
                    className="mb-3.5 p-3 rounded-xl border border-red-400/30 bg-red-950/45 text-xs text-red-100 flex items-start gap-2.5"
                    role="alert"
                  >
                    <AlertCircle className="w-4 h-4 text-red-300 shrink-0 mt-0.5" aria-hidden="true" />
                    <div className="flex-1">
                      <p>{error}</p>
                      {backendOffline && (
                        <p className="mt-1 text-red-200/75">
                          Account services are currently reconnecting. Your saved projects remain safe.
                        </p>
                      )}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              {/* Email & Password Form */}
              <form onSubmit={onSubmit} noValidate className={styles.formFields}>
                <div>
                  <label htmlFor="login-email" className="sr-only">
                    Email address
                  </label>
                  <input
                    id="login-email"
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="Enter email address"
                    disabled={submitting}
                    className={styles.input}
                  />
                </div>

                <div>
                  <div className={styles.fieldMetaRow}>
                    <label htmlFor="login-password" className={styles.fieldLabel}>
                      Password
                    </label>
                    <Link href="/forgot-password" className={styles.forgotLink}>
                      Forgot password?
                    </Link>
                  </div>
                  <div className="relative">
                    <input
                      id="login-password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="current-password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter password"
                      disabled={submitting}
                      className={`${styles.input} ${styles.inputPassword}`}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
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

                <button
                  type="submit"
                  disabled={submitting || socialLoading !== null}
                  className={styles.submitBtn}
                >
                  {submitting ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin text-[#141414]" aria-hidden="true" />
                      <span>Signing in...</span>
                    </>
                  ) : (
                    <span>Sign in</span>
                  )}
                </button>
              </form>

              <p className={styles.legalNote}>
                By continuing, you agree to RelatiV&apos;s{" "}
                <Link href="/terms">Terms of Service</Link> and{" "}
                <Link href="/privacy">Privacy Policy</Link>.
              </p>

              <div className={styles.referralWrap}>
                <ReferralField />
              </div>

              <div className={styles.switchRow}>
                Don&apos;t have an account?{" "}
                <Link href={signupHref} className={styles.switchLink}>
                  Create one
                </Link>
              </div>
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

export default function LoginPage() {
  return (
    <Suspense fallback={<div data-auth-shell className="min-h-[100svh] bg-[#181818]" />}>
      <LoginForm />
    </Suspense>
  );
}
