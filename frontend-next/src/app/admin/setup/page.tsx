"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowUpRight, CheckCircle2, Fingerprint, LockKeyhole, ShieldCheck } from "lucide-react";
import { signup } from "@/lib/auth";
import { useAuth } from "@/lib/AuthContext";
import styles from "../admin.module.css";

export default function AdminSetupPage() {
  const { user } = useAuth();
  const studioEmail = (user?.email || "").trim().toLowerCase();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await signup({
        name: name.trim(),
        email: email.trim().toLowerCase(),
        password,
        role: "creator",
        accept_tos: acceptTerms,
        redirectTo: "/admin",
      });
      setCreated(true);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Account setup failed. Try again.";
      setError(message.includes("409") || message.toLowerCase().includes("already exists")
        ? "An account already uses this email. Sign in or reset its password instead."
        : message);
    } finally {
      setBusy(false);
    }
  }

  const identityNote = (
    <div
      role="group"
      aria-label="Passkey account binding"
      style={{
        display: "grid",
        gap: "7px",
        margin: "0 0 15px",
        padding: "10px 12px",
        borderRadius: "8px",
        border: "1px solid #2a3140",
        background: "#1e232e",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "12px", fontSize: "10px", color: "#9aa2b0" }}>
        <span>Studio account</span>
        <strong style={{ color: "#f0ede6", fontWeight: 600, overflowWrap: "anywhere", textAlign: "right" }}>{studioEmail || "Not signed in"}</strong>
      </div>
      <p style={{ margin: 0, fontSize: "10px", lineHeight: 1.55, color: "#9aa2b0" }}>
        <Fingerprint size={12} style={{ verticalAlign: "-2px", marginRight: "4px" }} />
        Touch ID passkeys belong to the founder account that registers them. Bind the passkey while signed in as{" "}
        <strong style={{ color: "#f0ede6" }}>{studioEmail || "your founder account"}</strong>; a passkey registered for another founder email unlocks the Control Room as that account while Studio keeps using this one.
      </p>
    </div>
  );

  return <main className={styles.loginShell}>
    <section className={styles.loginCard} aria-labelledby="setup-heading">
      <div className={styles.loginBrand}><span className={styles.logoMark} aria-hidden="true" /><span>RelatiV <i>Founder setup</i></span></div>
      {created ? <>
        <div className={styles.lockBadge}><CheckCircle2 size={19} /></div>
        <p className={styles.eyebrow}>One more step</p>
        <h1 id="setup-heading">Verify your email.</h1>
        <p className={styles.loginCopy}>We created your creator workspace. Open the Supabase verification link sent to <strong>{email}</strong>. After verification, you’ll return to the Control Room. Founder access is only enabled for a verified allowlisted address.</p>
        <div className={styles.setupNotice}><ShieldCheck size={16} />These credentials also work in the creator studio, so you can generate clips from the same account.</div>
        {identityNote}
        <Link href="/admin" className={styles.primaryButton}>Continue to sign in <ArrowUpRight size={17} /></Link>
      </> : <>
        <div className={styles.lockBadge}><LockKeyhole size={18} /></div>
        <p className={styles.eyebrow}>Secure account creation</p>
        <h1 id="setup-heading">Set up your creator access.</h1>
        <p className={styles.loginCopy}>Use one of the authorized founder email addresses. The server verifies the address before granting Control Room access.</p>
        {identityNote}
        <form className={styles.loginForm} onSubmit={submit}>
          <label htmlFor="founder-name">Name</label>
          <input id="founder-name" autoComplete="name" required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
          <label htmlFor="founder-email">Founder email</label>
          <input id="founder-email" type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} />
          <label htmlFor="founder-password">Password <span className={styles.labelHint}>12+ characters</span></label>
          <input id="founder-password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={password} onChange={(event) => setPassword(event.target.value)} />
          <label className={styles.termsCheck}>
            <input type="checkbox" required checked={acceptTerms} onChange={(event) => setAcceptTerms(event.target.checked)} />
            <span>I accept RelatiV’s Terms of Service and Privacy Policy.</span>
          </label>
          {error && <p className={styles.formError} role="alert">{error}</p>}
          <button className={styles.primaryButton} disabled={busy} type="submit">{busy ? "Creating account…" : "Create creator account"}<ArrowUpRight size={17} /></button>
        </form>
        <p className={styles.setupLink}><Link href="/admin"><ArrowLeft size={13} /> Back to Control Room sign in</Link></p>
      </>}
      <div className={styles.loginFoot}><ShieldCheck size={15} /> Passwords are stored as one-way hashes; sessions use HttpOnly cookies.</div>
    </section>
    <div className={styles.loginAside} aria-hidden="true">
      <div className={styles.asideGrid} />
      <div className={styles.asideContent}><span>RELATIV CREATOR STUDIO</span><h2>From one source<br />to the next great clip.</h2><p>Your founder account can move between platform operations and the creator workflow.</p><div className={styles.asideSignal}><span /> Email verification required</div></div>
      <div className={styles.asideFooter}>RELATIV / INTERNAL SYSTEMS</div>
    </div>
  </main>;
}
