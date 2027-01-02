/**
 * Adaptive, multilingual-safe typography helper mirroring
 * `backend/pipeline/unified_edit/surfaces.py`.
 *
 * Covers long Latin strings, Hindi/Devanagari (with combining matras, halant
 * conjuncts, ZWJ/ZWNJ, danda punctuation), and mixed Hinglish captions/titles.
 * Pure TypeScript with zero browser-global requirements so it runs identically
 * in browser preview, SSR, and Vitest.
 */

export type ScriptProfile = "latin" | "devanagari" | "mixed";
export type RunScript = "latin" | "devanagari";
export type PreviewFontRole = "sans" | "extrabold" | "display" | "serif_italic";

export const DEVANAGARI_PREVIEW_FONT_FAMILY = "RelatiVDevanagariBold";
export const LATIN_SANS_PREVIEW_FONT_FAMILY = "RelatiVInterBold";
export const LATIN_EXTRABOLD_PREVIEW_FONT_FAMILY = "RelatiVInterExtraBold";
export const LATIN_DISPLAY_PREVIEW_FONT_FAMILY = "RelatiVAnton";
export const LATIN_SERIF_ITALIC_PREVIEW_FONT_FAMILY = "RelatiVPlayfairItalic";

export const DEVANAGARI_LINE_HEIGHT = 1.38;
export const LATIN_SANS_LINE_HEIGHT = 1.16;
export const LATIN_SERIF_LINE_HEIGHT = 1.14;

const DEVANAGARI_RE = /[\u0900-\u097F\uA8E0-\uA8FF\u1CD0-\u1CFF\u{11B00}-\u{11B5F}]/u;
const LATIN_LETTER_RE = /[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]/;
const COMBINING_MARK_RE = /^\p{M}$/u;
const SOFT_BREAK_RE = /([-–—/_]+|\u200b)/;
const DEVANAGARI_VIRAMA = "\u094d";
const ZWNJ = "\u200c";
const ZWJ = "\u200d";

const ROLE_FAMILY: Record<PreviewFontRole, string> = {
  sans: LATIN_SANS_PREVIEW_FONT_FAMILY,
  extrabold: LATIN_EXTRABOLD_PREVIEW_FONT_FAMILY,
  display: LATIN_DISPLAY_PREVIEW_FONT_FAMILY,
  serif_italic: LATIN_SERIF_ITALIC_PREVIEW_FONT_FAMILY,
};

export interface TypographyRun {
  text: string;
  script: RunScript;
  fontFamily: string;
  fontStyle: "normal" | "italic";
  lang?: "hi";
}

export interface TextFitPlan {
  lines: string[];
  lineRuns: TypographyRun[][];
  fontSize: number;
  lineHeight: number;
  lineWidths: number[];
  totalHeight: number;
  maxWidth: number;
  scriptProfile: ScriptProfile;
  wrapped: boolean;
  truncated: false;
  overflow: boolean;
}

export type TextWidthMeasurer = (
  text: string,
  fontSize: number,
  role: PreviewFontRole,
) => number;

export interface FitTextOptions {
  text: string;
  baseSize: number;
  maxWidth: number;
  role?: PreviewFontRole;
  maxLines?: number;
  maxHeight?: number;
  minSize?: number;
  lineSpacing?: number;
  wrap?: boolean;
  measureWidth?: TextWidthMeasurer;
}

export function hasDevanagari(text: string): boolean {
  return DEVANAGARI_RE.test(text);
}

export function detectScriptProfile(text: string): ScriptProfile {
  const norm = text.normalize("NFC");
  const deva = DEVANAGARI_RE.test(norm);
  const latin = LATIN_LETTER_RE.test(norm);
  if (deva && latin) return "mixed";
  if (deva) return "devanagari";
  return "latin";
}

export function getLineHeightForText(
  text: string,
  role: PreviewFontRole = "sans",
  override?: number,
): number {
  if (override !== undefined && Number.isFinite(override) && override > 0) {
    return override;
  }
  if (hasDevanagari(text)) return DEVANAGARI_LINE_HEIGHT;
  return role === "serif_italic"
    ? LATIN_SERIF_LINE_HEIGHT
    : LATIN_SANS_LINE_HEIGHT;
}

export function buildPreviewFontStack(
  role: PreviewFontRole,
  script: ScriptProfile | RunScript = "latin",
): string {
  const latinFace = ROLE_FAMILY[role];
  const systemTail =
    role === "serif_italic"
      ? `Georgia, "Times New Roman", serif`
      : `var(--font-geist-sans, Inter, system-ui), sans-serif`;
  if (script === "devanagari") {
    return `"${DEVANAGARI_PREVIEW_FONT_FAMILY}", "${latinFace}", "Noto Sans Devanagari", "Kohinoor Devanagari", ${systemTail}`;
  }
  if (script === "mixed") {
    return `"${latinFace}", "${DEVANAGARI_PREVIEW_FONT_FAMILY}", "Noto Sans Devanagari", "Kohinoor Devanagari", ${systemTail}`;
  }
  return `"${latinFace}", ${systemTail}`;
}

/**
 * Split text into orthographic clusters that never break Devanagari matras,
 * combining marks, ZWJ/ZWNJ joiners, or virama-linked conjuncts.
 */
export function splitGraphemeClusters(text: string): string[] {
  const norm = text.normalize("NFC");
  if (!norm) return [];
  const codepoints = Array.from(norm);
  const clusters: string[] = [];
  let i = 0;

  while (i < codepoints.length) {
    let chunk = codepoints[i];
    i += 1;

    while (i < codepoints.length) {
      const ch = codepoints[i];
      const prev = codepoints[i - 1];
      const isMark = COMBINING_MARK_RE.test(ch);
      const isJoiner = ch === ZWNJ || ch === ZWJ;
      const followsVirama = prev === DEVANAGARI_VIRAMA;
      const followsJoiner = prev === ZWNJ || prev === ZWJ;
      if (
        isMark ||
        isJoiner ||
        ((followsVirama || followsJoiner) && DEVANAGARI_RE.test(ch))
      ) {
        chunk += ch;
        i += 1;
      } else {
        break;
      }
    }

    clusters.push(chunk);
  }
  return clusters;
}

function classifyCluster(cluster: string): "latin" | "devanagari" | "neutral" {
  if (DEVANAGARI_RE.test(cluster)) return "devanagari";
  if (LATIN_LETTER_RE.test(cluster)) return "latin";
  return "neutral";
}

/**
 * Split a line into contiguous script runs so Latin keeps its styled font
 * (e.g. Playfair Display Italic) and Devanagari uses upright Noto Sans Devanagari.
 */
export function splitScriptRuns(
  text: string,
  baseRole: PreviewFontRole = "sans",
): TypographyRun[] {
  const norm = text.normalize("NFC");
  if (!norm) return [];

  const profile = detectScriptProfile(norm);
  if (profile === "latin") {
    return [
      {
        text: norm,
        script: "latin",
        fontFamily: ROLE_FAMILY[baseRole],
        fontStyle: baseRole === "serif_italic" ? "italic" : "normal",
      },
    ];
  }
  if (profile === "devanagari") {
    return [
      {
        text: norm,
        script: "devanagari",
        fontFamily: DEVANAGARI_PREVIEW_FONT_FAMILY,
        fontStyle: "normal",
        lang: "hi",
      },
    ];
  }

  const clusters = splitGraphemeClusters(norm);
  const rawKinds = clusters.map(classifyCluster);
  const firstScript: RunScript =
    rawKinds.find((k): k is RunScript => k !== "neutral") ?? "latin";

  const runs: TypographyRun[] = [];
  let activeScript: RunScript = firstScript;
  let buffer = "";

  const flush = () => {
    if (!buffer) return;
    runs.push({
      text: buffer,
      script: activeScript,
      fontFamily:
        activeScript === "devanagari"
          ? DEVANAGARI_PREVIEW_FONT_FAMILY
          : ROLE_FAMILY[baseRole],
      fontStyle:
        activeScript === "latin" && baseRole === "serif_italic"
          ? "italic"
          : "normal",
      ...(activeScript === "devanagari" ? { lang: "hi" as const } : {}),
    });
    buffer = "";
  };

  for (let i = 0; i < clusters.length; i++) {
    const k = rawKinds[i];
    if (k === "neutral") {
      buffer += clusters[i];
      continue;
    }
    if (k !== activeScript && buffer) {
      flush();
    }
    activeScript = k;
    buffer += clusters[i];
  }
  flush();
  return runs;
}

/**
 * Deterministic width estimator used when browser Canvas measureText is
 * unavailable (SSR, Node, Vitest). Mirrors approximate glyph advances of our
 * bundled Inter / Playfair / Anton / Noto Sans Devanagari faces.
 */
export function estimateTextWidth(
  text: string,
  fontSize: number,
  role: PreviewFontRole = "sans",
): number {
  const norm = text.normalize("NFC");
  if (!norm || fontSize <= 0) return 0;

  const roleFactor =
    role === "display"
      ? 0.80
      : role === "extrabold"
        ? 1.04
        : role === "serif_italic"
          ? 0.94
          : 1.0;

  let em = 0;
  for (const ch of Array.from(norm)) {
    if (/\s/.test(ch)) {
      em += 0.27;
    } else if (COMBINING_MARK_RE.test(ch) || ch === ZWNJ || ch === ZWJ) {
      // Combining marks sit over/under base glyphs; short-i/matras add small width.
      em += ch === "\u093e" || ch === "\u093f" || ch === "\u0940" || ch === "\u094b" || ch === "\u094c"
        ? 0.28
        : 0.04;
    } else if (DEVANAGARI_RE.test(ch)) {
      em += ch === "।" || ch === "॥" ? 0.36 : 0.72;
    } else if (/[ilI.,:;!'`|]/.test(ch)) {
      em += 0.28 * roleFactor;
    } else if (/[mwMW@]/.test(ch)) {
      em += 0.86 * roleFactor;
    } else if (/[A-Z]/.test(ch)) {
      em += 0.68 * roleFactor;
    } else if (/[0-9₹$€£]/.test(ch)) {
      em += 0.60 * roleFactor;
    } else {
      em += 0.56 * roleFactor;
    }
  }
  return em * fontSize;
}

function tokenizeWords(segment: string): string[] {
  return segment
    .trim()
    .split(/\s+/)
    .filter(Boolean);
}

function expandSoftBreakTokens(tokens: string[]): string[] {
  const out: string[] = [];
  for (const tok of tokens) {
    if (!SOFT_BREAK_RE.test(tok)) {
      out.push(tok);
      continue;
    }
    const parts = tok.split(SOFT_BREAK_RE).filter((p) => p.length > 0 && p !== "\u200b");
    let current = "";
    for (const part of parts) {
      if (SOFT_BREAK_RE.test(part)) {
        current += part;
        out.push(current);
        current = "";
      } else {
        if (current) out.push(current);
        current = part;
      }
    }
    if (current) out.push(current);
  }
  return out;
}

function joinTokens(tokens: string[]): string {
  let out = "";
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    if (i === 0) {
      out = tok;
    } else if (/[-–—/_]$/.test(tokens[i - 1])) {
      out += tok;
    } else {
      out += ` ${tok}`;
    }
  }
  return out;
}

function splitIntoBalancedLines(
  tokens: string[],
  targetLineCount: number,
  measureProbe: (line: string) => number,
): string[] {
  const n = tokens.length;
  if (targetLineCount <= 1 || n <= 1) return [joinTokens(tokens)];

  if (targetLineCount === 2) {
    let bestScore = Number.POSITIVE_INFINITY;
    let best: string[] = [joinTokens(tokens)];
    for (let i = 1; i < n; i++) {
      const a = joinTokens(tokens.slice(0, i));
      const b = joinTokens(tokens.slice(i));
      const wa = measureProbe(a);
      const wb = measureProbe(b);
      const maxW = Math.max(wa, wb);
      const imbalance = Math.abs(wa - wb);
      // Lightly penalize a tiny orphan last word when a balanced split is nearly as wide.
      const orphanPenalty = i === n - 1 && n >= 3 && wb < wa * 0.42 ? maxW * 0.08 : 0;
      const score = maxW + imbalance * 0.06 + orphanPenalty;
      if (score < bestScore) {
        bestScore = score;
        best = [a, b];
      }
    }
    return best;
  }

  // 3+ lines: exact search for short sequences, greedy balanced partition otherwise.
  if (targetLineCount === 3 && n <= 20) {
    let bestScore = Number.POSITIVE_INFINITY;
    let best: string[] = [joinTokens(tokens)];
    for (let i = 1; i < n - 1; i++) {
      const a = joinTokens(tokens.slice(0, i));
      const wa = measureProbe(a);
      for (let j = i + 1; j < n; j++) {
        const b = joinTokens(tokens.slice(i, j));
        const c = joinTokens(tokens.slice(j));
        const wb = measureProbe(b);
        const wc = measureProbe(c);
        const maxW = Math.max(wa, wb, wc);
        const avg = (wa + wb + wc) / 3;
        const spread = Math.max(Math.abs(wa - avg), Math.abs(wb - avg), Math.abs(wc - avg));
        const orphanPenalty = j === n - 1 && n >= 4 && wc < avg * 0.45 ? maxW * 0.08 : 0;
        const score = maxW + spread * 0.05 + orphanPenalty;
        if (score < bestScore) {
          bestScore = score;
          best = [a, b, c];
        }
      }
    }
    return best;
  }

  const widths = tokens.map((tok) => measureProbe(tok));
  const total = widths.reduce((sum, w) => sum + w, 0);
  const target = total / targetLineCount;
  const result: string[] = [];
  let start = 0;
  let remainingLines = targetLineCount;
  while (start < n && remainingLines > 1) {
    let acc = 0;
    let cut = start + 1;
    while (cut < n - (remainingLines - 1)) {
      const nextAcc = acc + widths[cut - 1];
      if (nextAcc >= target && cut > start) break;
      acc = nextAcc;
      cut += 1;
    }
    result.push(joinTokens(tokens.slice(start, cut)));
    start = cut;
    remainingLines -= 1;
  }
  if (start < n) result.push(joinTokens(tokens.slice(start)));
  return result;
}

function splitClustersBalanced(
  text: string,
  targetLineCount: number,
  measureProbe: (line: string) => number,
): string[] {
  const clusters = splitGraphemeClusters(text);
  const n = clusters.length;
  if (targetLineCount <= 1 || n <= 1) return [text];

  const count = Math.min(targetLineCount, n);
  const widths = clusters.map((c) => Math.max(0.01, measureProbe(c)));
  const total = widths.reduce((sum, w) => sum + w, 0);
  const target = total / count;

  const lines: string[] = [];
  let start = 0;
  let remaining = count;
  while (start < n && remaining > 1) {
    let acc = 0;
    let cut = start;
    while (cut < n - (remaining - 1)) {
      const w = widths[cut];
      if (cut > start && acc + w > target && Math.abs(acc - target) <= Math.abs(acc + w - target)) {
        break;
      }
      acc += w;
      cut += 1;
    }
    lines.push(clusters.slice(start, cut).join(""));
    start = cut;
    remaining -= 1;
  }
  if (start < n) lines.push(clusters.slice(start).join(""));
  return lines;
}

function fitLinesToBounds(
  lines: string[],
  baseSize: number,
  maxWidth: number,
  maxHeight: number | undefined,
  lineHeight: number,
  hardMinSize: number,
  role: PreviewFontRole,
  measure: TextWidthMeasurer,
): { fontSize: number; lineWidths: number[]; fitsWidth: boolean; fitsHeight: boolean } {
  let widths = lines.map((ln) => measure(ln, baseSize, role));
  let maxLineW = Math.max(0, ...widths);
  let fitted = baseSize;

  if (maxLineW > maxWidth && maxLineW > 0) {
    fitted = Math.min(fitted, Math.floor(baseSize * (maxWidth / maxLineW)));
  }
  if (maxHeight !== undefined && maxHeight > 0 && lines.length > 0) {
    const heightCap = Math.floor(maxHeight / (lines.length * lineHeight));
    fitted = Math.min(fitted, heightCap);
  }
  fitted = Math.max(hardMinSize, fitted);

  for (let step = 0; step < 8; step++) {
    widths = lines.map((ln) => measure(ln, fitted, role));
    maxLineW = Math.max(0, ...widths);
    const fitsW = maxLineW <= maxWidth + 0.5;
    const fitsH = maxHeight === undefined || lines.length * fitted * lineHeight <= maxHeight + 0.5;
    if ((fitsW && fitsH) || fitted <= hardMinSize) {
      return { fontSize: fitted, lineWidths: widths, fitsWidth: fitsW, fitsHeight: fitsH };
    }
    if (!fitsW && maxLineW > 0) {
      fitted = Math.max(hardMinSize, Math.min(fitted - 1, Math.floor(fitted * (maxWidth / maxLineW))));
    } else {
      fitted = Math.max(hardMinSize, fitted - 1);
    }
  }

  return {
    fontSize: fitted,
    lineWidths: widths,
    fitsWidth: Math.max(0, ...widths) <= maxWidth + 0.5,
    fitsHeight: maxHeight === undefined || lines.length * fitted * lineHeight <= maxHeight + 0.5,
  };
}

/**
 * Compute adaptive font size and balanced, Devanagari-safe line wrapping.
 * Mirrors `fit_text_block` in `backend/pipeline/unified_edit/surfaces.py`.
 */
export function fitTextBlock(options: FitTextOptions): TextFitPlan {
  const {
    text,
    baseSize,
    maxWidth,
    role = "sans",
    maxHeight,
    minSize,
    lineSpacing,
    wrap = true,
    measureWidth = estimateTextWidth,
  } = options;

  const norm = text.normalize("NFC");
  const profile = detectScriptProfile(norm);
  const lineHeight = getLineHeightForText(norm, role, lineSpacing);
  const safeBase = Math.max(12, Math.round(baseSize));
  const safeLimit = Math.max(1, maxWidth);
  const hardMin = Math.max(12, Math.min(safeBase, Math.round(minSize ?? 18)));

  if (!norm.trim()) {
    return {
      lines: [],
      lineRuns: [],
      fontSize: safeBase,
      lineHeight,
      lineWidths: [],
      totalHeight: 0,
      maxWidth: safeLimit,
      scriptProfile: profile,
      wrapped: false,
      truncated: false,
      overflow: false,
      };
  }

  const hardSegments = norm.split(/\r?\n/);
  const effectiveMaxLines =
    options.maxLines !== undefined
      ? Math.max(1, Math.floor(options.maxLines))
      : !wrap
        ? hardSegments.length
        : Math.max(hardSegments.length, 3);

  const probe = (s: string) => measureWidth(s, safeBase, role);

  let chosenLines: string[];
  let chosenFit: { fontSize: number; lineWidths: number[]; fitsWidth: boolean; fitsHeight: boolean };

  if (hardSegments.length > 1 || !wrap || effectiveMaxLines === 1) {
    // Respect explicit newlines first; wrap each segment only if allowed.
    chosenLines = [];
    for (const seg of hardSegments) {
      const clean = seg.trim();
      if (!clean) continue;
      if (wrap && chosenLines.length + 1 < effectiveMaxLines) {
        const words = tokenizeWords(clean);
        const singleW = probe(clean);
        if (singleW > safeLimit * 1.22 && words.length > 1) {
          chosenLines.push(...splitIntoBalancedLines(words, 2, probe));
          continue;
        }
      }
      chosenLines.push(clean);
    }
    if (!chosenLines.length) chosenLines = [norm.trim()];
    chosenFit = fitLinesToBounds(
      chosenLines,
      safeBase,
      safeLimit,
      maxHeight,
      lineHeight,
      hardMin,
      role,
      measureWidth,
    );

    // Emergency cluster split if a single unbroken token overflows at hardMin.
    if (
      wrap &&
      !chosenFit.fitsWidth &&
      chosenLines.length === 1 &&
      effectiveMaxLines > 1
    ) {
      const target = Math.min(effectiveMaxLines, 3);
      for (let count = 2; count <= target; count++) {
        const clusterLines = splitClustersBalanced(chosenLines[0], count, probe);
        const fit = fitLinesToBounds(
          clusterLines,
          safeBase,
          safeLimit,
          maxHeight,
          lineHeight,
          hardMin,
          role,
          measureWidth,
        );
        if (fit.fontSize >= chosenFit.fontSize || fit.fitsWidth) {
          chosenLines = clusterLines;
          chosenFit = fit;
          if (fit.fitsWidth) break;
        }
      }
    }
  } else {
    const clean = hardSegments[0].trim();
    const words = tokenizeWords(clean);
    const softTokens = expandSoftBreakTokens(words);

    const cand1 = [clean];
    const fit1 = fitLinesToBounds(cand1, safeBase, safeLimit, maxHeight, lineHeight, hardMin, role, measureWidth);
    chosenLines = cand1;
    chosenFit = fit1;

    // Keep 1 crisp line if it only needs <= 18% shrink and fits bounds.
    const keepSingleLine = fit1.fitsWidth && fit1.fitsHeight && fit1.fontSize >= safeBase * 0.82;
    if (!keepSingleLine && effectiveMaxLines >= 2) {
      const breakTokens = words.length >= 2 ? words : softTokens.length >= 2 ? softTokens : [];
      if (breakTokens.length >= 2) {
        const cand2 = splitIntoBalancedLines(breakTokens, 2, probe);
        const fit2 = fitLinesToBounds(cand2, safeBase, safeLimit, maxHeight, lineHeight, hardMin, role, measureWidth);
        if (fit2.fontSize > fit1.fontSize * 1.12 || (!fit1.fitsWidth && fit2.fitsWidth)) {
          chosenLines = cand2;
          chosenFit = fit2;
        }

        if (
          effectiveMaxLines >= 3 &&
          breakTokens.length >= 3 &&
          (chosenFit.fontSize < safeBase * 0.66 || !chosenFit.fitsWidth)
        ) {
          const cand3 = splitIntoBalancedLines(breakTokens, 3, probe);
          const fit3 = fitLinesToBounds(cand3, safeBase, safeLimit, maxHeight, lineHeight, hardMin, role, measureWidth);
          const canFit3Height =
            maxHeight === undefined || cand3.length * fit3.fontSize * lineHeight <= maxHeight + 0.5;
          if (canFit3Height && (fit3.fontSize > chosenFit.fontSize * 1.15 || (!chosenFit.fitsWidth && fit3.fitsWidth))) {
            chosenLines = cand3;
            chosenFit = fit3;
          }
        }
      }

      // Single unbreakable token (e.g. very long compound word): split at grapheme/conjunct clusters
      // only when single-line fit overflows or crushes readability below 45% of requested size.
      if ((!chosenFit.fitsWidth || chosenFit.fontSize < safeBase * 0.45) && chosenLines.length === 1) {
        for (let count = 2; count <= effectiveMaxLines; count++) {
          const clusterLines = splitClustersBalanced(clean, count, probe);
          const fitC = fitLinesToBounds(clusterLines, safeBase, safeLimit, maxHeight, lineHeight, hardMin, role, measureWidth);
          const canFitCH =
            maxHeight === undefined || clusterLines.length * fitC.fontSize * lineHeight <= maxHeight + 0.5;
          const gainThreshold = chosenLines.length === 1 ? 1.35 : 1.15;
          if (canFitCH && (fitC.fontSize > chosenFit.fontSize * gainThreshold || (!chosenFit.fitsWidth && fitC.fitsWidth))) {
            chosenLines = clusterLines;
            chosenFit = fitC;
            if (fitC.fitsWidth && fitC.fontSize >= safeBase * 0.45) break;
          }
        }
      }
    }
  }

  const lineRuns = chosenLines.map((line) => splitScriptRuns(line, role));
  const totalHeight = chosenLines.length * chosenFit.fontSize * lineHeight;

  return {
    lines: chosenLines,
    lineRuns,
    fontSize: chosenFit.fontSize,
    lineHeight,
    lineWidths: chosenFit.lineWidths,
    totalHeight,
    maxWidth: safeLimit,
    scriptProfile: profile,
    wrapped: chosenLines.length > 1,
    truncated: false,
    overflow: !(chosenFit.fitsWidth && chosenFit.fitsHeight),
  };
}

/**
 * Compute lead & hero center Y positions in frame pixels so multi-line lead
 * captions shift upward cleanly and never collide with a multi-line hero beat.
 */
export function computeCaptionVerticalOffsets(params: {
  anchorY: number;
  captionScale: number;
  leadHeightPx: number;
  heroHeightPx: number;
  leadLines?: number;
  heroLines?: number;
  hasDevanagariScript?: boolean;
  minGapPx?: number;
}): { leadY: number; heroY: number } {
  const { anchorY, captionScale, leadHeightPx, heroHeightPx } = params;
  const minGap = params.minGapPx ?? Math.max(18, 22 * captionScale);
  if (heroHeightPx <= 0) {
    return { leadY: anchorY, heroY: anchorY };
  }
  const baseLeadY = anchorY - 108 * captionScale;
  if (leadHeightPx <= 0) {
    return { leadY: baseLeadY, heroY: anchorY };
  }
  const singleLatin =
    (params.leadLines ?? 1) <= 1 &&
    (params.heroLines ?? 1) <= 1 &&
    !params.hasDevanagariScript &&
    leadHeightPx <= 72 * captionScale &&
    heroHeightPx <= 132 * captionScale;
  if (singleLatin) {
    return { leadY: baseLeadY, heroY: anchorY };
  }
  const requiredLeadY = anchorY - heroHeightPx / 2 - minGap - leadHeightPx / 2;
  return {
    leadY: Math.min(baseLeadY, requiredLeadY),
    heroY: anchorY,
  };
}

/**
 * Ready-to-apply CSS typography properties for the 9:16 preview container.
 * Uses `cqw` sizing so browser preview scales identically to the 1080px export.
 */
export function previewTextStyle(
  plan: TextFitPlan,
  role: PreviewFontRole,
  frameWidth = 1080,
): {
  fontSize: string;
  lineHeight: number;
  fontFamily: string;
  fontStyle: "normal" | "italic";
  textTransform: "none" | undefined;
  whiteSpace: "nowrap" | "pre-line";
  overflowWrap: "anywhere";
  wordBreak: "normal";
} {
  const safeFrameW = Math.max(1, frameWidth);
  const isDevaOnly = plan.scriptProfile === "devanagari";
  return {
    fontSize: `${(100 * plan.fontSize) / safeFrameW}cqw`,
    lineHeight: plan.lineHeight,
    fontFamily: buildPreviewFontStack(role, plan.scriptProfile),
    fontStyle: isDevaOnly ? "normal" : role === "serif_italic" ? "italic" : "normal",
    textTransform: plan.scriptProfile === "latin" ? undefined : "none",
    whiteSpace: plan.lines.length <= 1 ? "nowrap" : "pre-line",
    overflowWrap: "anywhere",
    wordBreak: "normal",
  };
}
