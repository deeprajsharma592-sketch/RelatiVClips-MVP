// caption_style — word-level captions from transcript timings.
// Every group is a timed .clip; only its inner wrapper is tweened (contract rule 5).
window.HF_BLOCKS = window.HF_BLOCKS || {};
window.HF_BLOCKS.caption_style = function (tl, id, p, meta) {
  var groups = meta.groups || [];
  var base = "#F5F5F5";
  var hot = p.highlight_color || "#FFE45E";
  var motions = ["swipe_up", "blur_scale", "swipe_left", "bounce_scale", "swipe_down", "swipe_right"];
  groups.forEach(function (g, index) {
    var inner = "#" + g.id + "-in";
    var start = g.start;
    var end = g.start + g.duration;
    var inDur = Math.min(0.32, g.duration * 0.4);
    var outDur = Math.min(0.14, g.duration * 0.2);
    var motion = p.motion && p.motion !== "mixed" ? p.motion : motions[index % motions.length];
    var from = { opacity: 0, x: 0, y: 0, scale: 1, filter: "blur(0px)" };
    if (motion === "swipe_up") from.y = 48;
    if (motion === "swipe_down") from.y = -48;
    if (motion === "swipe_left") from.x = 64;
    if (motion === "swipe_right") from.x = -64;
    if (motion === "bounce_scale") from.scale = 0.76;
    if (motion === "blur_scale") { from.scale = 0.88; from.filter = "blur(8px)"; }

    tl.fromTo(
      inner,
      from,
      { opacity: 1, x: 0, y: 0, scale: 1, filter: "blur(0px)", duration: inDur,
        ease: motion === "bounce_scale" ? "back.out(1.4)" : "power4.out" },
      start
    );
    tl.to(inner, { opacity: 0, duration: outDur, ease: "none" }, Math.max(start + inDur, end - outDur));
    tl.set(inner, { opacity: 0 }, end);

    (g.words || []).forEach(function (w) {
      var sel = "#" + w.id;
      tl.fromTo(sel, { color: base }, { color: hot, duration: 0.06, ease: "none" }, w.start);
      tl.to(sel, { color: base, duration: 0.06, ease: "none" }, Math.max(w.start + 0.06, w.end - 0.06));
    });
  });
};
