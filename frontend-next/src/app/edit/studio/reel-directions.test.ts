import { describe, expect, it } from "vitest";
import { duration, type Shot } from "./cut";
import { effects } from "./motion";
import { reelDirections } from "./reel-directions";
import { setChoice, vote, type ProjectType, type Taste } from "./taste";

const ALLOWED_FOOTAGE_EFFECTS = new Set([
  undefined,
  "none",
  "push",
  "focus",
  "cinematic",
  "kinetic",
]);

const neutralTaste: Taste = { note: "", votes: {} };

const threeShotTimeline: Shot[] = [
  { start: 0, end: 3.5, zoom: 1, muted: false, title: "" },
  { start: 3.5, end: 7.2, zoom: 1, muted: false, title: "" },
  { start: 7.2, end: 11, zoom: 1, muted: false, title: "" },
];

function signature(shots: Shot[]) {
  return shots.map((s) => s.effect ?? "none").join("|");
}

function assertPreservesTimeline(base: Shot[], proposed: Shot[]) {
  expect(proposed).toHaveLength(base.length);
  expect(duration(proposed)).toBeCloseTo(duration(base), 6);
  for (let i = 0; i < base.length; i++) {
    expect(proposed[i].start).toBe(base[i].start);
    expect(proposed[i].end).toBe(base[i].end);
    expect(proposed[i].zoom).toBe(base[i].zoom);
    expect(proposed[i].muted).toBe(base[i].muted);
    expect(proposed[i].title).toBe(base[i].title);
    expect(proposed[i].camera).toBe(base[i].camera);
    expect(proposed[i].reason).toBe(base[i].reason);
    expect(proposed[i].beat).toBe(base[i].beat);
    if (proposed[i].effect !== base[i].effect) {
      expect(ALLOWED_FOOTAGE_EFFECTS.has(proposed[i].effect)).toBe(true);
      expect(Object.hasOwn(effects, proposed[i].effect!)).toBe(true);
      if (proposed[i].effect === "kinetic") {
        expect(proposed[i].title.trim().length).toBeGreaterThan(0);
      }
    }
  }
}

describe("reelDirections", () => {
  it("produces up to 3 distinct, footage-preserving options over the exact same timeline without mutating inputs", () => {
    const baseSnapshot = structuredClone(threeShotTimeline);
    const tasteSnapshot = structuredClone(neutralTaste);

    const options = reelDirections(threeShotTimeline, "general", neutralTaste);

    expect(options).toHaveLength(3);
    expect(new Set(options.map((o) => o.name)).size).toBe(3);
    expect(new Set(options.map((o) => signature(o.shots))).size).toBe(3);

    for (const option of options) {
      expect(option.name.trim().length).toBeGreaterThan(0);
      expect(option.detail.trim().length).toBeGreaterThan(0);
      assertPreservesTimeline(threeShotTimeline, option.shots);
      expect(signature(option.shots)).not.toBe(signature(threeShotTimeline));
    }

    // Pure and deterministic
    expect(threeShotTimeline).toEqual(baseSnapshot);
    expect(neutralTaste).toEqual(tasteSnapshot);
    expect(reelDirections(threeShotTimeline, "general", neutralTaste)).toEqual(
      options,
    );
  });

  it("handles single-shot input cleanly for untitled, titled, and already-styled shots", () => {
    const singleUntitled: Shot[] = [
      { start: 0, end: 8.5, zoom: 1.1, muted: true, title: "" },
    ];
    const untitledOptions = reelDirections(
      singleUntitled,
      "general",
      neutralTaste,
    );
    expect(untitledOptions).toHaveLength(3);
    expect(untitledOptions.map((o) => o.shots[0].effect)).toEqual([
      "push",
      "focus",
      "cinematic",
    ]);
    for (const option of untitledOptions) {
      assertPreservesTimeline(singleUntitled, option.shots);
    }

    const singleTitled: Shot[] = [
      { start: 0, end: 6, zoom: 1, muted: false, title: "Three quick tips" },
    ];
    const titledOptions = reelDirections(singleTitled, "promo", neutralTaste);
    expect(titledOptions).toHaveLength(3);
    expect(titledOptions.some((o) => o.shots[0].effect === "kinetic")).toBe(
      true,
    );
    for (const option of titledOptions) {
      assertPreservesTimeline(singleTitled, option.shots);
      expect(option.shots[0].title).toBe("Three quick tips");
    }

    const singleAlreadyStyled: Shot[] = [
      {
        start: 1.5,
        end: 6.5,
        zoom: 1.25,
        muted: false,
        title: "",
        effect: "push",
      },
    ];
    const altOptions = reelDirections(
      singleAlreadyStyled,
      "general",
      neutralTaste,
    );
    expect(altOptions).toHaveLength(2);
    expect(altOptions.map((o) => o.shots[0].effect)).toEqual([
      "focus",
      "cinematic",
    ]);
    for (const option of altOptions) {
      assertPreservesTimeline(singleAlreadyStyled, option.shots);
    }
  });

  it("preserves existing edits, titles, audio, zoom, and generated scenes on mixed timelines", () => {
    const mixed: Shot[] = [
      {
        start: 0,
        end: 3,
        zoom: 1.25,
        muted: true,
        title: "Opening note",
        effect: "focus",
        reason: "Keep opener",
        beat: 1,
      },
      {
        start: 3,
        end: 6,
        zoom: 1,
        muted: false,
        title: "Diagram",
        effect: "lens",
        camera: "orbit",
      },
      {
        start: 6,
        end: 10,
        zoom: 1.1,
        muted: false,
        title: "Main point",
      },
    ];

    const options = reelDirections(mixed, "tutorial", neutralTaste);
    expect(options).toHaveLength(3);
    for (const option of options) {
      assertPreservesTimeline(mixed, option.shots);
      expect(option.shots[0]).toEqual(mixed[0]);
      expect(option.shots[1]).toEqual(mixed[1]);
      expect(option.shots[2].effect).not.toBeUndefined();
      expect(option.shots[2].effect).not.toBe("none");
    }

    // Never overwrites a timeline made entirely of generated scenes
    const generatedOnly: Shot[] = [
      {
        start: 0,
        end: 4,
        zoom: 1,
        muted: false,
        title: "Rail shot",
        effect: "rail",
        camera: "track",
      },
    ];
    expect(reelDirections(generatedOnly, "story", neutralTaste)).toEqual([]);
  });

  it("respects explicit, learned, legacy, and note-based avoid preferences", () => {
    const noCinematic = setChoice(
      neutralTaste,
      "story",
      "cinematic",
      "avoid",
    );
    const storyOptions = reelDirections(
      threeShotTimeline,
      "story",
      noCinematic,
    );
    expect(storyOptions.length).toBeGreaterThan(0);
    expect(storyOptions.length).toBeLessThanOrEqual(3);
    for (const option of storyOptions) {
      expect(option.shots.some((s) => s.effect === "cinematic")).toBe(false);
    }

    // Learned avoid via repeated negative votes (needs lead >= 3)
    const learnedAvoidPush = [-1, -1, -1].reduce(
      (t, d) => vote(t, "push", d, "interview", "proposal"),
      neutralTaste,
    );
    const interviewOptions = reelDirections(
      threeShotTimeline,
      "interview",
      learnedAvoidPush,
    );
    expect(interviewOptions.length).toBeGreaterThan(0);
    for (const option of interviewOptions) {
      expect(option.shots.some((s) => s.effect === "push")).toBe(false);
    }

    // Legacy negative votes apply in General only, not in typed projects
    const legacyAvoidFocus: Taste = { note: "", votes: { focus: -4 } };
    const generalOptions = reelDirections(
      threeShotTimeline,
      "general",
      legacyAvoidFocus,
    );
    for (const option of generalOptions) {
      expect(option.shots.some((s) => s.effect === "focus")).toBe(false);
    }
    const promoOptions = reelDirections(
      threeShotTimeline,
      "promo",
      legacyAvoidFocus,
    );
    expect(promoOptions[0].shots.some((s) => s.effect === "focus")).toBe(true);

    // Written note avoid directives
    const noteAvoid: Taste = {
      note: "No focus blur and avoid cinematic matte",
      votes: {},
    };
    const restricted = reelDirections(threeShotTimeline, "promo", noteAvoid);
    expect(restricted).toHaveLength(2);
    for (const option of restricted) {
      expect(
        option.shots.some(
          (s) => s.effect === "focus" || s.effect === "cinematic",
        ),
      ).toBe(false);
    }

    // Avoiding all supported effects produces no options
    let avoidAll = setChoice(neutralTaste, "general", "push", "avoid");
    avoidAll = setChoice(avoidAll, "general", "focus", "avoid");
    avoidAll = setChoice(avoidAll, "general", "cinematic", "avoid");
    expect(reelDirections(threeShotTimeline, "general", avoidAll)).toEqual([]);

    // Restyling an already-styled timeline never leaves an avoided effect behind
    const alreadyFocus = threeShotTimeline.map((s) => ({
      ...s,
      effect: "focus" as const,
    }));
    const avoidFocus = setChoice(neutralTaste, "promo", "focus", "avoid");
    const restyled = reelDirections(alreadyFocus, "promo", avoidFocus);
    expect(restyled.length).toBeGreaterThan(0);
    for (const option of restyled) {
      expect(option.shots.some((s) => s.effect === "focus")).toBe(false);
    }
  });

  it("ranks directions per project type and creator taste", () => {
    const interviewTop = reelDirections(
      threeShotTimeline,
      "interview",
      neutralTaste,
    )[0];
    const storyTop = reelDirections(
      threeShotTimeline,
      "story",
      neutralTaste,
    )[0];
    const promoTop = reelDirections(
      threeShotTimeline,
      "promo",
      neutralTaste,
    )[0];

    expect(interviewTop.name).toBe("Steady push");
    expect(storyTop.name).toBe("Cinematic drift");
    expect(promoTop.name).toBe("Focus pull");

    // Explicit taste preference overrides default project ranking
    const preferCinematicInterview = setChoice(
      neutralTaste,
      "interview",
      "cinematic",
      "prefer",
    );
    expect(
      reelDirections(
        threeShotTimeline,
        "interview",
        preferCinematicInterview,
      )[0].name,
    ).toBe("Cinematic drift");

    // Learned taste preference promotes preferred effect
    const learnedFocusStory = [1, 1, 1].reduce(
      (t, d) => vote(t, "focus", d, "story", "proposal"),
      neutralTaste,
    );
    expect(
      reelDirections(threeShotTimeline, "story", learnedFocusStory)[0].name,
    ).toBe("Focus pull");

    // Positive note cues influence ranking; quiet/minimal prefers restrained light accent
    const warmCinematicNote: Taste = {
      note: "Warm cinematic film mood",
      votes: {},
    };
    expect(
      reelDirections(threeShotTimeline, "interview", warmCinematicNote)[0].name,
    ).toBe("Cinematic drift");

    const quietNote: Taste = { note: "Quiet, minimal transitions", votes: {} };
    expect(
      reelDirections(threeShotTimeline, "general", quietNote)[0].name,
    ).toBe("Light accent");

    // Explicit prefer overrides a generic cross-project avoid note
    const explicitWins = setChoice(
      { note: "Avoid cinematic", votes: {} },
      "story",
      "cinematic",
      "prefer",
    );
    expect(
      reelDirections(threeShotTimeline, "story", explicitWins)[0].name,
    ).toBe("Cinematic drift");

    // Disabled taste ignores choices, learned votes, and notes
    const disabled: Taste = {
      ...setChoice(
        { note: "No push, warm cinematic", votes: { push: -5 } },
        "interview",
        "push",
        "avoid",
      ),
      enabled: false,
    };
    expect(
      reelDirections(threeShotTimeline, "interview", disabled)[0].name,
    ).toBe("Steady push");
  });

  it("handles empty, invalid, and unknown projectType inputs safely", () => {
    expect(reelDirections([], "general", neutralTaste)).toEqual([]);
    expect(
      reelDirections(
        [{ start: 0, end: 0.05, zoom: 1, muted: false, title: "" }],
        "general",
        neutralTaste,
      ),
    ).toEqual([]);

    const fallback = reelDirections(
      threeShotTimeline,
      "unknown" as ProjectType,
      neutralTaste,
    );
    expect(fallback).toEqual(
      reelDirections(threeShotTimeline, "general", neutralTaste),
    );
  });
});
