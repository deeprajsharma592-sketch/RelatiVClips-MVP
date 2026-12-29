import { describe, expect, it } from "vitest";
import {
  FACELESS_CREDITS,
  FACELESS_IMAGE_MODELS,
  FACELESS_NICHES,
  FACELESS_STYLES,
  buildFallbackStoryPlan,
  buildKeyframePrompt,
  checkScriptAntiSlop,
  compileStoryboardTimings,
  defaultVisualBible,
  estimateStoryCost,
  normalizeFacelessStyle,
  normalizeImageTier,
  parseFacelessStoryPlan,
  wordList,
} from "./faceless-story";

const GOOD_SCRIPT =
  "You open locker 14 at 2:14 AM and hear a slow tick inside. " +
  "The guard logs every badge at the desk, so ninety seconds remain. " +
  "A yellow claim slip sits under the handle with your name signed. " +
  "Your phone vibrates with one text: leave the bag at Exit B. " +
  "Boots stop outside the steel door and the handle turns halfway. " +
  "Take the bag and sprint north, or lock the door and wait?";

describe("faceless-story", () => {
  it("normalizes legacy styles and image tiers cleanly", () => {
    expect(normalizeFacelessStyle("3d_explainer")).toBe("cutaway_explainer");
    expect(normalizeFacelessStyle("roblox_story")).toBe("noir_thriller");
    expect(normalizeFacelessStyle("parallax_story")).toBe("noir_thriller");
    expect(normalizeFacelessStyle("map_explainer")).toBe("editorial_collage");
    expect(normalizeFacelessStyle("editorial_collage")).toBe("editorial_collage");
    expect(normalizeFacelessStyle("xperiment_diary")).toBe("xperiment_diary");
    expect(normalizeFacelessStyle("xperiment")).toBe("xperiment_diary");
    expect(normalizeFacelessStyle("hostel_diary")).toBe("xperiment_diary");
    expect(normalizeFacelessStyle("unknown")).toBe("noir_thriller");

    expect(normalizeImageTier("schnell")).toBe("budget");
    expect(normalizeImageTier("budget")).toBe("budget");
    expect(normalizeImageTier("byo")).toBe("byo");
    expect(normalizeImageTier("none")).toBe("byo");
    expect(normalizeImageTier("standard")).toBe("standard");
    expect(normalizeImageTier(undefined)).toBe("standard");
  });

  it("enforces the anti-slop gate on banned openers, length, and sentence pacing", () => {
    expect(checkScriptAntiSlop(GOOD_SCRIPT).ok).toBe(true);

    const banned = checkScriptAntiSlop(
      "Have you ever wondered why locks break? " + GOOD_SCRIPT,
    );
    expect(banned.ok).toBe(false);
    expect(banned.issues.some((i) => i.includes("Banned cliché opener"))).toBe(
      true,
    );

    const tooShort = checkScriptAntiSlop("Short hook only with ten words here right now.");
    expect(tooShort.ok).toBe(false);
    expect(tooShort.issues.some((i) => i.includes("short"))).toBe(true);

    const tooLong = checkScriptAntiSlop("word ".repeat(185).trim() + ".");
    expect(tooLong.ok).toBe(false);
    expect(tooLong.issues.some((i) => i.includes("long"))).toBe(true);

    const runOn = checkScriptAntiSlop(
      "One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty twenty-one twenty-two twenty-three. " +
        "Another very long sentence containing more than twenty two words so the voiceover pacing warning fires cleanly right now in this test case.",
    );
    expect(runOn.ok).toBe(false);
    expect(runOn.issues.some((i) => i.includes("Break long sentences"))).toBe(
      true,
    );
  });

  it("computes cost and credit estimates across tiers, retries, redraws, and paid TTS", () => {
    const standard = estimateStoryCost({
      imageTier: "standard",
      keyframeCount: 6,
    });
    expect(standard.imageModel).toBe(FACELESS_IMAGE_MODELS.standard.id);
    expect(standard.imagesUsd).toBeCloseTo(6 * 0.0145, 4);
    expect(standard.credits).toBe(FACELESS_CREDITS.standardStory);
    expect(standard.ttsUsd).toBe(0);
    expect(standard.totalUsd).toBeCloseTo(0.0015 + 6 * 0.0145, 4);

    const budgetWithExtras = estimateStoryCost({
      imageTier: "budget",
      keyframeCount: 5,
      redraws: 2,
      llmRetries: 1,
      paidTts: true,
    });
    expect(budgetWithExtras.imagesUsd).toBeCloseTo(7 * 0.003, 4);
    expect(budgetWithExtras.llmUsd).toBeCloseTo(0.0027, 4);
    expect(budgetWithExtras.ttsUsd).toBe(0.015);
    expect(budgetWithExtras.credits).toBe(
      FACELESS_CREDITS.budgetStory + 2 * FACELESS_CREDITS.redrawSchnell,
    );

    const byo = estimateStoryCost({ imageTier: "byo", keyframeCount: 7 });
    expect(byo.imagesUsd).toBe(0);
    expect(byo.credits).toBe(FACELESS_CREDITS.scriptOnly);
    expect(byo.imageModel).toBe("none");
  });

  it("builds fallback plans for all 3 styles and Part 2 cliffhanger continuations", () => {
    const noir = buildFallbackStoryPlan({
      style: "noir_thriller",
      topic: "the wrong suitcase at Gate 9",
      endingType: "cliffhanger_ab",
      partNumber: 2,
      previousChoice: "OPTION A",
      imageTier: "standard",
    });
    expect(noir.version).toBe(2);
    expect(noir.fallback).toBe(true);
    expect(noir.partNumber).toBe(2);
    expect(noir.script).toContain("You chose OPTION A");
    expect(noir.choiceCard?.cta).toContain("Part 3");
    expect(noir.beats[0].overlay?.label).toBe("PART 2");
    expect(noir.keyframes).toHaveLength(6);
    expect(noir.beats.some((b) => b.isPunchIn)).toBe(true);
    expect(noir.beats.some((b) => !b.isPunchIn)).toBe(true);

    const cutaway = buildFallbackStoryPlan({
      style: "cutaway_explainer",
      topic: "why lithium cells swell",
      keyframeCount: 5,
      imageTier: "budget",
    });
    expect(cutaway.style).toBe("cutaway_explainer");
    expect(cutaway.legacyMode).toBe("3d_explainer");
    expect(cutaway.choiceCard).toBeUndefined();
    expect(cutaway.keyframes).toHaveLength(5);
    expect(cutaway.beats.some((b) => b.overlay?.kind === "pointer")).toBe(true);

    const collage = buildFallbackStoryPlan({
      style: "editorial_collage",
      topic: "how free trials print cash",
      imageTier: "byo",
    });
    expect(collage.style).toBe("editorial_collage");
    expect(collage.choiceCard).toBeUndefined();
    expect(collage.costEstimate.imagesUsd).toBe(0);
    expect(collage.visualBible.palette.bg).toBe("#F5EFE0");

    const diaryPreset = FACELESS_STYLES.xperiment_diary;
    expect(diaryPreset.id).toBe("xperiment_diary");
    expect(diaryPreset.label).toBe("XPERIMENT · Hostel Diary");
    expect(diaryPreset.legacyMode).toBe("parallax_story");
    expect(diaryPreset.defaultOverlay).toBe("stamp");
    expect(diaryPreset.defaultSfx).toEqual(["shutter", "hit", "tick", "rise"]);
    expect(diaryPreset.palette).toEqual({
      bg: "#0E0F12",
      secondary: "#1D2028",
      accent: "#E8A849",
      highlight: "#F2EFE9",
      text: "#F2EFE9",
    });
    expect(
      FACELESS_NICHES.some(
        (n) => n.id === "xperiment_diary" && n.label === "XPERIMENT · Hostel Diary",
      ),
    ).toBe(true);

    const diary = buildFallbackStoryPlan({
      style: "xperiment_diary",
      topic: "shipping v1 from hostel bunk 4B",
      imageTier: "budget",
    });
    expect(diary.style).toBe("xperiment_diary");
    expect(diary.niche).toBe("xperiment_diary");
    expect(diary.legacyMode).toBe("parallax_story");
    expect(diary.antiSlopIssues).toEqual([]);
    expect(checkScriptAntiSlop(diary.script).ok).toBe(true);
    expect(diary.keyframes).toHaveLength(6);
    expect(diary.beats.length).toBeGreaterThanOrEqual(6);
    expect(diary.beats[0].overlay?.kind).toBe("stamp");
    const frameIds = new Set(diary.keyframes.map((k) => k.id));
    for (const beat of diary.beats) {
      expect(frameIds.has(beat.frameId)).toBe(true);
      if (beat.sfx) {
        expect(["shutter", "hit", "tick", "rise"]).toContain(beat.sfx);
      }
    }
    expect(diary.visualBible.palette).toEqual(diaryPreset.palette);
  });

  it("parses valid LLM story JSON, rejects malformed input, and builds visual bible prompts", () => {
    expect(
      parseFacelessStoryPlan(null, {
        style: "noir_thriller",
        niche: "crime_heist",
        goal: "comments",
        endingType: "cliffhanger_ab",
        language: "en",
        partNumber: 1,
        imageTier: "standard",
        model: "deepseek-v4.1-flash-1214",
        provider: "jarvislabs",
      }),
    ).toBeNull();

    expect(parseFacelessStoryPlan({
      script: GOOD_SCRIPT,
      keyframes: ["k1", "k2", "k1"].map((id) => ({ id, prompt: "Test scene" })),
    }, {
      style: "noir_thriller",
      niche: "crime_heist",
      goal: "comments",
      endingType: "cliffhanger_ab",
      language: "en",
      partNumber: 1,
      imageTier: "standard",
      model: "deepseek-v4.1-flash-1214",
      provider: "jarvislabs",
    })).toBeNull();

    const parsed = parseFacelessStoryPlan(
      {
        title: "Locker 14",
        winning_angle: "Your own signature is already on the slip",
        hook_type: "mid_action",
        script: GOOD_SCRIPT,
        visual_bible: {
          style_name: "Noir Comic",
          art_direction: "2D graphic novel chiaroscuro",
          palette: {
            bg: "#090D16",
            secondary: "bad-hex",
            accent: "#E6392F",
            highlight: "#F4C95D",
            text: "#F8F6F1",
          },
          character_anchor: "woman in trench coat holding brass key",
        },
        keyframes: [
          { id: "k1", label: "Locker", prompt: "Metal locker corridor at night", subject: "locker", mood: "tense" },
          { id: "k2", label: "Slip", prompt: "Signed claim slip on floor", subject: "slip", mood: "eerie" },
          { id: "k3", label: "Door", prompt: "Shadowed boots outside door", subject: "boots", mood: "urgent" },
        ],
        beats: [
          {
            id: "b1",
            frame_id: "k1",
            text: "You open locker 14 at 2:14 AM and hear a slow tick inside.",
            camera: "push_in",
            is_punch_in: false,
            focus: "center",
            overlay: { kind: "stamp", label: "02:14 AM" },
            sfx: "hit",
          },
          {
            id: "b2",
            frame_id: "missing_frame",
            text: "The guard logs every badge at the desk, so ninety seconds remain.",
            camera: "punch_in",
            is_punch_in: true,
            focus: "top",
            overlay: { kind: "pointer", label: "LOG", target_x: 1.5, target_y: -0.2 },
            sfx: "shutter",
          },
          {
            id: "b3",
            frame_id: "k2",
            text: "Take the bag and sprint north, or lock the door and wait?",
            camera: "pan_right",
            is_punch_in: false,
            focus: "left",
          },
        ],
        choice_card: {
          prompt: "Your call",
          option_a: "RUN NORTH",
          option_b: "LOCK & WAIT",
          cta: "Comment A or B",
        },
      },
      {
        style: "noir_thriller",
        niche: "crime_heist",
        goal: "comments",
        endingType: "cliffhanger_ab",
        language: "en",
        partNumber: 1,
        imageTier: "standard",
        model: "deepseek-v4.1-flash-1214",
        provider: "jarvislabs",
      },
    );

    expect(parsed).not.toBeNull();
    expect(parsed!.fallback).toBe(false);
    expect(parsed!.visualBible.palette.secondary).toBe("#151D2E");
    expect(parsed!.beats[1].frameId).toBe("k1");
    expect(parsed!.beats[1].overlay?.targetX).toBe(0.95);
    expect(parsed!.beats[1].overlay?.targetY).toBe(0.05);
    expect(parsed!.choiceCard?.optionA).toBe("RUN NORTH");

    const prompt = buildKeyframePrompt(
      defaultVisualBible("noir_thriller", parsed!.visualBible),
      parsed!.keyframes[0],
    );
    expect(prompt).toContain("Continuity: woman in trench coat holding brass key");
    expect(prompt).toContain("Scene: Metal locker corridor at night");
  });

  it("compiles storyboard timings with exact word starts and weighted fallback", () => {
    const plan = buildFallbackStoryPlan({
      style: "noir_thriller",
      script:
        "You hear the click right now. " +
        "The red lamp blinks twice inside. " +
        "Every exit locks before midnight.",
      endingType: "cliffhanger_ab",
      imageTier: "standard",
    });
    const allWords = plan.beats.flatMap((b) => wordList(b.text));
    const duration = 12;
    const exactStarts = allWords.map((_, i) => i * (duration / (allWords.length + 1)));

    const exact = compileStoryboardTimings(plan, duration, exactStarts);
    expect(exact).toHaveLength(plan.beats.length);
    expect(exact[0].start).toBe(0);
    expect(exact[exact.length - 1].end).toBe(duration);
    expect(exact[exact.length - 1].choiceCard).toBeDefined();
    expect(exact[0].choiceCard).toBeUndefined();
    expect(exact[1].start).toBeCloseTo(
      exactStarts[wordList(plan.beats[0].text).length],
      4,
    );

    // Invalid (non-monotonic) word starts fall back cleanly to weighted durations
    const weighted = compileStoryboardTimings(plan, duration, [0.5, 0.2]);
    expect(weighted[0].start).toBe(0);
    expect(weighted[weighted.length - 1].end).toBe(duration);
    for (let i = 1; i < weighted.length; i++) {
      expect(weighted[i].start).toBeGreaterThanOrEqual(weighted[i - 1].start);
      expect(weighted[i].end).toBeGreaterThan(weighted[i].start);
    }
  });

  it("tightens keyframe IDs to reject k0 and keeps <2s timings non-overlapping", () => {
    const parsed = parseFacelessStoryPlan(
      {
        title: "No zero keyframe",
        script: GOOD_SCRIPT,
        keyframes: [
          { id: "k0", label: "Zero", prompt: "First scene", subject: "a", mood: "tense" },
          { id: "k10", label: "Ten", prompt: "Second scene", subject: "b", mood: "tense" },
          { id: "k02", label: "Leading zero", prompt: "Third scene", subject: "c", mood: "tense" },
        ],
        beats: [
          { id: "b1", frame_id: "k0", text: "You open locker 14 at 2:14 AM.", camera: "push_in", is_punch_in: false, focus: "center" },
          { id: "b2", frame_id: "k10", text: "The guard logs every badge inside.", camera: "punch_in", is_punch_in: true, focus: "top" },
          { id: "b3", frame_id: "k02", text: "Take the bag and sprint north.", camera: "pan_left", is_punch_in: false, focus: "left" },
        ],
      },
      {
        style: "noir_thriller",
        niche: "crime_heist",
        goal: "max_views",
        endingType: "standalone_twist",
        language: "en",
        partNumber: 1,
        imageTier: "standard",
        model: "deepseek-v4.1-flash-1214",
        provider: "jarvislabs",
      },
    );
    expect(parsed).not.toBeNull();
    expect(parsed!.keyframes.map((k) => k.id)).toEqual(["k1", "k10", "k3"]);
    expect(parsed!.keyframes.some((k) => k.id === "k0")).toBe(false);

    const shortPlan = buildFallbackStoryPlan({
      style: "noir_thriller",
      script: "One two. Three four. Five six. Seven eight.",
      endingType: "standalone_twist",
      imageTier: "byo",
    });
    const shortWeighted = compileStoryboardTimings(shortPlan, 0.8);
    expect(shortWeighted[0].start).toBe(0);
    expect(shortWeighted[shortWeighted.length - 1].end).toBeCloseTo(0.8, 5);
    for (let i = 0; i < shortWeighted.length; i++) {
      expect(shortWeighted[i].end).toBeLessThanOrEqual(0.8 + 1e-9);
      if (i > 0) {
        expect(shortWeighted[i - 1].end).toBeLessThanOrEqual(shortWeighted[i].start + 1e-9);
      }
    }

    const tightWords = shortPlan.beats.flatMap((b) => wordList(b.text));
    const tightStarts = tightWords.map((_, i) => i * 0.05);
    const shortExact = compileStoryboardTimings(shortPlan, 0.9, tightStarts);
    expect(shortExact[shortExact.length - 1].end).toBeCloseTo(0.9, 5);
    for (let i = 1; i < shortExact.length; i++) {
      expect(shortExact[i - 1].end).toBeLessThanOrEqual(shortExact[i].start + 1e-9);
    }
  });
});
