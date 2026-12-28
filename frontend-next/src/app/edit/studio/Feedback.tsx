import { useRef, useState } from "react";
import { MessageSquarePlus, Trash2, X } from "lucide-react";
import { describeMoment, reviewText, type Moment, type Review } from "./review";
import css from "./studio.module.css";

export function Feedback({
  moment,
  entries,
  pause,
  update,
  busy,
}: {
  moment: Moment;
  entries: Review[];
  pause: () => void;
  update: (entries: Review[]) => void;
  busy: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [status, setStatus] = useState("");
  const [manual, setManual] = useState(false);
  const [note, setNote] = useState("");
  const [score, setScore] = useState("");
  const [category, setCategory] = useState("Overall edit");
  const [skill, setSkill] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(reviewText(entries));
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
          dialog.current?.showModal();
        }}
      >
        <MessageSquarePlus />
        <span>Feedback</span>
        {entries.length || null}
      </button>
      <dialog
        className={css.feedback}
        ref={dialog}
        aria-label="Edit feedback"
        onClose={() => {
          setNote("");
          setScore("");
        }}
      >
        <div>
          <strong>Review this moment</strong>
          <button
            aria-label="Close feedback"
            onClick={() => dialog.current?.close()}
          >
            <X />
          </button>
        </div>
        <time>{describeMoment(moment)}</time>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!note.trim() || !score) return;
            update([
              ...entries,
              {
                ...moment,
                category,
                skill,
                score: Number(score),
                note: note.trim(),
              },
            ]);
            setStatus("Note added to this draft.");
            setNote("");
            setScore("");
            setManual(false);
          }}
        >
          <div>
            <select
              aria-label="Review area"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              {[
                "Overall edit",
                "Hook & story",
                "Pacing",
                "Visual relevance",
                "Motion graphics",
                "Voice & audio",
                "Captions",
                "Riv response",
                "Interface clarity",
                "Export",
                "Bug",
              ].map((area) => (
                <option key={area}>{area}</option>
              ))}
            </select>
            <select
              aria-label="Source skill"
              value={skill}
              onChange={(e) => setSkill(e.target.value)}
            >
              <option value="">Skill unknown</option>
              {["TH1", "TH2", "TH3", "Faceless"].map((s) => (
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
            <button className={css.primary} disabled={!score || !note.trim()}>
              Save note
            </button>
            <button type="button" disabled={!entries.length} onClick={copy}>
              Copy saved notes ({entries.length})
            </button>
          </div>
        </form>
        <p>
          Saved in this browser only. Paste the notes into chat to share. Riv
          won’t learn from them automatically.
        </p>
        <div role="status">{status}</div>
        {manual && (
          <textarea
            readOnly
            aria-label="Saved notes"
            onFocus={(e) => e.target.select()}
            value={reviewText(entries)}
          />
        )}
        {entries.map((entry, index) => (
          <article key={index}>
            <div>
              <time>{describeMoment(entry)}</time>
              <button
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
