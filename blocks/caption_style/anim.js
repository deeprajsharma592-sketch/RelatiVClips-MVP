// caption_style — word-level captions from transcript timings.
//
// The entrance/exit is dispatched by name through the shared text-preset
// registry (`captions[].anim` in edit.json, or the legacy
// `caption_style.params.motion`). Per-word stagger comes from the word
// timings; emphasis words get the style colour as a state change (not an
// animated colour tween), so only transform/opacity/filter are animated.
//
// Every group is a timed .clip; only its children are tweened (contract 5).
window.HF_BLOCKS = window.HF_BLOCKS || {};
window.HF_BLOCKS.caption_style = function (tl, id, p, meta) {
  var groups = (meta && meta.groups) || [];
  var base = p.base_color || "#F5F5F5";
  var hot = p.highlight_color || p.emphasis_color || "#FFE45E";

  if (window.HF_ANIM && window.HF_ANIM.animateGroup) {
    window.HF_ANIM.animateGroup(tl, id, p, meta);
    if (window.HF_ANIM.applyEmphasis && !p.pill) {
      window.HF_ANIM.applyEmphasis(tl, meta, hot, base);
    }
    return;
  }

  // Defensive fallback if an old project is rendered without the shared
  // registry: keep the original single-group pop so the render is never static.
  groups.forEach(function (g) {
    var inner = "#" + g.id + "-in";
    var dur = Math.max(0.12, Number(g.duration || 0.5));
    var inD = Math.min(0.22, Math.max(0.08, dur * 0.5));
    var outD = Math.min(0.14, Math.max(0.06, dur * 0.25));
    tl.fromTo(inner, { opacity: 0, y: 36 }, {
      opacity: 1, y: 0, duration: inD, ease: "power3.out", immediateRender: false
    }, g.start);
    tl.to(inner, { opacity: 0, duration: outD, ease: "power2.in" },
      Math.max(g.start + inD, g.start + dur - outD));
  });
};
