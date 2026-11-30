// shake — screen shake on the source footage, with a seeded motion-blur ramp.
//
// Deterministic by contract: the jitter is a seeded LCG. The seed comes from
// `fx.seed` (edit.json) or `params.seed`; if neither is set a stable seed is
// derived from the effect id. There is no Math.random, no Date.now and no
// timer, so two renders of the same input decode to identical frames.
window.HF_BLOCKS = window.HF_BLOCKS || {};
window.HF_BLOCKS.shake = function (tl, id, p, meta) {
  var target = meta.source;
  var dur = Math.max(0.08, Number.isFinite(meta.duration) ? meta.duration : 0.5);
  var intensity = p.intensity == null ? 0.5 : p.intensity;
  var freq = p.frequency == null ? 6 : p.frequency;
  var decay = p.decay == null ? 0.6 : p.decay;
  var rot = p.rotation == null ? 0.6 : p.rotation;
  var smear = p.motion_blur == null ? 0 : p.motion_blur;

  var seed = Number(p.seed) >>> 0;
  if (!seed) {
    seed = 2166136261;
    for (var c = 0; c < id.length; c++) seed = (seed ^ id.charCodeAt(c)) * 16777619 >>> 0;
  }
  function rnd() {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967295;
  }

  var steps = Math.max(2, Math.round(dur * freq * 2));
  var keyframes = [];
  for (var i = 0; i < steps; i++) {
    var t = i / steps;
    var falloff = Math.pow(1 - t, Math.max(0.05, decay * 2));
    var ampX = intensity * 34 * falloff;
    var ampY = intensity * 26 * falloff;
    keyframes.push({
      x: (rnd() * 2 - 1) * ampX,
      y: (rnd() * 2 - 1) * ampY,
      rotation: (rnd() * 2 - 1) * rot * intensity * falloff,
      scaleX: 1 + smear * 0.05 * falloff,
      scaleY: 1 - smear * 0.012 * falloff,
      duration: dur / steps,
      ease: "none"
    });
  }
  keyframes.push({ x: 0, y: 0, rotation: 0, scaleX: 1, scaleY: 1, duration: 0.001, ease: "none" });

  tl.set(target, {
    x: 0, y: 0, rotation: 0, scaleX: 1, scaleY: 1, filter: "blur(0px)",
    transformOrigin: "50% 50%"
  }, meta.start);
  tl.to(target, { keyframes: keyframes }, meta.start);

  // Fake motion blur: ramp a small blur during the fastest part of the shake,
  // then settle. Filter-only, so layout is never touched.
  if (smear > 0) {
    var blurDur = Math.min(0.16, dur * 0.35);
    var peak = Math.max(1.5, smear * 7).toFixed(2) + "px";
    tl.fromTo(target, { filter: "blur(0px)" },
      { filter: "blur(" + peak + ")", duration: blurDur, ease: "power2.out", immediateRender: false },
      meta.start);
    tl.to(target, { filter: "blur(0px)", duration: Math.max(0.12, dur - blurDur), ease: "power2.inOut" },
      meta.start + blurDur);
  }
};
