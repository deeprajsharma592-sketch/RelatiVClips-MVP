"use client";

import { useEffect, useRef, useState } from "react";
import {
  ATLAS_CELL_SPAN,
  ATLAS_COLS,
  ATLAS_INSET_PAD,
  ATLAS_ROWS,
  LOGIN_ATLAS_MEDIA,
  selectAtlasVideoSrc,
} from "./loginMontageMedia";
import styles from "./login.module.css";

interface LoginVideoMontageProps {
  reducedMotion: boolean;
  userPaused: boolean;
}

const VERTEX_SHADER_SRC = `
attribute vec2 aPos;
void main() {
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`;

/**
 * Single-pass WebGL fragment shader for the right-hand angled showcase pane:
 * - Decodes ALL 15 curated RelatiV R2 clips through ONE hidden <video> atlas
 * - Tilts the gallery into a sleek -28 deg diagonal streaming wall
 * - Assigns 3 disjoint clips per column (5 columns x 3 clips = 15 unique clips)
 *   so alternating columns glide continuously up-right / down-left from edge to
 *   edge without cross-column repeats.
 */
const FRAGMENT_SHADER_SRC = `
precision highp float;

uniform sampler2D uTex;
uniform vec2 uRes;
uniform float uTime;

const float ATLAS_COLS = ${ATLAS_COLS.toFixed(1)};
const float ATLAS_ROWS = ${ATLAS_ROWS.toFixed(1)};
const float PAD = ${ATLAS_INSET_PAD.toFixed(4)};
const float SPAN = ${ATLAS_CELL_SPAN.toFixed(4)};
const float CELL_SRC_ASPECT = 0.6667; // 320x480 (2:3) cell baked into atlas

float roundedBoxSdf(vec2 p, vec2 halfSize, float radius) {
  vec2 q = abs(p) - halfSize + radius;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}

void main() {
  vec2 uv = gl_FragCoord.xy / uRes;
  float aspect = uRes.x / max(uRes.y, 1.0);

  // Aspect-correct centered coordinates, scaled so ~3.5-4.4 tilted columns fill the pane
  vec2 p = (uv - 0.5) * vec2(aspect, 1.0);

  // Diagonal rotation matching the clean angled showcase layout (~ -28 degrees)
  float angle = -0.49;
  float ca = cos(angle);
  float sa = sin(angle);
  vec2 rp = mat2(ca, -sa, sa, ca) * p;

  // Slightly zoom out on narrow mobile strip so more cards stay legible
  float scale = aspect > 1.8 ? 3.9 : 3.2;
  vec2 gridCoords = rp * scale;

  // Portrait card geometry (closer to 9:16 phone frames, crisp bezel spacing)
  float colF = gridCoords.x * 1.18 + 2.5;
  float colIdx = floor(colF);
  float localX = fract(colF);

  float colWrapped = mod(mod(colIdx, ATLAS_COLS) + ATLAS_COLS, ATLAS_COLS);
  float parity = mod(colWrapped, 2.0);
  float dir = parity < 0.5 ? 1.0 : -1.0;
  float speed = mix(0.24, 0.30, mod(colWrapped, 3.0) * 0.5);
  float stagger = mod(colWrapped * 0.37, 1.0);

  float rowF = gridCoords.y * 0.80 + dir * uTime * speed + stagger;
  float rowIdx = floor(rowF);
  float localY = fract(rowF);

  // Disjoint 3-clip reel per column (5 columns x 3 clips = 15 unique clips)
  float rowWrapped = mod(mod(rowIdx, ATLAS_ROWS) + ATLAS_ROWS, ATLAS_ROWS);
  float cellIndex = colWrapped * ATLAS_ROWS + rowWrapped;
  float atlasCol = mod(cellIndex, ATLAS_COLS);
  float atlasRow = floor(cellIndex / ATLAS_COLS);

  // Rounded phone-card SDF with sleek dark seam between tiles
  vec2 localP = vec2(localX, localY) - 0.5;
  vec2 halfSize = vec2(0.455, 0.468);
  float radius = 0.072;
  float sdf = roundedBoxSdf(localP, halfSize, radius);
  float mask = 1.0 - smoothstep(-0.008, 0.008, sdf);

  // Aspect-cover sample inside tile bounds (prevents squashing/stretching)
  float drawAspect = (0.80 / 1.18); // ~0.678 matching 2:3 source cell closely
  vec2 tileUV = clamp((localP + halfSize) / (halfSize * 2.0), 0.0, 1.0);
  vec2 coverUV = tileUV;
  if (drawAspect > CELL_SRC_ASPECT) {
    float scaleY = CELL_SRC_ASPECT / drawAspect;
    coverUV.y = (tileUV.y - 0.5) * scaleY + 0.52;
  } else {
    float scaleX = drawAspect / CELL_SRC_ASPECT;
    coverUV.x = (tileUV.x - 0.5) * scaleX + 0.5;
  }
  coverUV = clamp(coverUV, 0.0, 1.0);

  // Inset UV rect inside the 5x3 atlas (prevents cross-cell bilinear bleeding)
  float atlasU = (atlasCol + PAD + coverUV.x * SPAN) / ATLAS_COLS;
  float atlasV = (ATLAS_ROWS - 1.0 - atlasRow + PAD + coverUV.y * SPAN) / ATLAS_ROWS;

  vec3 clipColor = texture2D(uTex, vec2(atlasU, atlasV)).rgb;

  // Natural crisp color with subtle sheen along rounded card border
  float rim = smoothstep(-0.018, -0.002, sdf) * (1.0 - smoothstep(-0.002, 0.008, sdf));
  vec3 bg = vec3(0.05, 0.05, 0.055);
  vec3 color = mix(bg, clipColor * 0.96, mask);
  color += vec3(0.20, 0.22, 0.26) * rim * 0.55;

  // Very subtle outer vignette for polish while keeping clips bright and vivid
  float edgeFade = smoothstep(0.0, 0.05, uv.x);
  color = mix(vec3(0.094, 0.094, 0.094), color, mix(0.65, 1.0, edgeFade));

  gl_FragColor = vec4(color, 1.0);
}
`;

function compileShader(
  gl: WebGLRenderingContext,
  type: number,
  source: string,
): WebGLShader | null {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

export default function LoginVideoMontage({
  reducedMotion,
  userPaused,
}: LoginVideoMontageProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [pageHidden, setPageHidden] = useState(false);
  const [webglFailed, setWebglFailed] = useState(false);

  const reducedMotionRef = useRef(reducedMotion);
  const userPausedRef = useRef(userPaused);
  const pageHiddenRef = useRef(pageHidden);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    reducedMotionRef.current = reducedMotion;
    userPausedRef.current = userPaused;
    pageHiddenRef.current = pageHidden;

    const video = videoRef.current;
    if (!video) return;
    if (reducedMotion || userPaused || pageHidden) {
      video.pause();
    } else if (video.readyState >= 2) {
      video.play().catch(() => {});
    }
  }, [reducedMotion, userPaused, pageHidden]);

  useEffect(() => {
    const onVisibility = () => setPageHidden(document.hidden);
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    const canvas = canvasRef.current;
    if (!container || !canvas) return;

    const gl = canvas.getContext("webgl", {
      alpha: false,
      antialias: true,
      powerPreference: "high-performance",
      preserveDrawingBuffer: false,
    });
    if (!gl) {
      const id = window.requestAnimationFrame(() => setWebglFailed(true));
      return () => window.cancelAnimationFrame(id);
    }

    const vert = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER_SRC);
    const frag = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SRC);
    if (!vert || !frag) {
      const id = window.requestAnimationFrame(() => setWebglFailed(true));
      return () => window.cancelAnimationFrame(id);
    }

    const program = gl.createProgram();
    if (!program) {
      const id = window.requestAnimationFrame(() => setWebglFailed(true));
      return () => window.cancelAnimationFrame(id);
    }
    gl.attachShader(program, vert);
    gl.attachShader(program, frag);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program);
      const id = window.requestAnimationFrame(() => setWebglFailed(true));
      return () => window.cancelAnimationFrame(id);
    }

    gl.useProgram(program);

    const quadBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
      gl.STATIC_DRAW,
    );

    const posLoc = gl.getAttribLocation(program, "aPos");
    gl.enableVertexAttribArray(posLoc);
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);

    const uTexLoc = gl.getUniformLocation(program, "uTex");
    const uResLoc = gl.getUniformLocation(program, "uRes");
    const uTimeLoc = gl.getUniformLocation(program, "uTime");

    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      1,
      1,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      new Uint8Array([14, 14, 16, 255]),
    );
    gl.uniform1i(uTexLoc, 0);

    let disposed = false;
    let hasPoster = false;
    let hasVideoFrame = false;
    let lastVideoTime = -1;
    let lastUploadMs = 0;
    let elapsedTime = 0;
    let lastTickMs = performance.now();
    let rafId = 0;

    const posterImg = new Image();
    posterImg.decoding = "async";
    posterImg.onload = () => {
      if (disposed || hasVideoFrame) return;
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, posterImg);
      hasPoster = true;
    };
    posterImg.src = LOGIN_ATLAS_MEDIA.posterSrc;

    // Single hidden <video> element decoding all 15 unique R2 clips (1 hardware decoder)
    const video = document.createElement("video");
    video.muted = true;
    video.defaultMuted = true;
    video.loop = true;
    video.playsInline = true;
    video.preload = "auto";
    video.setAttribute("muted", "");
    video.setAttribute("playsinline", "");
    video.src = selectAtlasVideoSrc(window.innerWidth);
    videoRef.current = video;

    const tryPlay = () => {
      if (disposed) return;
      if (reducedMotionRef.current || userPausedRef.current || pageHiddenRef.current) return;
      if (video.paused) {
        video.play().catch(() => {
          // Leave static poster atlas visible if autoplay is blocked.
        });
      }
    };
    video.addEventListener("canplay", tryPlay);
    video.addEventListener("loadeddata", tryPlay);
    if (!reducedMotionRef.current && !userPausedRef.current && !pageHiddenRef.current) {
      video.play().catch(() => {});
    }

    const resize = () => {
      const rect = container.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(1, Math.floor(rect.width * dpr));
      const h = Math.max(1, Math.floor(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      gl.viewport(0, 0, canvas.width, canvas.height);
    };
    resize();

    const ro =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    ro?.observe(container);
    window.addEventListener("resize", resize);

    const draw = (now: number) => {
      if (disposed) return;
      const dt = Math.min(0.05, Math.max(0, (now - lastTickMs) / 1000));
      lastTickMs = now;

      const paused =
        reducedMotionRef.current || userPausedRef.current || pageHiddenRef.current;

      if (!paused) {
        elapsedTime += dt;
        if (
          video.readyState >= 2 &&
          video.currentTime !== lastVideoTime &&
          now - lastUploadMs >= LOGIN_ATLAS_MEDIA.uploadIntervalMs
        ) {
          gl.bindTexture(gl.TEXTURE_2D, texture);
          gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, video);
          lastVideoTime = video.currentTime;
          lastUploadMs = now;
          hasVideoFrame = true;
        }
      }

      if (hasPoster || hasVideoFrame) {
        gl.uniform2f(uResLoc, canvas.width, canvas.height);
        gl.uniform1f(uTimeLoc, elapsedTime);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
      } else {
        gl.clearColor(0.05, 0.05, 0.055, 1.0);
        gl.clear(gl.COLOR_BUFFER_BIT);
      }

      rafId = window.requestAnimationFrame(draw);
    };

    rafId = window.requestAnimationFrame(draw);

    return () => {
      disposed = true;
      window.cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener("resize", resize);
      video.removeEventListener("canplay", tryPlay);
      video.removeEventListener("loadeddata", tryPlay);
      video.pause();
      video.removeAttribute("src");
      video.load();
      videoRef.current = null;
      gl.deleteTexture(texture);
      gl.deleteBuffer(quadBuffer);
      gl.deleteProgram(program);
      gl.deleteShader(vert);
      gl.deleteShader(frag);
    };
  }, []);

  const motionPaused = reducedMotion || userPaused || pageHidden;

  return (
    <div
      ref={containerRef}
      className={styles.showcaseInner}
      data-motion={motionPaused ? "paused" : "playing"}
      data-renderer={webglFailed ? "poster-fallback" : "webgl-atlas-diagonal"}
      data-media-hook="steve-1,steve-2"
      aria-hidden="true"
    >
      {webglFailed ? (
        <div
          className={styles.atlasFallback}
          style={{ backgroundImage: `url(${LOGIN_ATLAS_MEDIA.posterSrc})` }}
        />
      ) : (
        <canvas ref={canvasRef} className={styles.atlasCanvas} />
      )}
    </div>
  );
}
