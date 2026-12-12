(function (root) {
  function frames(fps) { return Math.max(1, Math.floor(.75 * fps + .5)); }
  function sample(time, fps) {
    const d = frames(fps) / fps;
    if (time < 0 || time >= d) return 0;
    return .3 * Math.min(1, time / .1, (d - time) / .15);
  }
  function paint(node, time, fps) { node.style.opacity = String(sample(time, fps)); }
  function animate(tl, node, props) {
    const d = frames(props.fps || 30) / (props.fps || 30);
    const state = {t: 0};
    paint(node, -1, props.fps || 30);
    tl.fromTo(state, {t: 0}, {t: d, duration: d, ease: 'none', immediateRender: false,
      onUpdate: () => paint(node, state.t, props.fps || 30)}, props.start);
  }
  root.RelativColorLayer = {frames, sample, paint, animate};
  if (typeof module !== 'undefined') module.exports = root.RelativColorLayer;
})(typeof window !== 'undefined' ? window : globalThis);
