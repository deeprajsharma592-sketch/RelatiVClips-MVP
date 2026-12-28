"use client";

import { skills } from "./review";
import { effects } from "./motion";
import {
  evidence,
  projectTypes,
  resetTaste,
  setChoice,
  type Choice,
  type ProjectType,
  type Taste,
} from "./taste";
import css from "./studio.module.css";

type Props = {
  taste: Taste;
  updateTaste: (next: Taste) => void;
  brief: string;
  onBrief: (brief: string) => void;
  type?: ProjectType;
  onType: (type: ProjectType) => void;
  locked: boolean;
  reviewSkill?: string;
  setReviewSkill?: (s: string) => void;
};

export function TastePanel({
  taste,
  updateTaste,
  brief,
  onBrief,
  type = "general",
  onType,
  locked,
  reviewSkill,
  setReviewSkill,
}: Props) {
  const rows = evidence(taste, type);
  const enabled = taste.enabled !== false;
  return (
    <details className={css.taste}>
      <summary>My taste &amp; project notes</summary>
      <label>
        Only this project
        <input
          aria-label="Project notes"
          value={brief}
          maxLength={1200}
          disabled={locked}
          onChange={(e) => onBrief(e.target.value)}
        />
      </label>
      <label>
        Across projects on this device
        <input
          aria-label="My taste"
          value={taste.note}
          maxLength={420}
          placeholder="Quiet transitions, warm titles…"
          onChange={(e) => updateTaste({ ...taste, note: e.target.value })}
        />
      </label>
      <label>
        <input
          type="checkbox"
          checked={enabled}
          onChange={(e) => updateTaste({ ...taste, enabled: e.target.checked })}
        />{" "}
        Use and learn motion preferences and review notes
      </label>
      {setReviewSkill && (
        <label>
          Feedback to use
          <select
            aria-label="Feedback to use"
            disabled={locked}
            value={reviewSkill}
            onChange={(e) => setReviewSkill(e.target.value)}
          >
            <option value="">General</option>
            {skills.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      )}
      {!enabled && <p>Learning is paused. Only project notes apply.</p>}
      <label>
        Project type{" "}
        <select
          disabled={locked}
          value={type}
          onChange={(e) => onType(e.target.value as ProjectType)}
        >
          {Object.entries(projectTypes).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <p>
        Riv learns separately for each type from your last 12 decisions per
        effect. A pattern needs a lead of three and at least two thirds of the
        votes.
      </p>
      {rows.map(
        ({
          effect,
          added,
          removed,
          accepted,
          declined,
          prior,
          choice,
          learned,
        }) => (
          <div
            key={effect}
            style={{ borderTop: "var(--edge)", paddingBlock: 8 }}
          >
            <strong>{effects[effect]}</strong>
            <div style={{ fontVariantNumeric: "tabular-nums" }}>
              {added + removed > 0 && (
                <div>
                  {added} added · {removed} removed
                </div>
              )}
              {accepted + declined > 0 && (
                <div>
                  {accepted} accepted · {declined} declined
                </div>
              )}
              {!!prior && (
                <div>
                  Earlier score {prior > 0 ? "+" : ""}
                  {prior}
                </div>
              )}
            </div>
            <div
              style={{
                display: "flex",
                gap: 8,
                flexWrap: "wrap",
                marginTop: 6,
              }}
            >
              <select
                aria-label={effects[effect] + " preference"}
                value={choice ?? ""}
                onChange={(e) =>
                  updateTaste(
                    setChoice(
                      taste,
                      type,
                      effect,
                      (e.target.value as Choice) || undefined,
                    ),
                  )
                }
              >
                <option value="">Auto · {learned ?? "undecided"}</option>
                <option value="prefer">Prefer</option>
                <option value="avoid">Avoid</option>
              </select>
              <button
                type="button"
                aria-label={"Forget " + effects[effect]}
                onClick={() => updateTaste(resetTaste(taste, type, effect))}
              >
                Forget
              </button>
            </div>
          </div>
        ),
      )}
      {rows.length > 0 && (
        <button
          type="button"
          onClick={() => updateTaste(resetTaste(taste, type))}
        >
          Reset this type
        </button>
      )}
      <button
        type="button"
        onClick={() => {
          if (
            window.confirm(
              "Forget your saved note and motion choices for all project types? Project notes will stay.",
            )
          ) {
            updateTaste({ note: "", votes: {}, enabled });
          }
        }}
      >
        Forget preferences
      </button>
    </details>
  );
}
