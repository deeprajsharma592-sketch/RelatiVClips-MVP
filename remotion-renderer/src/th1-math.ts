export type TH1Layout = "face" | "dark" | "light" | "bubble" | "split" | "insert";
export type TH1Beat = {
  t: number;
  kind: string;
  action: string;
  key: string;
  labels: string[];
  asset: string | null;
};
export type TH1Run = {
  t0: number;
  t1: number;
  layout: TH1Layout;
  title: string;
  beats: TH1Beat[];
};
export type TH1Word = { text: string; start: number; end: number };

export type TH1Sprite =
  | "paper" | "phone" | "brain" | "ledger" | "shield" | "voice"
  | "person" | "box" | "clock" | "check" | "chat" | "warning"
  | "money" | "layers" | "calendar";

export const TH1_SPRITES: readonly TH1Sprite[] = [
  "paper", "phone", "brain", "ledger", "shield", "voice",
  "person", "box", "clock", "check", "chat", "warning",
  "money", "layers", "calendar",
];
export const TH1_SPRITE_COLS = 5;
export const TH1_SPRITE_FRAMES = 20;

function spriteFromText(text: string, kind: string): TH1Sprite | null {
  if (/phone|calls?\b/.test(text)) return "phone";
  if (/privacy|secure|private|shield|trust/.test(text)) return "shield";
  if (/memory|recall|brain/.test(text)) return "brain";
  if (/voice|speech|talking|audio|microphone|\bmic\b/.test(text)) return "voice";
  if (/chat|talk|message|conversation|said|text|inbox|whatsapp|\bdm\b|feedback|review|rating|survey/.test(text)) return "chat";
  if (/lost|forgot|forget|miss|fail|risk|problem|warning|error|late/.test(text)) return "warning";
  if (/promise|commit|done|confirm|complete|kept|fulfil|resolved|agree|success/.test(text)) return "check";
  if (/paper|document|records?\b|invoice|receipt|form\b/.test(text)) return "paper";
  if (/ledger|book|register|system/.test(text)) return "ledger";
  if (/deliver|ship|dispatch|truck|order|product|box|parcel|package/.test(text)) return "box";
  if (/person|client|customer|people|audience|buyer|user|team|shop/.test(text) || kind === "audience") return "person";
  if (/money|pay|cost|price|revenue|cash|bill|income|budget/.test(text)) return "money";
  if (/time|hour|minute|delay|wait|clock/.test(text)) return "clock";
  if (/date|calendar|day|tomorrow|schedule|week|month|deadline/.test(text) || kind === "calendar") return "calendar";
  if (/track|list|task|note/.test(text)) return "paper";
  return null;
}

// Pick the 3D icon that best represents a board label, then fall back to the
// run title so a product name (e.g. "YETA") inherits the mechanism it belongs to.
export function th1Sprite(label: string, kind = "", title = ""): TH1Sprite {
  const own = spriteFromText(label.toLowerCase(), kind);
  if (own) return own;
  const context = title.toLowerCase();
  if (/ledger|book|register/.test(context)) return "ledger";
  if (/privacy|secure|shield/.test(context)) return "shield";
  if (/\bvoice\b|speech|microphone/.test(context)) return "voice";
  if (/deliver|ship|truck|parcel|package/.test(context)) return "box";
  if (/paper|receipt|invoice/.test(context)) return "paper";
  if (/money|pay|price|cost|revenue/.test(context)) return "money";
  if (/memory|recall/.test(context)) return "brain";
  if (/phone|\bcall/.test(context)) return "phone";
  return "layers";
}

// The baked sheets hold 20 rotation frames (tilted lag -> settled pose).
// Frame is a pure function of elapsed source time so seeks are deterministic.
export function th1SpriteFrame(elapsed: number, settle = 0.82) {
  const p = Math.min(1, Math.max(0, elapsed / settle));
  const eased = 1 - Math.pow(1 - p, 3);
  return Math.round(eased * (TH1_SPRITE_FRAMES - 1));
}
export type TH1Plan = {
  style: "TH1";
  variant: "A" | "B";
  runs: TH1Run[];
  words: TH1Word[];
  matted?: boolean;
  focus?: { x: number; y: number };
};

export const easeOut = (n: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, n)), 4);

// A change in framing or focus must not rewind the underlying shot. A new
// occurrence after a different shot starts its own pretrimmed source clock.
export function th1Shot(plan: TH1Plan, frame: number, fps: number, urls?: Record<string, string>) {
  let asset: string | null = null;
  let from = 0;
  for (const run of plan.runs) {
    if (frame < Math.round(run.t0 * fps)) break;
    for (const beat of run.beats) {
      const at = Math.round(beat.t * fps);
      if (at > frame) break;
      if (beat.asset !== asset) {
        asset = beat.asset;
        from = at;
      }
    }
    if (frame < Math.round(run.t1 * fps)) {
      const src = asset && urls && Object.hasOwn(urls, asset) ? urls[asset] : null;
      const needsMedia = asset || ["bubble", "split", "insert"].includes(run.layout);
      const layout = needsMedia && !src ? "face" : run.layout;
      return {run, from, asset, src, layout};
    }
  }
  return null;
}

export function th1Captions(plan: TH1Plan) {
  const captions: TH1Word[] = [];
  for (const run of plan.runs) {
    const words = plan.words.filter(w => w.start >= run.t0 && w.start < run.t1);
    let count = 0;
    for (const word of words) {
      const last = captions.at(-1);
      const join = count && count < 3 && last && word.start - last.end < 0.28 &&
        last.text.length + word.text.length < 24 && !/[.!?,;:]$/.test(last.text);
      if (join) {
        last.text += " " + word.text;
        last.end = word.end;
        count++;
      } else {
        captions.push({...word});
        count = 1;
      }
    }
  }
  // Maintain speech continuity through short inter-word gaps, never across a pause.
  return captions.map((caption, i) => ({
    ...caption,
    end: Math.min(captions[i + 1]?.start ?? Infinity, caption.end + 0.14),
  }));
}

export function titleLines(title: string) {
  const words = title.trim().split(/\s+/);
  if (words.length < 2) return ["", title.trim()];
  let score = Infinity;
  let lines = ["", ""];
  for (let i = 1; i < words.length; i++) {
    const upper = words.slice(0, i).join(" ");
    const lower = words.slice(i).join(" ");
    const cost = Math.abs(upper.length - 1.25 * lower.length)
      + (/^(a|an|the|is|of|and|to)$/i.test(words[i - 1]) ? 5 : 0);
    if (cost < score) {
      lines = [upper, lower];
      score = cost;
    }
  }
  return lines;
}
