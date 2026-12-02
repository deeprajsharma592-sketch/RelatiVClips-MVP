// Shared text-animation registry (browser preview + Hyperframes renderer).
//
// One contract with composer/presets.py: the seven names, their in/hold/out
// behaviour, per-word stagger and the emphasis rule live only here on the JS
// side. Everything animates transform/opacity/filter only, so the paused
// timeline is cheap to seek and stays 60fps in the browser preview.
//
// Every tween is placed on the project's single paused timeline. No timers, no
// Math.random, no wall clock: the output depends only on timeline time.
window.HF_ANIM = window.HF_ANIM || {};

(function () {
  "use strict";

  var TEXT_PRESETS = {
    swipe_up: {
      enter: { opacity: 0, x: 0, y: 64, scale: 1, filter: "blur(0px)" },
      exit: { opacity: 0, y: -28 },
      inDur: 0.24,
      outDur: 0.16,
      ease: "power3.out",
      emphasisScale: 1.0,
      sfx: "whoosh"
    },
    swipe_down: {
      enter: { opacity: 0, x: 0, y: -64, scale: 1, filter: "blur(0px)" },
      exit: { opacity: 0, y: 28 },
      inDur: 0.24,
      outDur: 0.16,
      ease: "power3.out",
      emphasisScale: 1.0,
      sfx: "whoosh"
    },
    swipe_left: {
      enter: { opacity: 0, x: 72, y: 0, scale: 1, filter: "blur(0px)" },
      exit: { opacity: 0, x: -30 },
      inDur: 0.24,
      outDur: 0.16,
      ease: "power3.out",
      emphasisScale: 1.0,
      sfx: "whoosh"
    },
    swipe_right: {
      enter: { opacity: 0, x: -72, y: 0, scale: 1, filter: "blur(0px)" },
      exit: { opacity: 0, x: 30 },
      inDur: 0.24,
      outDur: 0.16,
      ease: "power3.out",
      emphasisScale: 1.0,
      sfx: "whoosh"
    },
    bounce_scale: {
      enter: { opacity: 0, x: 0, y: 0, scale: 0.7, filter: "blur(0px)" },
      exit: { opacity: 0, scale: 0.9 },
      inDur: 0.30,
      outDur: 0.16,
      ease: "back.out(2.2)",
      emphasisScale: 1.08,
      sfx: "pop"
    },
    blur_scale: {
      enter: { opacity: 0, x: 0, y: 0, scale: 0.9, filter: "blur(10px)" },
      exit: { opacity: 0, scale: 0.96, filter: "blur(4px)" },
      inDur: 0.28,
      outDur: 0.16,
      ease: "expo.out",
      emphasisScale: 1.06,
      sfx: "pop"
    },
    pop: {
      enter: { opacity: 0, x: 0, y: 0, scale: 0.82, filter: "blur(0px)" },
      exit: { opacity: 0, scale: 0.92 },
      inDur: 0.18,
      outDur: 0.14,
      ease: "back.out(1.7)",
      emphasisScale: 1.08,
      sfx: "pop"
    }
  };

  var ORDER = ["swipe_up", "swipe_down", "swipe_left", "swipe_right", "bounce_scale", "blur_scale", "pop"];
  var ALIASES = {
    slide_up: "swipe_up",
    slide_down: "swipe_down",
    slide_left: "swipe_left",
    slide_right: "swipe_right",
    scale: "bounce_scale",
    blur: "blur_scale"
  };

  function presetFor(name) {
    var key = String(name || "").toLowerCase();
    key = ALIASES[key] || key;
    return TEXT_PRESETS[key] || TEXT_PRESETS.pop;
  }

  function presetName(name, index) {
    var key = String(name || "").toLowerCase();
    if (!key || key === "mixed") return ORDER[index % ORDER.length];
    return ALIASES[key] || (TEXT_PRESETS[key] ? key : "pop");
  }

  function clampDuration(value, fallback) {
    var n = Number(value);
    if (!isFinite(n) || n <= 0) return fallback;
    return Math.max(0.18, Math.min(0.35, n));
  }

  // Animate one caption group: words enter on their own timings (per-word
  // stagger), hold, then the whole group exits together. The timed element
  // itself is never tweened; only its children.
  function animateGroup(tl, id, params, meta) {
    params = params || {};
    var groups = (meta && meta.groups) || [];
    var emphasis = (meta && meta.emphasis) || [];
    var emphasisSet = {};
    emphasis.forEach(function (i) { emphasisSet[Number(i)] = true; });

    groups.forEach(function (group, groupIndex) {
      var name = presetName((params && (params.anim || params.motion)) || "", groupIndex);
      var preset = presetFor(name);
      var inner = "#" + group.id + "-in";
      var groupStart = Number(group.start || 0);
      var groupEnd = groupStart + Math.max(0.12, Number(group.duration || 0.5));
      var available = Math.max(0.12, groupEnd - groupStart);
      // Never let an entrance/exit overrun the caption group: rapid word groups
      // are exactly where a fixed 0.24 s tween used to bleed into the next one.
      var inDur = Math.min(clampDuration(params.in_dur == null ? preset.inDur : params.in_dur, 0.24), Math.max(0.08, available * 0.5));
      var outDur = Math.min(params.out_dur == null ? 0.2 : clampDuration(params.out_dur, 0.1), Math.max(0.08, available * 0.25));
      if (inDur + outDur > available) {
        var fit = available / (inDur + outDur);
        inDur = Math.max(0.06, inDur * fit);
        outDur = Math.max(0.06, outDur * fit);
      }
      var outAt = Math.max(groupStart + inDur, groupEnd - outDur);
      var words = group.words || [];
      var enterFrom = {
        opacity: preset.enter.opacity,
        x: preset.enter.x,
        y: preset.enter.y,
        scale: preset.enter.scale,
        filter: preset.enter.filter
      };

      // The wrapper is visible for the whole group; the words carry the motion.
      tl.set(inner, { opacity: 1, x: 0, y: 0, scale: 1, filter: "blur(0px)" }, groupStart);

      if (!words.length) {
        // A group without word metadata must still animate; otherwise legacy
        // EDLs and synthetic groups render as static text.
        tl.fromTo(
          inner,
          enterFrom,
          {
            opacity: 1,
            x: 0,
            y: 0,
            scale: 1,
            filter: "blur(0px)",
            duration: inDur,
            ease: params.ease || preset.ease,
            immediateRender: false
          },
          groupStart
        );
      }

      words.forEach(function (word, wordIndex) {
        var sel = "#" + word.id;
        var wordStart = Math.max(groupStart, Number(word.start || groupStart));
        // Per-word stagger: each word lands on its own spoken timestamp, but
        // never later than a quarter of the group so a slow word still reads.
        wordStart = Math.min(wordStart, groupStart + Math.min(0.28, 0.07 * wordIndex + 0.08));
        var startFrom = Object.assign({}, enterFrom);
        // Keep words invisible before their stagger cue so CSS opacity: 1 does
        // not leak upcoming words alongside an animating first word.
        tl.set(sel, { opacity: 0 }, 0);
        tl.fromTo(
          sel,
          startFrom,
          {
            opacity: 1,
            x: 0,
            y: 0,
            scale: emphasisSet[wordIndex] ? preset.emphasisScale : 1,
            filter: "blur(0px)",
            duration: inDur,
            ease: params.ease || preset.ease,
            immediateRender: false
          },
          wordStart
        );
      });

      tl.to(
        inner,
        {
          opacity: preset.exit.opacity == null ? 0 : preset.exit.opacity,
          x: preset.exit.x == null ? 0 : preset.exit.x,
          y: preset.exit.y == null ? 0 : preset.exit.y,
          scale: preset.exit.scale == null ? 1 : preset.exit.scale,
          filter: preset.exit.filter == null ? "blur(0px)" : preset.exit.filter,
          duration: outDur,
          ease: "power2.in"
        },
        outAt
      );
      tl.set(inner, { opacity: 0 }, groupEnd + 0.001);
    });
  }

  // Emphasis is a state change, not an animated property: set the colour for
  // the word's spoken window, then restore. Kept separate so animateGroup can
  // be reused by the browser preview without knowing the caption palette.
  function applyEmphasis(tl, meta, color, baseColor) {
    var groups = (meta && meta.groups) || [];
    var emphasis = (meta && meta.emphasis) || [];
    if (!emphasis.length || !color) return;
    groups.forEach(function (group) {
      var active = (group.emphasis && group.emphasis.length) ? group.emphasis : emphasis;
      (group.words || []).forEach(function (word, wordIndex) {
        if (active.indexOf(wordIndex) < 0) return;
        var sel = "#" + word.id;
        var start = Number(word.start || group.start || 0);
        var end = Number(word.end || (start + 0.2));
        tl.set(sel, { color: color }, start);
        tl.set(sel, { color: baseColor || "#FFFFFF" }, Math.max(start + 0.05, end));
      });
    });
  }

  var HERO_PRESETS = Object.assign(
    {
      slam_scale: {
        enter: { opacity: 0, x: 0, y: 0, scale: 1.4, filter: "blur(14px)" },
        exit: { opacity: 0, filter: "blur(8px)" },
        inDur: 0.32,
        outDur: 0.16,
        ease: "expo.out",
        emphasisScale: 1.0,
        sfx: "hit"
      }
    },
    {
      swipe_up: TEXT_PRESETS.swipe_up,
      swipe_down: TEXT_PRESETS.swipe_down,
      swipe_left: TEXT_PRESETS.swipe_left,
      swipe_right: TEXT_PRESETS.swipe_right,
      bounce_scale: TEXT_PRESETS.bounce_scale,
      blur_scale: TEXT_PRESETS.blur_scale
    }
  );

  function heroPresetFor(name) {
    var key = String(name || "").toLowerCase();
    key = ALIASES[key] || key;
    return HERO_PRESETS[key] || HERO_PRESETS.slam_scale;
  }

  window.HF_ANIM.TEXT_PRESETS = TEXT_PRESETS;
  window.HF_ANIM.HERO_PRESETS = HERO_PRESETS;
  window.HF_ANIM.ORDER = ORDER;
  window.HF_ANIM.presetFor = presetFor;
  window.HF_ANIM.heroPresetFor = heroPresetFor;
  window.HF_ANIM.presetName = presetName;
  window.HF_ANIM.animateGroup = animateGroup;
  window.HF_ANIM.applyEmphasis = applyEmphasis;
})();
