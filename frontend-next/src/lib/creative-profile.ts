export const choices = {
  font: ["modern", "editorial", "display"],
  texture: ["none", "paper", "grain", "grid"],
  pace: ["slow", "balanced", "fast"],
  sound: ["off", "soft", "full"],
};

export type Reference = {
  id: string;
  name: string;
  family: string;
  motion: string;
  intent: string;
  keywords: string[];
  direction: string;
  duration: number;
  color: string;
  sound: string;
};
export type Cue = {
  id: string;
  start: number;
  end: number;
  color: string;
  text: string;
  sound: string;
};
export const defaults = {
  motion: "auto",
  pace: "balanced",
  font: "modern",
  texture: "none",
  sound: "soft",
  color: "#4266ef",
};
export type Profile = typeof defaults;
export function savedProfile(owner: string, library: Reference[]): Profile {
  const profile = { ...defaults };
  try {
    const raw = JSON.parse(localStorage.getItem("riv:look:" + owner) || "{}");
    for (const key of Object.keys(choices) as (keyof typeof choices)[]) {
      if (choices[key].includes(raw[key])) profile[key] = raw[key];
    }
    if (typeof raw.color === "string" && /^#[a-f0-9]{6}$/i.test(raw.color)) {
      profile.color = raw.color;
    }
    if (raw.motion === "off" || library.some((r) => r.id === raw.motion)) {
      profile.motion = raw.motion;
    }
  } catch {
    // Storage may be blocked or contain a corrupt profile.
  }
  return profile;
}

export function searchReferences(library: Reference[], query: string) {
  const terms = query.toLowerCase().trim().split(/\s+/);
  return library.filter((r) => {
    const text = [r.name, r.intent, r.direction, ...r.keywords].join(" ").toLowerCase();
    return terms.every((term) => text.includes(term));
  });
}

export function reviseCue(
  cues: Cue[],
  index: number,
  delta: number,
  duration: number,
  color: string,
  ref: Reference,
) {
  const current = cues[index];
  const start = +(current.start + delta).toFixed(4),
    end = +(current.end + delta).toFixed(4);
  if (
    !Number.isFinite(delta) ||
    start < (cues[index - 1]?.end ?? 0) ||
    end > (cues[index + 1]?.start ?? duration)
  )
    throw Error(
      "This move would overlap another animation or leave the recording.",
    );
  return cues.map((c, i) =>
    i !== index
      ? c
      : {
          ...c,
          start,
          end,
          color,
          id: ref.id,
          sound: c.sound === "none" ? "none" : ref.sound,
        },
  );
}
