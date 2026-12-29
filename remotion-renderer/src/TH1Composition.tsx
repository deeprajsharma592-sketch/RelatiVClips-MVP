import React, {useMemo} from "react";
import {AbsoluteFill, Img, OffthreadVideo, Sequence, Video, useCurrentFrame, useRemotionEnvironment, useVideoConfig} from "remotion";
import {TH1Board} from "./TH1Board";
import {easeOut, th1Captions, th1FlowLayouts, th1Shot, th1Transition, titleLines} from "./th1-math";
import type {TH1Plan, TH1Layout} from "./th1-math";
import type {RelatiVEditProps} from "./types";
import {activeSegment, cropForTrack, effectiveLayersForDocument} from "./edit-math";
import {resolveMotionDesign, useMotionFonts} from "./templates";

const fill: React.CSSProperties = {width: "100%", height: "100%", objectFit: "cover"};
const shadow = "0 3px 5px rgba(0,0,0,.75), 0 5px 24px rgba(0,0,0,.65)";
const fonts = resolveMotionDesign(undefined);

function hostBox(layout: TH1Layout, matted: boolean): React.CSSProperties {
  switch (layout) {
    case "bubble": return {left: 48, top: 78, width: 352, height: 352, borderRadius: "50%", boxShadow: "0 6px 24px #0006"};
    case "insert": return {inset: 0, opacity: 0}; // Keep speech running.
    case "split": return {inset: "960px 0 0"};
    case "light": case "dark":
      if (!matted) return {inset: "1380px 40px 0", borderRadius: "32px 32px 0 0"};
  }
  return {inset: 0};
}

function shotBox(layout: TH1Layout): React.CSSProperties {
  switch (layout) {
    case "split": return {inset: "0 0 960px"};
    case "bubble": return {inset: 0};
    case "insert": return {inset: "90px 64px", borderRadius: 30};
    default: return {inset: "350px 84px 735px", borderRadius: 30};
  }
}

// Fit the real ink width. Re-measure after the embedded Inter fonts have loaded.
function Line({text, size, limit = 910, style}: {
  text: string; size: number; limit?: number; style?: React.CSSProperties;
}) {
  const fit = React.useCallback((node: HTMLDivElement | null) => {
    if (!node) return;
    const measure = () => {
      if (!node.isConnected) return;
      node.style.fontSize = size + "px";
      if (node.offsetWidth > limit) node.style.fontSize = Math.floor(size * limit / node.offsetWidth) + "px";
    };
    measure();
    void document.fonts.ready.then(measure);
  }, [size, limit, text]);
  return <div ref={fit} style={{width: "max-content", margin: "0 auto", fontSize: size, lineHeight: 1.08, letterSpacing: "-0.048em", whiteSpace: "nowrap", ...style}}>{text}</div>;
}

function Headline({title, age, layout, opacity = 1}: {title: string; age: number; layout: TH1Layout; opacity?: number}) {
  const split = layout === "split";
  const [setup, payoff] = titleLines(split ? title.toUpperCase() : title);
  const intro = easeOut(age / (split ? 0.54 : 0.32));
  const reveal = split ? intro : easeOut((age - 0.09) / 0.34);
  return <div style={{
    position: "absolute", inset: split ? "635px 0 960px" : "70px 0 1600px",
    overflow: "hidden", display: "flex", flexDirection: "column", justifyContent: split ? "flex-end" : "center",
    paddingBottom: split ? 32 : 0, opacity,
    background: split ? "linear-gradient(transparent,#000b)" : undefined,
    textShadow: split ? shadow : undefined,
  }}>
    <div style={{transform: split ? `translateX(${(1-intro)*1080}px)` : undefined}}>
      {setup && <Line text={setup} size={split ? 74 : 55} style={{
        fontWeight: split ? 800 : 700, opacity: intro,
        transform: `translateY(${(1-intro)*22}px)`,
      }} />}
      <div data-riv-title="" style={{width: "max-content", margin: "0 auto", opacity: reveal, transform: `translateY(${(1-reveal)*34}px)`}}>
        <Line text={payoff} size={split ? 80 : 95} style={{color: split ? "#FFD766" : undefined}} />
        {!split && <div style={{height: 8, background: "#E32032", borderRadius: 5, marginTop: 10,
          transformOrigin: "left", transform: `scaleX(${easeOut((age - 0.24) / 0.4)})`}} />}
      </div>
    </div>
  </div>;
}

export function TH1Composition({plan, sourceSrc, posterSrc, brollUrls, muted, doc, layers}: RelatiVEditProps & {plan: TH1Plan}) {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const MediaVideo = useRemotionEnvironment().isRendering ? OffthreadVideo : Video;
  useMotionFonts(fonts, true);
  const captions = useMemo(() => th1Captions(plan), [plan]);
  const sceneLayouts = useMemo(() => th1FlowLayouts(plan.runs), [plan]);
  const visible = effectiveLayersForDocument(doc, layers);
  const shot = th1Shot(plan, frame, fps, brollUrls);
  const t = frame / fps;
  const run = shot?.run;
  const runIndex = run ? plan.runs.indexOf(run) : -1;
  const layout = visible.layout && shot ? shot.layout : "face";
  const board = layout === "dark" || layout === "light";
  const light = layout === "light";
  const matted = plan.matted === true;
  // Reuse the tracked face for landscape sources. A full-width portrait
  // source has no sideways crop, so pin the vertical crop near head height.
  const segment = activeSegment(doc, t);
  const track = segment?.type === "single_face" ? segment.crops?.[0] : undefined;
  const crop = !matted && track?.keyframes?.length ? cropForTrack(track, t) : null;
  const focus = plan.focus ?? {
    x: crop ? crop.x + crop.w / 2 : .5,
    y: crop ? crop.y + crop.h * .32 : .32,
  };
  const hostStyle = {...fill, objectPosition: `${focus.x*100}% ${focus.y*100}%`};
  const caption = visible.captions && captions.find(c => frame >= Math.round(c.start*fps) && frame < Math.round(c.end*fps));
  const title = visible.hero && run?.layout === layout ? run.title.trim() : "";
  const emphasis = layout === "face" && title && caption &&
    caption.text.toLowerCase().includes(title.toLowerCase());
  const media = shot?.src && visible.layout && layout !== "face";
  const artStyle: React.CSSProperties = {...fill, objectFit: "contain"};
  // Smoothly move the presenter between the bottom board window and full-frame
  // face on the last 0.45 s before a layout change (matches the matte prepass).
  const transition = th1Transition(plan.runs, run, frame, fps);
  const faceP = transition.active ? transition.face : layout === "face" ? 1 : 0;
  const boardOpacity = board ? (transition.active ? transition.graphicOpacity : 1) : 0;
  const boardLight = layout === "light" || (transition.active && transition.boardLight);
  const containerBg = boardLight ? "#ECEBE8" : "#080809";
  const box: React.CSSProperties = !matted && (layout === "face" || board)
    ? { left: 40 * (1 - faceP), right: 40 * (1 - faceP), top: 1380 * (1 - faceP), bottom: 0,
        borderRadius: `${32 * (1 - faceP)}px ${32 * (1 - faceP)}px 0 0` }
    : hostBox(layout, matted);
  const captionTop = transition.active ? 1270 + 150 * faceP
    : board ? 1270 : layout === "split" ? 1012 : layout === "face" ? 1420 : 1300;
  const faceCaptionSize = emphasis ? 92 : 76;
  const captionSize = layout === "split" ? 48 : layout === "bubble" || layout === "insert" ? 55
    : Math.round(55 + (faceCaptionSize - 55) * faceP);
  const pillAlpha = boardLight ? Math.max(0, 1 - faceP) : 0;
  const captionShadow = board || layout === "face"
    ? `0 3px 5px rgba(0,0,0,${.75 * faceP}), 0 5px 24px rgba(0,0,0,${.65 * faceP})`
    : shadow;
  return <AbsoluteFill style={{backgroundColor: "#080809"}}>
    <div style={{position: "absolute", width: 1080, height: 1920, overflow: "hidden", transformOrigin: "top left",
      transform: `scale(${width/1080},${height/1920})`, fontFamily: "Inter, sans-serif", fontWeight: 800,
      color: light ? "#111114" : "#FAFAF8", background: containerBg}}>
      {media && shot.src && <Sequence from={shot.from} layout="none">
        <div style={{position:"absolute", overflow:"hidden", ...shotBox(layout), zIndex: board ? 1 : undefined}}>
          {/\.image$|\.(png|jpe?g|webp|avif)(?:$|[?#])/i.test(shot.asset ?? "") || /\.(png|jpe?g|webp|avif)(?:$|[?#])/i.test(shot.src)
            ? <Img src={shot.src} style={artStyle}/>
            : <MediaVideo src={shot.src} style={artStyle} muted/>}
        </div>
      </Sequence>}
      <div style={{position: "absolute", overflow: "hidden", ...box}}>
        {sourceSrc ? <MediaVideo src={sourceSrc} muted={Boolean(muted)} style={hostStyle}/>
          : posterSrc ? <Img src={posterSrc} style={hostStyle}/> : null}
      </div>
      {board && run && !media && <div style={{position: "absolute", inset: 0, opacity: boardOpacity,
        transform: `translateY(${-28 * (1 - boardOpacity)}px)`}}>
        <TH1Board run={run} t={t} variant={plan.variant} layouts={sceneLayouts[runIndex]}/>
      </div>}
      {run && title && (board || layout === "split") &&
        <Headline title={title} age={t-run.t0} layout={layout} opacity={board ? boardOpacity : 1}/>}
      {caption && <div style={{position: "absolute", left: 0, width: "100%",
        top: captionTop,
        transform: `translateY(calc(-50% + ${(1-easeOut((t-caption.start)/.12))*9}px))`,
        textShadow: captionShadow, color: "#fff"}}>
        <Line text={emphasis ? caption.text.toUpperCase() : caption.text}
          size={captionSize}
          style={pillAlpha > .002 ? {background: `rgba(24,24,25,${(.91 * pillAlpha).toFixed(3)})`,
            padding: "7px 15px 9px", borderRadius: 10} : undefined}/>
      </div>}
    </div>
  </AbsoluteFill>;
}
