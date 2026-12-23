"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import LoadingMark from "@/components/LoadingMark";
import { Activity, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUpRight, BarChart3, BriefcaseBusiness, Clock3, Command, Cpu, FileText, Film, Fingerprint, Gauge, KeyRound, Layers3, LockKeyhole, LogOut, Mail, MessageSquareQuote, RefreshCw, Send, ShieldCheck, ThumbsUp, Users, WalletCards, XCircle, AlertTriangle } from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import { jobDelivery } from "@/lib/jobDelivery";
import { diagnosticChips, hiddenDiagnosticCount } from "@/lib/jobDiagnostics";
import { AdminApiError, fetchAdminOverview, fetchAdminPasskeyStatus, fetchAdminRecords, loginWithAdminPasskey, registerAdminPasskey, requestAdmin2faChallenge, sendSmtpTest, startAdminRecovery, verifyAdmin2faChallenge, type AdminCollection, type AdminOverview, type AdminRecords } from "@/lib/admin";
import OutreachPanel from "./OutreachPanel";
import styles from "./admin.module.css";

function number(value: number) {
  return new Intl.NumberFormat("en-US").format(value || 0);
}

function timeLabel(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// Touch ID passkeys are bound to one founder account at registration time. The
// broken production session had a Supabase Studio account (A) plus a passkey
// cookie for a different founder account (B), so the Control Room silently
// operated as B while credits and the vault belonged to A. Remember who the
// passkey signed in as and call the difference out wherever it matters.
const CONTROL_ROOM_ACCOUNT_KEY = "relativ:admin-control-room-account";

function sameAccount(a?: string | null, b?: string | null) {
  if (!a || !b) return true;
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

function readControlRoomAccount(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.sessionStorage.getItem(CONTROL_ROOM_ACCOUNT_KEY) || "";
  } catch {
    return "";
  }
}

function rememberControlRoomAccount(email?: string | null) {
  if (typeof window === "undefined" || !email) return;
  try {
    window.sessionStorage.setItem(CONTROL_ROOM_ACCOUNT_KEY, email.trim().toLowerCase());
  } catch {
    // Private browsing modes can refuse sessionStorage; the UI still works.
  }
}

const identityRowStyle = {
  display: "flex",
  justifyContent: "space-between",
  alignItems: "baseline",
  gap: "12px",
  fontSize: "10px",
  color: "#9aa2b0",
} as const;

const identityValueStyle = {
  color: "#f0ede6",
  fontWeight: 600,
  overflowWrap: "anywhere",
  textAlign: "right",
} as const;

const identityWarnStyle = {
  margin: "2px 0 0",
  padding: "10px 12px",
  borderRadius: "8px",
  border: "1px solid #4a432a",
  background: "#2a2618",
  color: "#e5c07b",
  fontSize: "10px",
  lineHeight: 1.55,
} as const;

function SignIn({
  onSignedIn,
  statusMessage,
}: {
  onSignedIn: (controlRoomEmail?: string) => Promise<void>;
  statusMessage?: string;
  initialNeeds2fa?: boolean;
}) {
  const { user: authUser, refresh: refreshAuth } = useAuth();
  const [passkeyInfo, setPasskeyInfo] = useState<{ configured: boolean; rp_id?: string; total?: number } | null>(null);
  const [controlRoomAccount, setControlRoomAccount] = useState(() => readControlRoomAccount());
  const [mode, setMode] = useState<"passkey" | "recovery" | "recovery_code">("passkey");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [challengeId, setChallengeId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(statusMessage || "");
  const hasPasskey = passkeyInfo ? passkeyInfo.configured : null;
  const studioEmail = (authUser?.email || "").trim().toLowerCase();
  const passkeyMismatch = Boolean(studioEmail && controlRoomAccount && !sameAccount(studioEmail, controlRoomAccount));
  const isSignedInAdmin = Boolean(
    authUser?.is_admin || (authUser?.email && authUser.email.toLowerCase().endsWith("@relativclips.com"))
  );

  useEffect(() => {
    let active = true;
    void fetchAdminPasskeyStatus()
      .then((res) => {
        if (active) setPasskeyInfo(res);
      })
      .catch(() => {
        if (active) setPasskeyInfo({ configured: false });
      });
    return () => { active = false; };
  }, []);

  async function handlePasskeySignIn() {
    setBusy(true);
    setError("");
    try {
      const unlocked = await loginWithAdminPasskey();
      rememberControlRoomAccount(unlocked?.email);
      setControlRoomAccount((unlocked?.email || "").trim().toLowerCase());
      await refreshAuth();
      await onSignedIn(unlocked?.email);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Passkey sign-in failed.";
      setError(message);
      if (message.toLowerCase().includes("no admin passkey")) {
        setNotice(message);
        setMode("recovery");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handlePasskeySetup(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    setBusy(true);
    setError("");
    try {
      await registerAdminPasskey(
        isSignedInAdmin
          ? { label: "Mac Touch ID" }
          : {
              email: email.trim().toLowerCase(),
              password,
              label: "Mac Touch ID",
            }
      );
      const registeredAs = (isSignedInAdmin ? studioEmail : email.trim().toLowerCase());
      rememberControlRoomAccount(registeredAs);
      setControlRoomAccount(registeredAs);
      await refreshAuth();
      await onSignedIn(registeredAs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not register passkey.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRecoveryStart(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await startAdminRecovery(email, password);
      const challenge = await requestAdmin2faChallenge();
      setChallengeId(challenge.challenge_id);
      setMode("recovery_code");
      setNotice(`We emailed a 6-digit code to ${email.trim().toLowerCase()}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send a recovery code.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRecoveryVerify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await verifyAdmin2faChallenge(challengeId, code);
      const unlockedAs = email.trim().toLowerCase();
      rememberControlRoomAccount(unlockedAs);
      setControlRoomAccount(unlockedAs);
      await refreshAuth();
      await onSignedIn(unlockedAs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not verify the code.");
    } finally {
      setBusy(false);
    }
  }

  const heading = mode === "recovery_code"
    ? "Enter your email code."
    : mode === "recovery"
    ? "Recover access."
    : hasPasskey === null
    ? "Checking passkey…"
    : hasPasskey
    ? "Unlock with Touch ID."
    : isSignedInAdmin
    ? "Register a passkey."
    : "Register your Mac passkey.";

  const eyebrow = mode === "recovery" || mode === "recovery_code"
    ? "Email recovery"
    : hasPasskey ? "Passkey authentication" : "One-time passkey setup";

  return (
    <main className={styles.loginShell}>
      <section className={styles.loginCard} aria-labelledby="admin-login-heading">
        <div className={styles.loginBrand}><span className={styles.logoMark} aria-hidden="true" /><span>RelatiV <i>Control room</i></span></div>
        <div className={styles.lockBadge}>{mode !== "passkey" ? <KeyRound size={19} /> : hasPasskey ? <Fingerprint size={20} /> : <LockKeyhole size={18} />}</div>
        <p className={styles.eyebrow}>{eyebrow}</p>
        <h1 id="admin-login-heading">{heading}</h1>
        <p className={styles.loginCopy}>
          {mode === "recovery_code"
            ? "The code expires in 10 minutes. It proves the founder email before the control room opens."
            : mode === "recovery"
            ? "Use your founder password once. We email a one-time code; Touch ID can be re-registered after you enter."
            : hasPasskey === null
            ? "Connecting to RelatiV Control Room security."
            : hasPasskey
            ? "Use your Mac fingerprint or hardware passkey to enter — no email code needed."
            : "Verify your founder credentials once to bind Touch ID. Future logins use passkey only."}
        </p>

        <div
          role="group"
          aria-label="Account identity"
          style={{
            display: "grid",
            gap: "6px",
            margin: "0 0 14px",
            padding: "10px 12px",
            borderRadius: "8px",
            border: "1px solid #2a3140",
            background: "#1e232e",
          }}
        >
          <div style={identityRowStyle}>
            <span>Studio account</span>
            <strong style={identityValueStyle}>{studioEmail || "Not signed in"}</strong>
          </div>
          <div style={identityRowStyle}>
            <span>Control room account</span>
            <strong style={{ ...identityValueStyle, color: controlRoomAccount ? "#f0ede6" : "#9aa2b0" }}>
              {controlRoomAccount || (hasPasskey ? "Shown after unlock" : "No passkey registered")}
            </strong>
          </div>
        </div>

        {mode === "recovery_code" ? (
          <form className={styles.loginForm} onSubmit={handleRecoveryVerify}>
            {notice && <p className={styles.formNotice} role="status">{notice}</p>}
            <label htmlFor="admin-code">6-digit code</label>
            <input id="admin-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            {error && <p className={styles.formError} role="alert">{error}</p>}
            <button className={styles.primaryButton} disabled={busy || code.length !== 6} type="submit">
              <ShieldCheck size={17} />{busy ? "Verifying…" : "Open Control Room"}
            </button>
            <button className={styles.textButton} type="button" onClick={() => { setMode("recovery"); setError(""); }}>
              Use a different email or resend
            </button>
          </form>
        ) : mode === "recovery" ? (
          <form className={styles.loginForm} onSubmit={handleRecoveryStart}>
            {notice && <p className={styles.formNotice} role="status">{notice}</p>}
            <label htmlFor="admin-email">Founder email</label>
            <input id="admin-email" type="email" autoComplete="username" placeholder="deeprajsharma592@gmail.com" required value={email} onChange={(e) => setEmail(e.target.value)} />
            <label htmlFor="admin-password">Password</label>
            <input id="admin-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            {error && <p className={styles.formError} role="alert">{error}</p>}
            <button className={styles.primaryButton} disabled={busy} type="submit">
              <Mail size={17} />{busy ? "Sending code…" : "Email me a code"}
            </button>
            <button className={styles.textButton} type="button" onClick={() => { setMode("passkey"); setError(""); }}>
              <Fingerprint size={14} /> Back to Touch ID
            </button>
          </form>
        ) : hasPasskey ? (
          <div className={styles.loginForm}>
            {notice && <p className={styles.formNotice} role="status">{notice}</p>}
            {passkeyMismatch && (
              <p role="status" style={identityWarnStyle}>
                Touch ID belongs to <b>{controlRoomAccount}</b>, which is a different account from your Studio session (<b>{studioEmail}</b>).
                Unlocking the Control Room signs it in as {controlRoomAccount}; Studio, credits and the Clip Vault stay on {studioEmail}.
              </p>
            )}
            {!passkeyMismatch && studioEmail && !isSignedInAdmin && !controlRoomAccount && (
              <p role="status" style={identityWarnStyle}>
                Passkeys are registered to founder accounts only. Touch ID will unlock the Control Room as the founder account that registered it,
                while Studio, credits and the Clip Vault keep using <b>{studioEmail}</b>.
              </p>
            )}
            {error && <p className={styles.formError} role="alert">{error}</p>}
            <button
              className={styles.primaryButton}
              disabled={busy}
              type="button"
              onClick={() => void handlePasskeySignIn()}
            >
              <Fingerprint size={17} />
              {busy ? "Waiting for Touch ID…" : "Sign in with Passkey"}
            </button>
            {passkeyMismatch && (
              <button
                className={styles.textButton}
                type="button"
                onClick={() => { setMode("recovery"); setEmail(studioEmail); setError(""); }}
              >
                <KeyRound size={14} /> Unlock as {studioEmail} instead
              </button>
            )}
            {isSignedInAdmin && !passkeyMismatch && (
              <button
                className={styles.textButton}
                disabled={busy}
                type="button"
                onClick={() => void handlePasskeySetup()}
              >
                <Fingerprint size={14} /> Register a passkey for {studioEmail || "this Studio account"}
              </button>
            )}
            <button className={styles.textButton} type="button" onClick={() => { setMode("recovery"); setError(""); }}>
              <KeyRound size={14} /> Touch ID not working? Use an email code
            </button>
          </div>
        ) : hasPasskey === false && isSignedInAdmin ? (
          <div className={styles.loginForm}>
            {notice && <p className={styles.formNotice} role="status">{notice}</p>}
            {error && <p className={styles.formError} role="alert">{error}</p>}
            <button
              className={styles.primaryButton}
              disabled={busy}
              type="button"
              onClick={() => void handlePasskeySetup()}
            >
              <Fingerprint size={17} />
              {busy ? "Touch sensor to register…" : "Set up Touch ID Passkey"}
            </button>
            <button className={styles.textButton} type="button" onClick={() => { setMode("recovery"); setError(""); }}>
              <KeyRound size={14} /> Use an email code instead
            </button>
          </div>
        ) : hasPasskey === false ? (
          <form className={styles.loginForm} onSubmit={handlePasskeySetup}>
            {notice && <p className={styles.formNotice} role="status">{notice}</p>}
            <label htmlFor="admin-email">Founder email</label>
            <input id="admin-email" type="email" autoComplete="username" placeholder="deeprajsharma592@gmail.com" required value={email} onChange={(e) => setEmail(e.target.value)} />
            <label htmlFor="admin-password">Password</label>
            <input id="admin-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            {error && <p className={styles.formError} role="alert">{error}</p>}
            <button className={styles.primaryButton} disabled={busy} type="submit">
              <Fingerprint size={17} />
              {busy ? "Touch sensor to register…" : "Set up Touch ID Passkey"}
            </button>
            <button className={styles.textButton} type="button" onClick={() => { setMode("recovery"); setError(""); }}>
              <KeyRound size={14} /> Already have a passkey elsewhere? Use an email code
            </button>
          </form>
        ) : null}

        <p className={styles.setupLink}>First time here? <Link href="/admin/setup">Create your verified account</Link></p>
        <div className={styles.loginFoot}><ShieldCheck size={15} /> Passkey + email-code fallback. Sessions are HttpOnly and expire daily.</div>
      </section>
      <div className={styles.loginAside} aria-hidden="true">
        <div className={styles.asideGrid} />
        <div className={styles.asideContent}><span>THE CREATOR ENGINE</span><h2>Know what’s moving.<br />See what needs you.</h2><p>One clear view of RelatiV’s processing, creators, and marketplace activity.</p><div className={styles.asideSignal}><span /> Platform telemetry ready</div></div>
        <div className={styles.asideFooter}>RELATIV / INTERNAL SYSTEMS</div>
      </div>
    </main>
  );
}

function AreaChart({ data }: { data: AdminOverview["daily_generated"] }) {
  const days = useMemo(() => {
    const map = new Map(data.map((item) => [item.date, item.count]));
    return Array.from({ length: 7 }, (_, index) => {
      const date = new Date();
      date.setDate(date.getDate() - (6 - index));
      const iso = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
      return { label: date.toLocaleDateString("en-US", { weekday: "short" }), count: map.get(iso) || 0 };
    });
  }, [data]);

  const width = 520;
  const height = 150;
  const padX = 26;
  const padY = 26;
  const max = Math.max(...days.map((day) => day.count), 1);
  const stepX = (width - padX * 2) / Math.max(days.length - 1, 1);
  const points = days.map((day, index) => ({
    ...day,
    x: padX + index * stepX,
    y: height - padY - (day.count / max) * (height - padY * 2),
  }));
  const line = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(" ");
  const area = `${line} L${points[points.length - 1]?.x ?? padX},${height - padY} L${padX},${height - padY} Z`;
  const total = days.reduce((sum, day) => sum + day.count, 0);

  return <div>
    <svg className={styles.sparkLine} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Clips created over the last seven days: ${days.map((day) => `${day.label} ${day.count}`).join(", ")}`}>
      <defs>
        <linearGradient id="relativAreaGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#4d8dff" stopOpacity="0.34" />
          <stop offset="100%" stopColor="#4d8dff" stopOpacity="0.02" />
        </linearGradient>
      </defs>
      <g className={styles.sparkGrid} aria-hidden="true">
        {[0.25, 0.5, 0.75].map((ratio) => {
          const y = padY + (height - padY * 2) * ratio;
          return <line key={ratio} x1={padX} x2={width - padX} y1={y} y2={y} />;
        })}
      </g>
      <path className={styles.sparkArea} d={area} />
      <path className={styles.sparkStroke} d={line} />
      {points.map((point) => <g key={point.label}>
        <circle className={styles.sparkDot} cx={point.x} cy={point.y} r={point.count ? 3.4 : 2} />
        {point.count ? <text className={styles.sparkVal} x={point.x} y={point.y - 9} textAnchor="middle">{point.count}</text> : null}
        <text className={styles.sparkDay} x={point.x} y={height - 8} textAnchor="middle">{point.label}</text>
      </g>)}
    </svg>
    <div className={styles.chartSummary}><span><i className={styles.legendBlue} />Created clips</span><b>{total} this week</b></div>
  </div>;
}

function SuccessDonut({ successRate, completed, failed }: { successRate: number; completed: number; failed: number }) {
  const radius = 40;
  const circumference = 2 * Math.PI * radius;
  const ratio = Math.max(0, Math.min(100, successRate)) / 100;
  return <div className={styles.donutWrap}>
    <div className={styles.donut}>
      <svg viewBox="0 0 100 100" width="96" height="96">
        <circle className={styles.donutTrack} cx="50" cy="50" r={radius} fill="none" strokeWidth="9" />
        <circle cx="50" cy="50" r={radius} fill="none" strokeWidth="9" strokeLinecap="round"
          stroke={ratio >= 0.8 ? "#63c08a" : ratio >= 0.5 ? "#4d8dff" : "#e5776d"}
          strokeDasharray={`${(circumference * ratio).toFixed(1)} ${circumference.toFixed(1)}`} />
        <text className={styles.donutValue} x="50" y="49" textAnchor="middle">{successRate}%</text>
        <text className={styles.donutLabel} x="50" y="63" textAnchor="middle">SUCCESS</text>
      </svg>
    </div>
    <ul className={styles.donutLegend}>
      <li><i style={{ background: "#63c08a" }} /><b>{number(completed)}</b> completed</li>
      <li><i style={{ background: "#e5776d" }} /><b>{number(failed)}</b> failed</li>
    </ul>
  </div>;
}

function SmtpTestButton() {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  async function handleTest() {
    setBusy(true);
    setStatus(null);
    try {
      const res = await sendSmtpTest("deepraj@relativclips.com");
      setStatus({ ok: true, text: `Sent to ${res.to}` });
    } catch (err) {
      setStatus({ ok: false, text: err instanceof Error ? err.message : "SMTP test failed" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
      <button type="button" className={styles.textButton} onClick={() => void handleTest()} disabled={busy}>
        <Mail size={13} /> {busy ? "Sending SMTP test…" : "Send SMTP Test"}
      </button>
      {status && (
        <small style={{ color: status.ok ? "#34D399" : "#FB7185", fontSize: "12px" }} role="status">
          {status.text}
        </small>
      )}
    </div>
  );
}

const COLLECTIONS: Array<{ id: AdminCollection | "overview"; label: string; icon: typeof Gauge }> = [
  { id: "overview", label: "Overview", icon: Gauge },
  { id: "users", label: "Accounts", icon: Users },
  { id: "jobs", label: "Processing jobs", icon: Activity },
  { id: "clip_failures", label: "Failure reasons", icon: AlertTriangle },
  { id: "clips", label: "Generated clips", icon: Film },
  { id: "clip_ratings", label: "Clip ratings", icon: ThumbsUp },
  { id: "campaigns", label: "Campaigns", icon: Layers3 },
  { id: "submissions", label: "Clip submissions", icon: BriefcaseBusiness },
  { id: "applications", label: "Clipper applications", icon: FileText },
  { id: "brand_contacts", label: "Brand contacts", icon: Mail },
  { id: "support_messages", label: "Support messages", icon: Mail },
  { id: "quotes", label: "Campaign quotes", icon: WalletCards },
  { id: "system", label: "System & spend", icon: Cpu },
  { id: "audit_logs", label: "Audit logs", icon: ShieldCheck },
];

type AdminView = AdminCollection | "overview" | "outreach" | "feedback";

const NAV_SECTIONS: Array<{ label: string; items: Array<{ id: AdminView; label: string; icon: typeof Gauge }> }> = [
  {
    label: "CONTROL ROOM",
    items: [
      { id: "overview", label: "Overview", icon: Gauge },
      { id: "users", label: "Accounts", icon: Users },
      { id: "system", label: "System & spend", icon: Cpu },
      { id: "audit_logs", label: "Audit logs", icon: ShieldCheck },
    ],
  },
  {
    label: "GROWTH",
    items: [
      { id: "outreach", label: "Outreach Agent", icon: Send },
      { id: "feedback", label: "User feedback", icon: MessageSquareQuote },
      { id: "support_messages", label: "Support messages", icon: Mail },
    ],
  },
  {
    label: "PIPELINE",
    items: [
      { id: "jobs", label: "Processing jobs", icon: Activity },
      { id: "clip_failures", label: "Failure reasons", icon: AlertTriangle },
      { id: "clips", label: "Generated clips", icon: Film },
      { id: "clip_ratings", label: "Clip ratings", icon: ThumbsUp },
    ],
  },
  {
    label: "MARKETPLACE",
    items: [
      { id: "campaigns", label: "Campaigns", icon: Layers3 },
      { id: "submissions", label: "Clip submissions", icon: BriefcaseBusiness },
      { id: "brand_contacts", label: "Brand contacts", icon: Mail },
  { id: "support_messages", label: "Support messages", icon: Mail },
      { id: "quotes", label: "Campaign quotes", icon: WalletCards },
      { id: "applications", label: "Clipper applications", icon: FileText },
    ],
  },
];

function RecordsView({ collection }: { collection: AdminCollection }) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [records, setRecords] = useState<AdminRecords | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const definition = COLLECTIONS.find((item) => item.id === collection);

  useEffect(() => {
    const id = window.setTimeout(() => { setDebouncedQuery(query.trim()); setPage(1); }, 250);
    return () => window.clearTimeout(id);
  }, [query]);
  useEffect(() => {
    let alive = true;
    fetchAdminRecords(collection, page, debouncedQuery)
      .then((response) => { if (alive) { setRecords(response); setError(""); } })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : "Could not load records."); })
      .finally(() => { if (alive) setBusy(false); });
    return () => { alive = false; };
  }, [collection, page, debouncedQuery]);
  useEffect(() => {
    let alive = true;
    const refresh = () => fetchAdminRecords(collection, page, debouncedQuery)
      .then((response) => { if (alive) { setRecords(response); setError(""); } })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : "Could not refresh records."); });
    const id = window.setInterval(refresh, 15000);
    return () => { alive = false; window.clearInterval(id); };
  }, [collection, page, debouncedQuery]);

  const rows = records?.records || [];
  const columns = rows.length ? Object.keys(rows[0]) : [];
  const maxPage = Math.max(1, Math.ceil((records?.total || 0) / 25));
  return <section className={styles.recordsPanel}>
    <div className={styles.recordsIntro}><div><p className={styles.eyebrow}>Platform records</p><h1>{definition?.label}</h1><p>Search and inspect records available to founder accounts.</p></div><div className={styles.recordCount}>{number(records?.total || 0)} <span>records</span></div></div>
    <div className={styles.recordsToolbar}><label className={styles.searchBox}><span className={styles.searchGlyph}>⌕</span><input aria-label={`Search ${definition?.label}`} placeholder={`Search ${definition?.label?.toLowerCase()}…`} value={query} onChange={(event) => setQuery(event.target.value)} /><kbd>⌘ K</kbd></label><span className={styles.refreshHint}><RefreshCw size={13} /> Search updates as you type</span></div>
    <div className={styles.recordsTableWrap}>
      {busy ? <div className={styles.recordsLoading}><LoadingMark size={42} />Loading records…</div> : error ? <div className={styles.recordsLoading}>{error}</div> : rows.length ? <table className={styles.recordsTable}><thead><tr>{columns.map((column) => <th key={column}>{column.replaceAll("_", " ")}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={String(row.id || row.task_id || row.clip_id || `${page}-${index}`)}>{columns.map((column) => {
        const value = row[column];
        const text = typeof value === "boolean" ? (value ? "Yes" : "No") : value == null || value === "" ? "—" : String(value);
        return <td key={column} title={text}>{text}</td>;
      })}</tr>)}</tbody></table> : <div className={styles.recordsLoading}><Film size={18} />No records match this search.</div>}
    </div>
    <div className={styles.pagination}><span>Showing {records?.total ? (page - 1) * 25 + 1 : 0}–{Math.min(page * 25, records?.total || 0)} of {number(records?.total || 0)}</span><div><button disabled={page <= 1 || busy} onClick={() => setPage((current) => Math.max(1, current - 1))} aria-label="Previous page"><ArrowLeft size={15} /></button><span>Page {page} of {maxPage}</span><button disabled={page >= maxPage || busy} onClick={() => setPage((current) => Math.min(maxPage, current + 1))} aria-label="Next page"><ArrowRight size={15} /></button></div></div>
  </section>;
}

function Dashboard({ data, onRefresh, onLogout, refreshing, updatedAt, activeView, onView, controlRoomAccount }: {
  data: AdminOverview;
  onRefresh: () => void;
  onLogout: () => void;
  refreshing: boolean;
  updatedAt: Date;
  activeView: AdminView;
  onView: (view: AdminView) => void;
  controlRoomAccount: string;
}) {
  const { user: authUser } = useAuth();
  const successRate = data.jobs.success_rate;
  const studioEmail = (authUser?.email || "").trim().toLowerCase();
  const accountMismatch = Boolean(studioEmail && controlRoomAccount && !sameAccount(studioEmail, controlRoomAccount));
  const activeLabel = NAV_SECTIONS.flatMap((section) => section.items).find((item) => item.id === activeView)?.label || "Overview";
  return <div className={styles.appShell}>
    <aside className={styles.sidebar}>
      <div className={styles.sideBrand}><span className={styles.logoMark} aria-hidden="true" /><span>RelatiV<small>CONTROL ROOM</small></span></div>
      {NAV_SECTIONS.map((section) => <div key={section.label}>
        <div className={styles.sideSection}>{section.label}</div>
        <nav className={styles.sideNav} aria-label={section.label === "GROWTH" ? "Growth sections" : "Admin sections"}>{section.items.map(({ id, label, icon: Icon }) => <button key={id} className={`${styles.navItem} ${activeView === id ? styles.navActive : ""}`} onClick={() => onView(id)}><Icon size={17} />{label}{id === "jobs" && data.jobs.active_now > 0 && <span className={styles.navCount}>{data.jobs.active_now}</span>}</button>)}</nav>
      </div>)}
      <div className={styles.sidebarBottom}>
        <Link className={styles.studioLink} href="/dashboard"><Film size={15} />Open creator studio<ArrowUpRight size={13} /></Link>
        <div
          role="group"
          aria-label="Signed-in accounts"
          style={{
            display: "grid",
            gap: "5px",
            padding: "10px 11px",
            marginBottom: "8px",
            borderRadius: "8px",
            border: `1px solid ${accountMismatch ? "#4a432a" : "#2a3140"}`,
            background: accountMismatch ? "#2a2618" : "#1e232e",
          }}
        >
          <div style={identityRowStyle}><span>Studio</span><strong style={identityValueStyle}>{studioEmail || "—"}</strong></div>
          <div style={identityRowStyle}><span>Control room</span><strong style={identityValueStyle}>{controlRoomAccount || "passkey session"}</strong></div>
        </div>
        <div className={styles.protectedNote}><ShieldCheck size={16} /><span>Founder access<br /><b>Verified email required</b></span></div>
        <button className={styles.logoutButton} onClick={onLogout}><LogOut size={16} />Sign out</button>
      </div>
    </aside>

    <main className={styles.mainPanel} id="overview">
      <header className={styles.topbar}>
        <div className={styles.breadcrumb}><Command size={15} /><span>RelatiV</span><b>/</b><strong>{activeLabel}</strong></div>
        <div className={styles.topActions}><span className={styles.updated}><span />Updated {updatedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span><button className={styles.refreshButton} onClick={onRefresh} disabled={refreshing} aria-label="Refresh dashboard"><RefreshCw size={16} className={refreshing ? styles.spinning : ""} /></button><button className={styles.avatar} aria-label="Founder account">D</button></div>
      </header>

      {accountMismatch && (
        <div role="status" style={{ ...identityWarnStyle, margin: "16px 27px 0" }}>
          The Control Room is signed in as <b>{controlRoomAccount}</b>, not your Studio account <b>{studioEmail}</b>.
          Studio jobs, credits and the Clip Vault stay on {studioEmail}; platform records here belong to {controlRoomAccount}.
          <button className={styles.textButton} type="button" onClick={onLogout} style={{ color: "#e5c07b", marginTop: "6px" }}>
            <KeyRound size={13} /> Unlock the Control Room as {studioEmail}
          </button>
        </div>
      )}

      {activeView === "overview" ? <div className={styles.content}>
        <section className={styles.welcomeRow}>
          <div><p className={styles.eyebrow}>{new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" })}</p><h1>Your platform, at a glance.</h1><p className={styles.subhead}>The signal behind every short-form story.</p></div>
          <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
            <SmtpTestButton />
            <div className={styles.livePill}><span />Systems reporting</div>
          </div>
        </section>

        <section className={styles.metricGrid} aria-label="Platform metrics">
          <article className={`${styles.metricCard} ${styles.metricFeature}`}><div className={styles.metricHeader}><span>Clips created</span><Film size={17} /></div><strong>{number(data.generated_clips.all_time)}</strong><div className={styles.metricFoot}><span className={styles.metricDelta}>+{number(data.generated_clips.last_24h)}</span> in the last 24 hours</div><div className={styles.featureRule}><span style={{ width: `${Math.min(100, data.generated_clips.last_7d ? 22 + data.generated_clips.last_7d * 4 : 4)}%` }} /></div><small>{number(data.generated_clips.last_7d)} generated this week</small></article>
          <article className={styles.metricCard}><div className={styles.metricHeader}><span>Jobs completed</span><Activity size={17} /></div><strong>{number(data.jobs.completed)}</strong><div className={styles.metricFoot}><span className={styles.successText}>{successRate}% success</span><span> · {number(data.jobs.failed)} failed</span></div></article>
          <article className={styles.metricCard}><div className={styles.metricHeader}><span>Enabled accounts</span><Users size={17} /></div><strong>{number(data.accounts.active)}</strong><div className={styles.metricFoot}>{number(data.accounts.new_last_7d)} new this week</div></article>
          <article className={styles.metricCard}><div className={styles.metricHeader}><span>Live campaigns</span><Layers3 size={17} /></div><strong>{number(data.marketplace.live_campaigns)}</strong><div className={styles.metricFoot}>{number(data.marketplace.submitted_clips)} clips submitted</div></article>
        </section>

        <section className={styles.middleGrid}>
          <article className={styles.panel}>
            <div className={styles.panelHeading}><div><h2>Clip output</h2><p>Generated clips · last 7 days</p></div><span className={styles.panelIcon}><BarChart3 size={17} /></span></div>
            <AreaChart data={data.daily_generated} />
          </article>
          <article className={styles.panel} id="processing">
            <div className={styles.panelHeading}><div><h2>Processing queue</h2><p>Current backend workload</p></div><span className={styles.queuePulse}><span />Live</span></div>
            <SuccessDonut successRate={successRate} completed={data.jobs.completed} failed={data.jobs.failed} />
            <div className={styles.queueNumbers}><div><span>In progress</span><b>{number(data.jobs.active_now)}</b></div><div><span>Waiting</span><b>{number(data.jobs.queued_now)}</b></div></div>
            <div className={styles.queueFoot}><Clock3 size={15} /><span>Task snapshots refresh every {data.refresh_interval_seconds} seconds</span></div>
          </article>
        </section>

        <section className={styles.activityPanel}>
          <div className={styles.panelHeading}><div><h2>Recent processing</h2><p>Latest jobs recorded by the platform</p></div><button className={styles.textButton} onClick={onRefresh}>Refresh <RefreshCw size={13} /></button></div>
          {data.recent_jobs.length ? <div className={styles.tableWrap}><table><thead><tr><th>Source</th><th>Task</th><th>Status</th><th>Progress</th><th>Started</th></tr></thead><tbody>
            {data.recent_jobs.map((job) => {
              const { label, count } = jobDelivery(job);
              const chips = diagnosticChips(job.diagnostics);
              const hidden = hiddenDiagnosticCount(job.diagnostics);
              const tone = label === "complete" ? styles.statusComplete
                : label === "failed" || label === "no clips" ? styles.statusFailed : styles.statusActive;
              return (
                <tr key={job.id}>
                  <td><span className={styles.sourceIcon}><Film size={14} /></span>{job.source}</td>
                  <td>
                    <code>{job.id.slice(0, 8)}</code>
                    {job.status === "processing" && job.attempts > 1 && <small className={styles.jobRetry}>attempt {job.attempts}</small>}
                    {job.error && <small className={styles.jobError} title={job.error}><XCircle size={12} />{job.error}</small>}
                    {chips.length > 0 && (
                      <div className={styles.jobDiagnostics} aria-label="Per-slot diagnostics">
                        {chips.map((chip) => (
                          <span key={chip.key} className={styles.diagnosticChip} title={chip.title}>
                            {chip.label} <b>{chip.reason}</b>
                          </span>
                        ))}
                        {hidden > 0 && <span className={styles.diagnosticMore} title={`${hidden} more in the job payload`}>+{hidden}</span>}
                      </div>
                    )}
                  </td>
                  <td><span className={`${styles.statusBadge} ${tone}`}><i />{label}</span></td>
                  <td>{count ?? <div className={styles.progressCell}><span><i style={{ width: `${Math.max(0, Math.min(100, job.progress))}%` }} /></span><small>{job.progress}%</small></div>}</td>
                  <td className={styles.timeCell}>{timeLabel(job.created_at)}</td>
                </tr>
              );
            })}
          </tbody></table></div> : <div className={styles.emptyState}><Film size={22} /><span>No processing jobs have been recorded yet.</span></div>}
        </section>

        <section className={styles.marketRow} id="marketplace">
          <div className={styles.marketCopy}><span className={styles.marketIcon}><WalletCards size={18} /></span><div><h2>Marketplace pulse</h2><p>Campaign performance tracked by RelatiV</p></div></div>
          <div className={styles.marketStat}><span>Views tracked</span><b>{number(data.marketplace.tracked_views)}</b></div>
          <div className={styles.marketStat}><span>Campaign spend</span><b>${(data.marketplace.campaign_spend_cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</b></div>
          <div className={styles.marketFootnote}><ArrowDownToLine size={14} />Reported marketplace data</div>
        </section>

        <footer className={styles.pageFooter}><span>RELATIV SYSTEMS</span><span>All-time totals reflect records persisted by the current backend.</span><span>API · {timeLabel(data.generated_at)}</span></footer>
      </div> : activeView === "outreach" || activeView === "feedback" ? <div className={styles.content}><OutreachPanel section={activeView} /></div> : <div className={styles.content}><RecordsView collection={activeView} /></div>}
    </main>
  </div>;
}

export default function AdminPage() {
  const { logout: logoutAuth } = useAuth();
  const [data, setData] = useState<AdminOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(new Date());
  const [accessError, setAccessError] = useState("");
  const [signedOut, setSignedOut] = useState(false);
  const [needs2fa, setNeeds2fa] = useState(false);
  const [activeView, setActiveView] = useState<AdminView>("overview");
  const [controlRoomAccount, setControlRoomAccount] = useState(() => readControlRoomAccount());

  const load = useCallback(async (manual = false) => {
    if (manual) setRefreshing(true);
    try {
      const overview = await fetchAdminOverview();
      setData(overview);
      setAccessError("");
      setSignedOut(false);
      setNeeds2fa(false);
      setUpdatedAt(new Date());
    } catch (error) {
      if (error instanceof AdminApiError && error.status === 401) {
        setData(null);
        setAccessError("");
        setSignedOut(false);
        setNeeds2fa(false);
      } else if (error instanceof AdminApiError && error.status === 403 && error.message.toLowerCase().includes("2fa")) {
        setData(null);
        setAccessError("");
        setSignedOut(false);
        setNeeds2fa(true);
      } else if (error instanceof AdminApiError && error.status === 403) {
        setData(null);
        setAccessError(error.message);
        setSignedOut(true);
        setNeeds2fa(false);
      } else {
        setAccessError(error instanceof Error ? error.message : "The admin API is unavailable.");
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const id = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(id);
  }, [load]);
  useEffect(() => {
    if (!data) return;
    const id = window.setInterval(() => void load(), data.refresh_interval_seconds * 1000);
    return () => window.clearInterval(id);
  }, [data, load]);

  async function signOut() {
    await logoutAuth("/admin");
    setData(null);
    setSignedOut(false);
    setAccessError("");
  }

  if (loading) return <main className={styles.loadingShell}><LoadingMark size={42} /><p>Securing the control room…</p></main>;
  if (!data) {
    if (signedOut) return <main className={styles.denied}><div className={styles.deniedMark}><ShieldCheck size={23} /></div><p className={styles.eyebrow}>Access restricted</p><h1>This account can’t enter the control room.</h1><p>{accessError || "Only verified authorized accounts are permitted."}</p><button className={styles.primaryButton} onClick={signOut}>Sign out and switch account <ArrowUpRight size={17} /></button></main>;
    return <SignIn statusMessage={accessError} initialNeeds2fa={needs2fa} onSignedIn={async (controlRoomEmail) => {
      setControlRoomAccount((controlRoomEmail || readControlRoomAccount()).trim().toLowerCase());
      await load(true);
    }} />;
  }
  return <Dashboard data={data} updatedAt={updatedAt} refreshing={refreshing} onRefresh={() => void load(true)} onLogout={() => void signOut()} activeView={activeView} onView={setActiveView} controlRoomAccount={controlRoomAccount} />;
}
