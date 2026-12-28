"use client";
import { useRef, useState } from "react";
import { MessageSquarePlus, Trash2, X } from "lucide-react";
import {
  areas,
  skills,
  type SavedReview,
  describeMoment,
  reviewText,
  type Moment,
  type Review,
} from "./review";
import css from "./studio.module.css";

export function Feedback({
  moment,
  entries,
  pause,
  update,
  busy,
  learning,
  sourceSkill,
  onSkill,
}: {
  moment: Moment;
  entries: Review[];
  pause: () => void;
  update: (entries: Review[], skill?: string) => void;
  busy: boolean;
  learning: boolean;
  sourceSkill: string;
  onSkill: (skill: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [status, setStatus] = useState("");
  const [manual, setManual] = useState(false);
  const [note, setNote] = useState("");
  const [score, setScore] = useState("");
  const [category, setCategory] = useState("Overall edit");
  const [skill, setSkill] = useState(sourceSkill);
  const [account, setAccount] = useState<SavedReview[]>([]);
  const [syncing, sync] = useState(false);
  const all = [...entries, ...account.map((row) => row.review)];
  const requestId = useRef(new Map<string, string>());
  async function remote(method: "GET" | "POST" | "DELETE", row?: SavedReview) {
    sync(true);
    try {
      const res = await fetch("/api/edit/reviews", {
        method,
        cache: "no-store",
        signal: AbortSignal.timeout(8000),
        headers: { "Content-Type": "application/json" },
        body: row
          ? JSON.stringify({
              id: row.id,
              review: method === "POST" ? row.review : undefined,
            })
          : undefined,
      });
      if (!res.ok) throw Error();
      if (!row) setAccount(await res.json());
      else if (method === "POST") {
        setAccount((prev) =>
          [row, ...prev.filter((r) => r.id !== row.id)].slice(0, 60),
        );
        setStatus("Saved to your account.");
      } else {
        setAccount((prev) => prev.filter((r) => r.id !== row.id));
        setStatus("Removed from Riv’s memory.");
      }
      setManual(false);
      return true;
    } catch {
      setStatus("Couldn’t sync with your account. Try again.");
      return false;
    } finally {
      sync(false);
    }
  }
  async function teach(review: Review) {
    const key = JSON.stringify(review);
    const id = requestId.current.get(key) || crypto.randomUUID();
    requestId.current.set(key, id);
    const ok = await remote("POST", { id, review });
    if (ok) requestId.current.delete(key);
    return ok;
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(reviewText(all));
      setStatus("Copied. Paste into the review chat.");
    } catch {
      setManual(true);
      setStatus("Select and copy your notes below.");
    }
  }
  return (
    <>
      <button
        aria-label="Feedback"
        disabled={busy}
        onClick={() => {
          pause();
          setStatus("");
          setManual(false);
          setSkill(sourceSkill);
          dialog.current?.showModal();
          void remote("GET");
        }}
      >
        <MessageSquarePlus />
        <span>Feedback</span>
        {all.length || null}
      </button>
      <dialog
        className={css.feedback}
        ref={dialog}
        aria-label="Edit feedback"
        onCancel={(e) => {
          if (syncing) e.preventDefault();
        }}
        onClose={() => {
          setNote("");
          setScore("");
        }}
      >
        <div>
          <strong>Review this moment</strong>
          <button
            disabled={syncing}
            aria-label="Close feedback"
            onClick={() => dialog.current?.close()}
          >
            <X />
          </button>
        </div>
        <time>{describeMoment(moment)}</time>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!note.trim() || !score || syncing) return;
            const review = {
              ...moment,
              category,
              skill,
              score: Number(score),
              note: note.trim(),
            };
            if (learning) {
              if (!(await teach(review))) return;
              if (skill !== sourceSkill) onSkill(skill);
            } else {
              update([...entries, review]);
              setStatus("Learning paused. Saved in this draft only.");
            }
            setNote("");
            setScore("");
            setManual(false);
          }}
        >
          <fieldset disabled={syncing}>
            <div>
              <select
                aria-label="Review area"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {areas.map((area) => (
                  <option key={area}>{area}</option>
                ))}
              </select>
              <select
                aria-label="Source skill"
                value={skill}
                onChange={(e) => setSkill(e.target.value)}
              >
                <option value="">Skill unknown</option>
                {skills.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </div>
            <fieldset>
              <legend>Quality · 1 poor to 5 excellent</legend>
              <div>
                {[1, 2, 3, 4, 5].map((n) => (
                  <label key={n}>
                    <input
                      type="radio"
                      name="score"
                      value={n}
                      checked={score === String(n)}
                      onChange={(e) => setScore(e.target.value)}
                    />
                    {n}
                  </label>
                ))}
              </div>
            </fieldset>
            <textarea
              rows={3}
              maxLength={1200}
              aria-label="Review note"
              placeholder="What worked or felt off? What should Riv do here?"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <div>
              <button
                className={css.primary}
                disabled={syncing || !score || !note.trim()}
              >
                Save note
              </button>
              <button
                type="button"
                disabled={!all.length || syncing}
                onClick={copy}
              >
                Copy saved notes ({all.length})
              </button>
            </div>
          </fieldset>
        </form>
        <p>
          {learning
            ? "New notes sync to your account. Riv uses relevant creative feedback on future requests. Bugs, interface and export reports stay out of suggestions."
            : "Learning is paused. New notes stay in this draft."}
        </p>
        <div role="status">{status}</div>
        {manual && (
          <textarea
            readOnly
            aria-label="Saved notes"
            onFocus={(e) => e.target.select()}
            value={reviewText(all)}
          />
        )}
        {account.length > 0 && <h3>Recent account notes · all projects</h3>}
        {account.map((row) => (
          <article key={row.id}>
            <div>
              <time>{describeMoment(row.review)}</time>
              <button
                disabled={syncing}
                aria-label={"Forget " + row.review.category + " note"}
                onClick={() => void remote("DELETE", row)}
              >
                <Trash2 />
              </button>
            </div>
            {row.review.skill} · {row.review.category} · {row.review.score}/5 —{" "}
            {row.review.note}
          </article>
        ))}
        {entries.length > 0 && <h3>Only in this draft</h3>}
        {entries.map((entry, index) => (
          <article key={index}>
            <div>
              <time>{describeMoment(entry)}</time>
              {learning && (
                <button
                  disabled={syncing}
                  onClick={async () => {
                    if (await teach(entry))
                      update(
                        entries.filter((_, i) => i !== index),
                        entry.skill,
                      );
                  }}
                >
                  Teach Riv
                </button>
              )}
              <button
                disabled={syncing}
                aria-label={"Delete note " + (index + 1)}
                onClick={() => {
                  update(entries.filter((_, i) => i !== index));
                  setStatus("Note removed.");
                  setManual(false);
                }}
              >
                <Trash2 />
              </button>
            </div>
            {entry.category} · {entry.score}/5 — {entry.note}
          </article>
        ))}
      </dialog>
    </>
  );
}
