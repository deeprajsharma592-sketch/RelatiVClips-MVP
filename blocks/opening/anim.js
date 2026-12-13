/* Shared by HyperFrames and the development preview. Pure timeline-time motion. */
(function (root) {
  const durations = {flash_fast: 0.19, flash_slow: 0.6, zoom_in: 0.4, zoom_out: 0.5, none: 0};
  function sample(type, time) {
    if (time < 0) return {opacity: 0, scale: 1};
    const d = durations[type] || 0;
    const u = d ? Math.min(1, time / d) : 1;
    const ease = 1 - Math.pow(1 - u, 3);
    if (type === 'zoom_in') return {opacity: 0, scale: 1 + .15 * ease};
    if (type === 'zoom_out') return {opacity: 0, scale: 1.25 - .25 * ease};
    const peak = type === 'flash_fast' ? .04 : .1;
    const opacity = d && time < d ? .96 * (time < peak ? time / peak : Math.pow(1 - (time - peak) / (d - peak), 2)) : 0;
    return {opacity, scale: 1};
  }
  function paint(camera, flash, type, time) {
    const s = sample(type, time);
    camera.style.transform = `scale(${s.scale})`;
    flash.style.opacity = String(s.opacity);
  }
  function animate(tl, camera, flash, props) {
    const d = durations[props.type] || 0;
    if (!d) return;
    const state = {t: 0};
    paint(camera, flash, props.type, 0);
    tl.fromTo(state, {t: 0}, {t: d, duration: d, ease: 'none', immediateRender: false,
      onUpdate: () => paint(camera, flash, props.type, state.t)}, props.start || 0);
  }
  root.RelativOpening = {durations, sample, paint, animate};
  if (typeof module !== 'undefined') module.exports = root.RelativOpening;
})(typeof window !== 'undefined' ? window : globalThis);
