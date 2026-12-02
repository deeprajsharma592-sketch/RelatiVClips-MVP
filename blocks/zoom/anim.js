// zoom — camera moves on the source footage.
//
// Three modes share one transform so two heavy moves can never fight:
//   punch_zoom  quick push, hold, ease back (the Hormozi beat);
//   slow_push   gentle continuous push for the whole window, no release;
//   motion_blur blur ramp + 2% push, used as a cheap "whip" accent.
//
// No randomness and no wall clock: the move is a pure function of timeline
// time. `immediateRender: false` keeps fromTo tweens from painting frame 0.
window.HF_BLOCKS = window.HF_BLOCKS || {};
window.HF_BLOCKS.zoom = function (tl, id, p, meta) {
  var target = meta.source;
  var start = meta.start;
  var dur = Math.max(0.1, Number.isFinite(meta.duration) ? meta.duration : 0.5);
  var end = start + dur;
  var scale = p.scale == null ? 1.12 : p.scale;
  var mode = p.mode || "punch_zoom";
  var ease = p.easing || (mode === "slow_push" ? "none" : "power3.out");
  var hold = p.hold == null ? 0.6 : p.hold;
  var smear = p.motion_blur == null ? 0 : p.motion_blur;
  var origins = {
    center: "50% 50%",
    top: "50% 18%",
    bottom: "50% 82%",
    left: "18% 50%",
    right: "82% 50%"
  };

  tl.set(target, {
    transformOrigin: origins[p.origin] || origins.center,
    filter: "blur(0px)"
  }, start);

  if (mode === "slow_push") {
    tl.fromTo(target, { scale: 1 },
      { scale: scale, duration: dur, ease: ease, immediateRender: false }, start);
  } else if (mode === "motion_blur") {
    var blurPeak = Math.max(1.5, smear * 8).toFixed(2) + "px";
    tl.fromTo(target, { scale: 1, filter: "blur(0px)" },
      { scale: scale, filter: "blur(" + blurPeak + ")", duration: Math.min(0.14, dur * 0.5),
        ease: "power3.out", immediateRender: false }, start);
    tl.to(target, { scale: 1, filter: "blur(0px)", duration: Math.max(0.12, dur * 0.5),
      ease: "power2.inOut" }, start + Math.min(0.14, dur * 0.5));
  } else {
    var inDur = Math.min(p.dur == null ? 0.34 : Math.max(0.05, Number(p.dur)), dur * 0.45);
    var outDur = Math.min(0.32, dur * 0.35);
    var outStart = Math.min(end - outDur, Math.max(start + inDur, start + hold));
    tl.fromTo(target, { scale: 1 },
      { scale: scale, duration: inDur, ease: ease, immediateRender: false }, start);
    tl.to(target, { scale: 1, duration: outDur, ease: "power2.inOut" },
      Math.max(outStart, start + inDur));
    if (smear > 0) {
      var peak = Math.max(1.5, smear * 7).toFixed(2) + "px";
      tl.fromTo(target, { filter: "blur(0px)" },
        { filter: "blur(" + peak + ")", duration: inDur, ease: "power2.out",
          immediateRender: false }, start);
      tl.to(target, { filter: "blur(0px)", duration: outDur, ease: "power2.inOut" },
        Math.max(outStart, start + inDur));
    }
  }
};
