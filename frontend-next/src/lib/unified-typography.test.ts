import { describe, expect, it } from "vitest";
import {
  DEVANAGARI_LINE_HEIGHT,
  DEVANAGARI_PREVIEW_FONT_FAMILY,
  LATIN_SANS_LINE_HEIGHT,
  LATIN_SERIF_LINE_HEIGHT,
  buildPreviewFontStack,
  computeCaptionVerticalOffsets,
  detectScriptProfile,
  fitTextBlock,
  getLineHeightForText,
  previewTextStyle,
  splitGraphemeClusters,
  splitScriptRuns,
} from "./unified-typography";

describe("unified-typography multilingual detection & cluster safety", () => {
  it("classifies Latin, Hindi/Devanagari, and Hinglish accurately", () => {
    expect(detectScriptProfile("Real business ₹75 — 100%")).toBe("latin");
    expect(detectScriptProfile("आपका असली बिज़नेस ₹75।")).toBe("devanagari");
    expect(detectScriptProfile("Aaj ka real business है।")).toBe("mixed");
    expect(detectScriptProfile("Hello।")).toBe("mixed");
  });

  it("assigns taller line height whenever Devanagari is present", () => {
    expect(getLineHeightForText("Hello", "sans")).toBe(LATIN_SANS_LINE_HEIGHT);
    expect(getLineHeightForText("Hello", "serif_italic")).toBe(LATIN_SERIF_LINE_HEIGHT);
    expect(getLineHeightForText("नमस्ते दुनिया", "serif_italic")).toBe(DEVANAGARI_LINE_HEIGHT);
    expect(getLineHeightForText("Growth है", "sans")).toBe(DEVANAGARI_LINE_HEIGHT);
  });

  it("keeps Devanagari matras, conjuncts, nukta, and ZWJ intact as indivisible clusters", () => {
    expect(splitGraphemeClusters("क्षत्रिय")).toEqual(["क्ष", "त्रि", "य"]);
    expect(splitGraphemeClusters("प्रदर्शन")).toEqual(["प्र", "द", "र्श", "न"]);
    expect(splitGraphemeClusters("कीमती")).toEqual(["की", "म", "ती"]);
    expect(splitGraphemeClusters("सुरुचि")).toEqual(["सु", "रु", "चि"]);
    expect(splitGraphemeClusters("क\u200d्\u200dष")).toEqual(["क\u200d्\u200dष"]);
    expect(splitGraphemeClusters("क़रीब")).toEqual(["क़", "री", "ब"]);
  });

  it("splits Hinglish into styled Latin runs and upright Devanagari runs", () => {
    const runs = splitScriptRuns("Real business है।", "serif_italic");
    expect(runs).toHaveLength(2);
    expect(runs[0]).toMatchObject({
      text: "Real business ",
      script: "latin",
      fontStyle: "italic",
    });
    expect(runs[1]).toMatchObject({
      text: "है।",
      script: "devanagari",
      fontFamily: DEVANAGARI_PREVIEW_FONT_FAMILY,
      fontStyle: "normal",
      lang: "hi",
    });

    const stack = buildPreviewFontStack("serif_italic", "mixed");
    expect(stack).toContain(`"${DEVANAGARI_PREVIEW_FONT_FAMILY}"`);
    expect(stack.indexOf("RelatiVPlayfairItalic")).toBeLessThan(
      stack.indexOf(DEVANAGARI_PREVIEW_FONT_FAMILY),
    );
  });
});

describe("unified-typography adaptive sizing & wrapping", () => {
  it("keeps short Latin titles on a single crisp line", () => {
    const plan = fitTextBlock({
      text: "Real business.",
      baseSize: 140,
      maxWidth: 860,
      role: "serif_italic",
    });
    expect(plan.lines).toEqual(["Real business."]);
    expect(plan.wrapped).toBe(false);
    expect(plan.overflow).toBe(false);
    expect(plan.truncated).toBe(false);
    expect(plan.fontSize).toBeGreaterThanOrEqual(Math.floor(140 * 0.82));
  });

  it("wraps long Latin headlines into balanced lines larger than single-line shrink", () => {
    const text = "Distribution is the difference between a hobby and a real business";
    const wrapped = fitTextBlock({ text, baseSize: 128, maxWidth: 780, role: "sans" });
    const single = fitTextBlock({ text, baseSize: 128, maxWidth: 780, role: "sans", maxLines: 1 });

    expect(wrapped.wrapped).toBe(true);
    expect(wrapped.lines.length).toBeGreaterThanOrEqual(2);
    expect(wrapped.lines.length).toBeLessThanOrEqual(3);
    expect(wrapped.fontSize).toBeGreaterThan(single.fontSize * 1.3);
    expect(wrapped.lines.join(" ")).toBe(text);
    expect(wrapped.overflow).toBe(false);
    expect(wrapped.truncated).toBe(false);
  });

  it("breaks hyphenated Latin tokens softly and Devanagari unbreakable tokens only on clusters", () => {
    const hyphenated = "hyper-personalization-distribution-platform";
    const hPlan = fitTextBlock({ text: hyphenated, baseSize: 120, maxWidth: 640, role: "sans" });
    expect(hPlan.wrapped).toBe(true);
    expect(hPlan.lines.join("")).toBe(hyphenated);
    expect(hPlan.overflow).toBe(false);

    const longDeva = "क्षत्रियप्रदर्शनज्ञानसुरुचिकीमतीफ़ायदा";
    const dPlan = fitTextBlock({
      text: longDeva,
      baseSize: 110,
      maxWidth: 460,
      role: "serif_italic",
      maxLines: 3,
    });
    expect(dPlan.wrapped).toBe(true);
    expect(dPlan.lines.join("")).toBe(longDeva);
    expect(dPlan.lines.flatMap(splitGraphemeClusters)).toEqual(splitGraphemeClusters(longDeva));

    // Normal single words stay intact on one line.
    const normal = fitTextBlock({
      text: "Distribution",
      baseSize: 190,
      maxWidth: 760,
      role: "serif_italic",
    });
    expect(normal.lines).toEqual(["Distribution"]);
    expect(normal.wrapped).toBe(false);
  });

  it("fits Hindi and Hinglish titles inside card height with upright Devanagari CSS style", () => {
    const hindi = "अगर कोई आपका शानदार प्रोडक्ट देख ही नहीं पाता, तो वह सिर्फ़ एक शौक है।";
    const hiPlan = fitTextBlock({
      text: hindi,
      baseSize: 108,
      maxWidth: 760,
      maxHeight: 340,
      maxLines: 3,
      role: "serif_italic",
    });
    expect(hiPlan.scriptProfile).toBe("devanagari");
    expect(hiPlan.lineHeight).toBe(DEVANAGARI_LINE_HEIGHT);
    expect(hiPlan.totalHeight).toBeLessThanOrEqual(340.5);
    expect(hiPlan.overflow).toBe(false);
    expect(hiPlan.lines.join(" ")).toBe(hindi);

    const style = previewTextStyle(hiPlan, "serif_italic", 1080);
    expect(style.fontStyle).toBe("normal");
    expect(style.textTransform).toBe("none");
    expect(style.lineHeight).toBe(DEVANAGARI_LINE_HEIGHT);
    expect(style.whiteSpace).toBe("pre-line");
    expect(style.fontSize.endsWith("cqw")).toBe(true);

    const hinglish = "आपका product अच्छा है, लेकिन बिना distribution के growth नहीं होगी।";
    const hgPlan = fitTextBlock({
      text: hinglish,
      baseSize: 96,
      maxWidth: 780,
      maxHeight: 320,
      maxLines: 3,
      role: "sans",
    });
    expect(hgPlan.scriptProfile).toBe("mixed");
    expect(hgPlan.wrapped).toBe(true);
    expect(hgPlan.totalHeight).toBeLessThanOrEqual(320.5);
    expect(hgPlan.lines.join(" ")).toBe(hinglish);
  });

  it("reports overflow truthfully when constrained to 1 line below readable fit", () => {
    const huge = "SUPERLONGUNBREAKABLETOKENWITHMANYCHARACTERSTHATCANTFIT";
    const plan = fitTextBlock({
      text: huge,
      baseSize: 64,
      maxWidth: 120,
      maxLines: 1,
      minSize: 24,
    });
    expect(plan.lines).toEqual([huge]);
    expect(plan.fontSize).toBe(24);
    expect(plan.overflow).toBe(true);
    expect(plan.truncated).toBe(false);
  });

  it("shifts multi-line caption lead upward so lead and hero never collide", () => {
    const short = computeCaptionVerticalOffsets({
      anchorY: 1334,
      captionScale: 1,
      leadHeightPx: 65,
      heroHeightPx: 123,
    });
    expect(short.leadY).toBe(1334 - 108);

    const tall = computeCaptionVerticalOffsets({
      anchorY: 1334,
      captionScale: 1,
      leadHeightPx: 154,
      heroHeightPx: 298,
    });
    const leadBottom = tall.leadY + 154 / 2;
    const heroTop = tall.heroY - 298 / 2;
    expect(heroTop - leadBottom).toBeGreaterThanOrEqual(22);
  });
});
