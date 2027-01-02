// Starting a separate hardware audio clock for every take can stall the
// playhead at each splice, especially on high-latency audio devices.
export class PreviewAudio {
  private context?: AudioContext;
  private connected = new WeakSet<HTMLVideoElement>();

  // Call directly from the play gesture. Native video still controls mute,
  // seeking and playback. Never reroute a cross-origin video through Web Audio.
  play(videos: HTMLVideoElement[]) {
    if (typeof AudioContext === "undefined" || (!this.context && videos.length < 2)) return;
    const local = videos.filter(video => {
      const src = video.currentSrc || video.src;
      return src && new URL(src, location.href).origin === location.origin;
    });
    if (!this.context && local.length !== videos.length) return;

    try {
      const context = this.context ??= new AudioContext();
      const connect = () => {
        if (context !== this.context || context.state !== "running") return;
        for (const video of local) {
          if (this.connected.has(video)) continue;
          context.createMediaElementSource(video).connect(context.destination);
          this.connected.add(video);
        }
      };
      if (context.state === "running") connect();
      else void context.resume().then(connect).catch(() => {});
    } catch {
      // A browser without available audio contexts keeps native playback.
    }
  }

  dispose() {
    const context = this.context;
    this.context = undefined;
    if (context) void context.close().catch(() => {});
  }
}
