import { lengthOf, revise, type Shot } from "./cut";
import { effects, type Effect } from "./motion";
import {
  evidence,
  projectTypes,
  type ProjectType,
  type Taste,
} from "./taste";

export type ReelDirection = {
  name: string;
  detail: string;
  shots: Shot[];
};

type FootageEffect = "push" | "focus" | "cinematic" | "kinetic";

const FOOTAGE_EFFECTS = new Set<Effect>([
  "push",
  "focus",
  "cinematic",
  "kinetic",
]);

const UNIVERSAL_EFFECTS: readonly ("push" | "focus" | "cinematic")[] = [
  "push",
  "focus",
  "cinematic",
];

const PROJECT_EFFECT_AFFINITY: Record<
  ProjectType,
  Record<FootageEffect, number>
> = {
  general: { push: 18, focus: 15, cinematic: 12, kinetic: 13 },
  interview: { push: 22, focus: 14, cinematic: 8, kinetic: 12 },
  tutorial: { push: 20, focus: 17, cinematic: 7, kinetic: 16 },
  promo: { push: 13, focus: 21, cinematic: 18, kinetic: 19 },
  story: { push: 16, focus: 11, cinematic: 23, kinetic: 12 },
  gaming: { push: 17, focus: 21, cinematic: 12, kinetic: 18 },
};

const AVOID_NOTE_PATTERNS: Record<FootageEffect, RegExp> = {
  push: /\b(?:avoid|no|skip|without|never|hate|stop)\s+(?:the\s+)?(?:slow\s+)?push\b/i,
  focus:
    /\b(?:avoid|no|skip|without|never|hate|stop)\s+(?:the\s+)?(?:focus(?:\s+pull)?|blur(?:ry)?)\b/i,
  cinematic:
    /\b(?:avoid|no|skip|without|never|hate|stop)\s+(?:the\s+)?(?:cinematic(?:\s+drift)?|letterbox|matte)\b/i,
  kinetic:
    /\b(?:avoid|no|skip|without|never|hate|stop)\s+(?:the\s+)?kinetic(?:\s+titles?)?\b/i,
};

const PREFER_NOTE_PATTERNS: Record<FootageEffect, RegExp> = {
  push: /\b(?:push|steady|smooth|subtle|gentle|calm|quiet|minimal|clean)\b/i,
  focus: /\b(?:focus|crisp|reveal|sharp|punchy|emphasis|product)\b/i,
  cinematic: /\b(?:cinematic|film|filmic|moody|warm|dramatic|drift|letterbox)\b/i,
  kinetic: /\b(?:kinetic|bold\s+titles?|animated\s+titles?|headline)\b/i,
};

const RESTRAINT_NOTE_PATTERN =
  /\b(?:quiet|minimal|subtle|light|gentle|restrained|clean|simple|calm)\b/i;

type TasteSignals = {
  avoided: Set<FootageEffect>;
  boost: Record<FootageEffect, number>;
  preferRestraint: boolean;
};

type Candidate = {
  name: string;
  detail: string;
  shots: Shot[];
  primary: FootageEffect;
  score: number;
  order: number;
};

function isValidShot(shot: Shot): boolean {
  return (
    Number.isFinite(shot.start) &&
    Number.isFinite(shot.end) &&
    lengthOf(shot) >= 0.1 &&
    Number.isFinite(shot.zoom) &&
    shot.zoom >= 1 &&
    shot.zoom <= 2 &&
    typeof shot.title === "string" &&
    shot.title.length <= 80 &&
    typeof shot.muted === "boolean"
  );
}

function isUnstyledFootage(shot: Shot): boolean {
  return shot.camera === undefined && (!shot.effect || shot.effect === "none");
}

function isFootageEditable(shot: Shot): boolean {
  if (shot.camera !== undefined) return false;
  if (!shot.effect || shot.effect === "none") return true;
  return FOOTAGE_EFFECTS.has(shot.effect);
}

function isFootageEffect(effect: Effect): effect is FootageEffect {
  return FOOTAGE_EFFECTS.has(effect);
}

function analyzeTaste(taste: Taste, projectType: ProjectType): TasteSignals {
  const avoided = new Set<FootageEffect>();
  const explicitPreferred = new Set<FootageEffect>();
  const boost: Record<FootageEffect, number> = {
    push: 0,
    focus: 0,
    cinematic: 0,
    kinetic: 0,
  };

  if (taste.enabled === false) {
    return { avoided, boost, preferRestraint: false };
  }

  for (const row of evidence(taste, projectType)) {
    if (!isFootageEffect(row.effect)) continue;
    const decision = row.choice ?? row.learned;
    if (decision === "avoid") {
      avoided.add(row.effect);
      continue;
    }
    if (decision === "prefer") {
      if (row.choice === "prefer") explicitPreferred.add(row.effect);
      boost[row.effect] += row.choice === "prefer" ? 40 : 28;
      continue;
    }
    const net =
      row.prior + row.added + row.accepted - row.removed - row.declined;
    if (net !== 0) {
      boost[row.effect] += Math.max(-6, Math.min(6, net * 2));
    }
  }

  const note = taste.note.trim();
  let preferRestraint = false;
  if (note) {
    for (const effect of Object.keys(AVOID_NOTE_PATTERNS) as FootageEffect[]) {
      if (
        !explicitPreferred.has(effect) &&
        AVOID_NOTE_PATTERNS[effect].test(note)
      ) {
        avoided.add(effect);
      }
    }
    for (const effect of Object.keys(PREFER_NOTE_PATTERNS) as FootageEffect[]) {
      if (!avoided.has(effect) && PREFER_NOTE_PATTERNS[effect].test(note)) {
        boost[effect] += effect === "push" ? 14 : 20;
      }
    }
    preferRestraint = RESTRAINT_NOTE_PATTERN.test(note);
  }

  return { avoided, boost, preferRestraint };
}

function applyEffects(
  base: Shot[],
  updates: Map<number, FootageEffect>,
): Shot[] | null {
  let next = base;
  let changed = false;
  for (const [index, effect] of updates) {
    if (next[index].effect === effect) continue;
    next = revise(next, index, { effect });
    changed = true;
  }
  return changed ? next : null;
}

function signatureOf(shots: Shot[]): string {
  return shots.map((shot) => shot.effect ?? "none").join("|");
}

/**
 * Pure local proposal engine that produces up to 3 distinct, conservative,
 * footage-preserving edit directions over the same whole timeline.
 */
export function reelDirections(
  base: Shot[],
  projectType: ProjectType,
  taste: Taste,
): { name: string; detail: string; shots: Shot[] }[] {
  if (!base.length) return [];

  const safeType: ProjectType = Object.hasOwn(projectTypes, projectType)
    ? projectType
    : "general";
  const signals = analyzeTaste(taste, safeType);

  const validIndices = base
    .map((shot, index) => (isValidShot(shot) ? index : -1))
    .filter((index) => index >= 0);
  if (!validIndices.length) return [];

  const unstyledIndices = validIndices.filter((index) =>
    isUnstyledFootage(base[index]),
  );
  const editableIndices =
    unstyledIndices.length > 0
      ? unstyledIndices
      : validIndices.filter((index) => isFootageEditable(base[index]));
  if (!editableIndices.length) return [];

  const effectScore = (effect: FootageEffect): number =>
    PROJECT_EFFECT_AFFINITY[safeType][effect] + signals.boost[effect];

  const allowed = (effect: FootageEffect): boolean =>
    !signals.avoided.has(effect);

  const singleEditable = editableIndices.length === 1;
  const titledEditable = editableIndices.filter(
    (index) => base[index].title.trim().length > 0,
  );

  const candidates: Candidate[] = [];
  let order = 0;

  function addCandidate(
    name: string,
    detail: string,
    primary: FootageEffect,
    updates: Map<number, FootageEffect>,
    bonus: number,
  ) {
    if (!updates.size) return;
    for (const effect of updates.values()) {
      if (!allowed(effect)) return;
    }
    const shots = applyEffects(base, updates);
    if (!shots) return;
    if (unstyledIndices.length === 0) {
      for (const index of editableIndices) {
        const effect = shots[index].effect;
        if (effect && isFootageEffect(effect) && !allowed(effect)) return;
      }
    }
    let total = 0;
    for (const effect of updates.values()) {
      total += effectScore(effect);
    }
    const score = total / updates.size + bonus;
    candidates.push({ name, detail, shots, primary, score, order: order++ });
  }

  // 1. Steady push
  if (allowed("push")) {
    const updates = new Map<number, FootageEffect>(
      editableIndices.map((index) => [index, "push"]),
    );
    const bonus =
      (safeType === "interview"
        ? 4
        : safeType === "tutorial"
          ? 3
          : safeType === "general"
            ? 2
            : 0) + (signals.preferRestraint ? 2 : 0);
    addCandidate(
      "Steady push",
      singleEditable
        ? "Applies a gentle slow push to your footage while keeping timing, titles, and audio intact."
        : "Applies a steady slow push across your timeline while keeping edits, timing, titles, and audio intact.",
      "push",
      updates,
      bonus,
    );
  }

  // 2. Focus pull
  if (allowed("focus")) {
    const updates = new Map<number, FootageEffect>(
      editableIndices.map((index) => [index, "focus"]),
    );
    const bonus =
      safeType === "promo" || safeType === "gaming"
        ? 3
        : safeType === "tutorial"
          ? 1
          : 0;
    addCandidate(
      "Focus pull",
      singleEditable
        ? "Opens with a soft focus pull that settles cleanly onto your original footage."
        : "Adds a crisp focus pull at each shot entry while preserving your footage, timing, and audio.",
      "focus",
      updates,
      bonus,
    );
  }

  // 3. Cinematic drift
  if (allowed("cinematic")) {
    const updates = new Map<number, FootageEffect>(
      editableIndices.map((index) => [index, "cinematic"]),
    );
    const bonus = safeType === "story" ? 4 : safeType === "promo" ? 2 : 0;
    addCandidate(
      "Cinematic drift",
      singleEditable
        ? "Frames your footage with a subtle tracking drift and warm matte while keeping timing and audio intact."
        : "Brings subtle cinematic drift and warm framing across the timeline without altering timing or audio.",
      "cinematic",
      updates,
      bonus,
    );
  }

  // 4. Multi-shot cadences (only when 2+ editable footage shots exist)
  if (editableIndices.length >= 2) {
    if (allowed("focus") && allowed("push")) {
      const updates = new Map<number, FootageEffect>();
      const mid = Math.floor(editableIndices.length / 2);
      editableIndices.forEach((index, pos) => {
        const isAnchor = pos === 0 || (editableIndices.length >= 4 && pos === mid);
        updates.set(index, isAnchor ? "focus" : "push");
      });
      const bonus =
        safeType === "tutorial" || safeType === "promo" || safeType === "gaming"
          ? 3
          : safeType === "general"
            ? 2
            : 1;
      addCandidate(
        "Paced rhythm",
        "Opens with a focus pull and carries momentum with slow pushes across the remaining shots.",
        "focus",
        updates,
        bonus,
      );
    }

    if (allowed("cinematic") && allowed("push")) {
      const updates = new Map<number, FootageEffect>();
      const last = editableIndices.length - 1;
      editableIndices.forEach((index, pos) => {
        const useCinematic =
          editableIndices.length === 2 ? pos === last : pos === 0 || pos === last;
        updates.set(index, useCinematic ? "cinematic" : "push");
      });
      const bonus = safeType === "story" ? 4 : safeType === "promo" ? 2 : 0;
      addCandidate(
        "Cinematic arc",
        "Frames key beats with cinematic drift while keeping middle shots steady with a slow push.",
        "cinematic",
        updates,
        bonus,
      );
    }

    if (allowed("focus") && allowed("cinematic")) {
      const updates = new Map<number, FootageEffect>();
      const last = editableIndices.length - 1;
      editableIndices.forEach((index, pos) => {
        updates.set(index, pos === last ? "cinematic" : "focus");
      });
      const bonus =
        safeType === "promo"
          ? 3
          : safeType === "gaming" || safeType === "story"
            ? 2
            : 0;
      addCandidate(
        "Focus to drift",
        "Leads with crisp focus pulls and settles into cinematic drift on the closing shot.",
        "focus",
        updates,
        bonus,
      );
    }

    // Ultra-conservative bookend accent (also guarantees a distinct 2nd option when 2 effects are avoided)
    const allowedUniversal = UNIVERSAL_EFFECTS.filter((effect) =>
      allowed(effect),
    ).sort((a, b) => effectScore(b) - effectScore(a));
    const lead = allowedUniversal[0];
    if (lead) {
      const updates = new Map<number, FootageEffect>();
      updates.set(editableIndices[0], lead);
      if (editableIndices.length >= 3) {
        updates.set(editableIndices[editableIndices.length - 1], lead);
      }
      const bonus = signals.preferRestraint ? 6 : -2;
      addCandidate(
        "Light accent",
        `Adds ${effects[lead].toLowerCase()} only on key beats and leaves the rest of the timeline untouched.`,
        lead,
        updates,
        bonus,
      );
    }
  }

  // 5. Kinetic titles (only when existing titles are present on editable shots)
  if (allowed("kinetic") && titledEditable.length > 0) {
    const updates = new Map<number, FootageEffect>(
      titledEditable.map((index) => [index, "kinetic"]),
    );
    const bonus =
      safeType === "promo" || safeType === "tutorial" || safeType === "gaming"
        ? 2
        : 0;
    addCandidate(
      "Kinetic titles",
      "Animates your existing scene titles over original footage without altering untitled shots or timing.",
      "kinetic",
      updates,
      bonus,
    );
  }

  // Sort deterministically by score descending, then definition order.
  candidates.sort((a, b) => b.score - a.score || a.order - b.order);

  // Deduplicate identical timelines, keeping the highest-scored representative.
  const unique: Candidate[] = [];
  const seenSignatures = new Set<string>();
  for (const candidate of candidates) {
    const sig = signatureOf(candidate.shots);
    if (seenSignatures.has(sig)) continue;
    seenSignatures.add(sig);
    unique.push(candidate);
  }

  // Select up to 3 options, preferring distinct primary effects first for variety.
  const selected: Candidate[] = [];
  const usedPrimary = new Set<FootageEffect>();
  for (const candidate of unique) {
    if (selected.length >= 3) break;
    if (usedPrimary.has(candidate.primary)) continue;
    usedPrimary.add(candidate.primary);
    selected.push(candidate);
  }
  for (const candidate of unique) {
    if (selected.length >= 3) break;
    if (selected.includes(candidate)) continue;
    selected.push(candidate);
  }

  selected.sort((a, b) => b.score - a.score || a.order - b.order);

  return selected.map(({ name, detail, shots }) => ({ name, detail, shots }));
}
