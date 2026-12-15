"use client";

import { useEffect, useState } from "react";
import { Check, Mail } from "lucide-react";
import { fetchPublicFeedback, submitPublicFeedback } from "@/lib/outreach";
import styles from "./feedback.module.css";

type Status = "loading" | "ready" | "submitting" | "done" | "error";

const QUESTIONS = [
  {
    key: "what_broken" as const,
    title: "What is not working or breaking?",
    placeholder: "Be specific: which page, button, or step? What did you expect to happen?",
  },
  {
    key: "most_useful" as const,
    title: "Which part is most useful for you today?",
    placeholder: "What do you keep coming back to?",
  },
  {
    key: "improve" as const,
    title: "How could RelatiV be more useful in your workflow?",
    placeholder: "What would make you use it every week?",
  },
];

export default function FeedbackPage() {
  const [status, setStatus] = useState<Status>("loading");
  const [message, setMessage] = useState("");
  const [meta, setMeta] = useState<{ email: string; name: string } | null>(null);
  const [token, setToken] = useState("");
  const [score, setScore] = useState(0);
  const [answers, setAnswers] = useState({ what_broken: "", most_useful: "", improve: "", comments: "" });

  useEffect(() => {
    let alive = true;
    const run = async () => {
      const match = window.location.pathname.match(/\/feedback\/([^/]+)/);
      if (!match) {
        setStatus("error");
        setMessage("This feedback link is not valid.");
        return;
      }
      const value = decodeURIComponent(match[1]);
      setToken(value);
      try {
        const data = await fetchPublicFeedback(value);
        if (!alive) return;
        if (data.submitted) {
          setStatus("done");
          return;
        }
        if (data.status !== "sent") {
          setStatus("error");
          setMessage(
            data.status === "expired"
              ? "This feedback link has expired. Reply to any RelatiV email instead — it reaches the founder."
              : "This feedback link is not active yet."
          );
          return;
        }
        setMeta({ email: data.email, name: data.name });
        setStatus("ready");
      } catch (err) {
        if (!alive) return;
        setStatus("error");
        setMessage(err instanceof Error ? err.message : "Could not load the feedback form.");
      }
    };
    void run();
    return () => { alive = false; };
  }, []);

  async function submit() {
    if (!token || score < 1) return;
    setStatus("submitting");
    try {
      await submitPublicFeedback(token, { score, ...answers });
      setStatus("done");
    } catch (err) {
      setStatus("error");
      setMessage(err instanceof Error ? err.message : "Could not submit feedback.");
    }
  }

  return (
    <main className={styles.shell}>
      <div className={styles.card}>
        <div className={styles.brand}><span className={styles.logo} aria-hidden="true" />RelatiV <em>product feedback</em></div>

        {status === "loading" && <p className={styles.muted}>Loading your feedback form…</p>}

        {status === "error" && (
          <>
            <h1 className={styles.title}>We couldn&apos;t open this form.</h1>
            <p className={styles.muted}>{message}</p>
            <p className={styles.muted}><Mail size={13} /> You can always reply directly to any RelatiV email.</p>
          </>
        )}

        {status === "done" && (
          <>
            <div className={styles.badge}><Check size={17} /></div>
            <h1 className={styles.title}>Thank you — this landed on my desk.</h1>
            <p className={styles.muted}>I read every response personally and reply to most within a day. If something is actively broken, expect a fix update soon.</p>
          </>
        )}

        {(status === "ready" || status === "submitting") && meta && (
          <>
            <p className={styles.eyebrow}>Private link for {meta.email}</p>
            <h1 className={styles.title}>Two minutes. Tell me the truth.</h1>
            <p className={styles.muted}>Hi {meta.name || "there"} — your answers go straight to the founder and shape what gets built next.</p>

            <div className={styles.scoreRow}>
              <span className={styles.scoreLabel}>Overall, how well is RelatiV working for you?</span>
              <div className={styles.scoreGrid}>
                {Array.from({ length: 10 }, (_, index) => index + 1).map((value) => (
                  <button
                    key={value}
                    type="button"
                    className={`${styles.scoreBtn} ${score >= value ? styles.scoreBtnOn : ""}`}
                    onClick={() => setScore(value)}
                    aria-label={`${value} of 10`}
                  >
                    {value}
                  </button>
                ))}
              </div>
            </div>

            {QUESTIONS.map((question) => (
              <label key={question.key} className={styles.field}>
                <span>{question.title}</span>
                <textarea
                  rows={3}
                  value={answers[question.key]}
                  placeholder={question.placeholder}
                  onChange={(event) => setAnswers({ ...answers, [question.key]: event.target.value })}
                />
              </label>
            ))}

            <label className={styles.field}>
              <span>Anything else? (optional)</span>
              <textarea rows={2} value={answers.comments} onChange={(event) => setAnswers({ ...answers, comments: event.target.value })} />
            </label>

            <button className={styles.primary} type="button" disabled={status === "submitting" || score < 1} onClick={() => void submit()}>
              {status === "submitting" ? "Sending…" : "Send feedback"}
            </button>
          </>
        )}
      </div>
    </main>
  );
}
