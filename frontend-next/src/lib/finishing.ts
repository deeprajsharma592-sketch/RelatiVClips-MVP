export type FinishingKey = "copyright" | "outro" | "tail";

export function readFinishing(owner: string | undefined, key: FinishingKey, fallback: boolean) {
  if (!owner) return fallback;
  try {
    const saved = localStorage.getItem(`relativ:finishing:${owner}:${key}`);
    return saved === "true" ? true : saved === "false" ? false : fallback;
  } catch {
    return fallback;
  }
}

export function saveFinishing(owner: string | undefined, key: FinishingKey, value: boolean) {
  if (!owner) return;
  try {
    localStorage.setItem(`relativ:finishing:${owner}:${key}`, String(value));
  } catch {
    // The switch still works for this form when storage is blocked.
  }
}
