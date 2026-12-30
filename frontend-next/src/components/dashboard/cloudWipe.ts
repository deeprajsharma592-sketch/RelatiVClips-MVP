// Sample the rounded silhouette of overlapping puffs along a diagonal bank.
// Store one depth per cell so animation only needs to move the light bands.
function bank(width:number, height:number, seed:number) {
  const radius = Math.max(7, Math.min(width, height) / 8);
  const depth = new Float32Array(width * height);
  for (let y=0; y<height; y++) {
    for (let x=0; x<width; x++) {
      const across = (x + y) * Math.SQRT1_2 / radius;
      let edge = 0;
      for (let i=Math.floor(across)-2; i<=Math.floor(across)+2; i++) {
        const phase = i*13.74 + seed;
        const r = .85 + .24*Math.cos(phase*2);
        const dx = across - i - .15*Math.sin(phase);
        if (Math.abs(dx)<r) edge = Math.max(edge, Math.sqrt(r*r-dx*dx)+.36*Math.sin(phase));
      }
      depth[y*width+x] = (width-1-x+y)*Math.SQRT1_2 - edge*radius;
    }
  }
  return depth;
}

const shades = [
  [195,205,219], [221,228,238], [240,244,249], [255,255,255],
];
export function cloudPainter(ctx:CanvasRenderingContext2D) {
  const {width, height} = ctx.canvas;
  const radius = Math.max(7, Math.min(width,height)/8);
  const span = (width+height)*Math.SQRT1_2;
  const banks = [bank(width,height,1),bank(width,height,7),bank(width,height,11)];
  const frame = ctx.createImageData(width,height);


  // A cell belongs to whichever of the two opposing banks reaches it first.
  for (const layer of banks) {
    for (let i=0; i<layer.length/2; i++) {
      const opposite = layer.length-1-i;
      layer[i] = layer[opposite] = Math.min(layer[i],layer[opposite]);
    }
  }
  let previous = -1;
  return (progress:number) => {
    // During the spin the cloud background stays still.
    if (progress === previous) {
      ctx.putImageData(frame,0,0);
      return;
    }
    previous = progress;
    const front = progress*(span/2 + radius*2.6) - radius*2;
    for (let i=0;i<width*height;i++) {
      let tone = -1;
      for (let layer=0;layer<banks.length;layer++) {
        // Rear banks roll in more slowly, separating the scalloped edges.
        const lag = layer*radius*(1.12 + .8*Math.sin(progress*Math.PI));
        const d = front - banks[layer][i] - lag;
        if (d<0) break;
        if (layer===0) tone = d<1 ? 0 : d<3 ? 1 : d<5 ? 2 : 3;
        else tone = d<2 ? 2 : d<4 ? 1 : d<7 ? 2 : 3;
      }
      const n = i*4;
      if (tone<0) { frame.data[n+3]=0; continue; }
      const color = shades[tone];
      frame.data[n]=color[0];
      frame.data[n+1]=color[1];
      frame.data[n+2]=color[2];
      frame.data[n+3]=255;
    }
    ctx.putImageData(frame,0,0);
  };
}

function ease(t:number) {
  return (1-Math.cos(Math.PI*Math.max(0,Math.min(1,t))))/2;
}

// Orbit the landing point with a shrinking radius. Riv stays upright.
export function agentPose(ms:number) {
  const t = Math.max(0,Math.min(1,ms/1860));
  const angle = 2.5*Math.PI*t - Math.PI;
  const radius = 61*(1-t)**1.5;
  return {
    x:radius*Math.cos(angle),
    y:9+radius*Math.sin(angle),
    scale:.18+.8*ease(t),
    wink:ease((ms-1870)/90)-ease((ms-2080)/110),
  };
}

// Light the supplied artwork on its own transparent surface so the gloss
// follows the silhouette without softening the pixel clouds underneath.
function drawAgent(ctx:CanvasRenderingContext2D, image:HTMLImageElement, ms:number) {
  const {width,height} = ctx.canvas;
  ctx.clearRect(0,0,width,height);
  const {wink} = agentPose(ms);
  if (!image.naturalWidth) return;
  const unit = width*.68/1205;
  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.translate(width/2,height/2);

  ctx.scale(unit,unit);
  ctx.translate(-602,-652);
  ctx.drawImage(image,0,0);
  ctx.globalCompositeOperation = "source-atop";
  if (wink>0) {
    // Feather the eyelid into the surrounding red instead of pasting a patch.
    const lid = ctx.createRadialGradient(785,520,120,785,520,160);
    lid.addColorStop(0,"#ff3421");
    lid.addColorStop(1,"#ff342100");
    ctx.fillStyle=lid;
    ctx.fillRect(625,360,320,320);
    if (wink<.85) {
      const h=210*(1-wink);
      ctx.drawImage(image,695,417,180,210,695,522-h/2,180,h);
    } else {
      ctx.strokeStyle="#151417";
      ctx.lineWidth=38;
      ctx.lineCap="round";
      ctx.beginPath();
      ctx.moveTo(720,536);
      ctx.quadraticCurveTo(786,482,855,529);
      ctx.stroke();
    }
  }

  const dome = ctx.createRadialGradient(534,485,200,602,696,534);
  dome.addColorStop(0,"#ffffff00");
  dome.addColorStop(.68,"#ac000011");
  dome.addColorStop(.92,"#68001355");
  dome.addColorStop(1,"#ff7f6550");
  ctx.fillStyle=dome;
  ctx.fillRect(0,0,1205,1305);

  const reflection = ctx.createLinearGradient(510,165,590,656);
  reflection.addColorStop(0,"#fff9edaa");
  reflection.addColorStop(.32,"#fff6e850");
  reflection.addColorStop(1,"#fff6ed00");
  ctx.fillStyle=reflection;
  ctx.beginPath();
  ctx.moveTo(235,465);
  ctx.bezierCurveTo(405,86,852,128,990,455);
  ctx.bezierCurveTo(710,368,453,592,235,465);
  ctx.fill();

  const x = -560 + 2030*ease((ms-1370)/760);
  const glint = ctx.createLinearGradient(x,0,x+450,160);
  glint.addColorStop(0,"#ffffff00");
  glint.addColorStop(.34,"#ffffff1a");
  glint.addColorStop(.49,"#fff9ea77");
  glint.addColorStop(.54,"#ffffff44");
  glint.addColorStop(1,"#ffffff00");
  ctx.fillStyle=glint;
  ctx.fillRect(0,0,1205,1305);
  ctx.restore();
}

const landed = 1960;
const departure = landed + 1000;
const reveal = departure + 480;
const end = reveal + 820;
const lift = (ms:number) => -90*ease((ms-departure)/480);
export function cloudProgress(ms:number) {
  return ease((ms-160)/820) * (1-ease((ms-reveal)/820));
}

export function flightTransform(ms:number) {
  const {x,y,scale} = agentPose(ms);
  return `translate(${x-50}%,${y-50}%) translateY(${lift(ms)}vh) scale(${scale})`;
}

export function titleTransform(ms:number) {
  const drop = -70*(1-ease((ms-1500)/460));
  return `translate(-50%,-50%) translateY(${drop+lift(ms)}vh)`;
}

// Hold both layers at the wink if the destination is still loading.
const flightDuration = 1980;
const frames = (pose:(ms:number)=>string) =>
  Array.from({length:199},(_,i)=>({transform:pose(i*10)}));
const flightFrames = frames(flightTransform);
const titleFrames = frames(titleTransform);

export const agentIcon = "/editor-buddy/agent.png";
let busy = false;
export async function cloudWipe(open:()=>void, route?:string) {
  if (busy) return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return open();
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return open();
  const size = Math.max(5,Math.max(innerWidth,innerHeight)/220);
  canvas.width = Math.round(innerWidth/size);
  canvas.height = Math.round(innerHeight/size);
  canvas.setAttribute("aria-hidden","true");
  canvas.style.cssText="position:fixed;inset:0;width:100%;height:100%;z-index:2147483647;image-rendering:pixelated;touch-action:none";
  const logo = document.createElement("canvas");
  const logoCtx = logo.getContext("2d");
  const side = Math.min(760,Math.min(innerWidth,innerHeight)*.56);
  logo.width = logo.height = Math.ceil(side*Math.min(3,window.devicePixelRatio || 1));
  logo.setAttribute("aria-hidden","true");
  logo.style.cssText = `position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);width:${side}px;height:${side}px;pointer-events:none;z-index:2147483647;filter:drop-shadow(0 7px 10px #63203029) drop-shadow(0 2px 2px #541d3020)`;
  logo.style.transform = flightTransform(0);
  logo.style.willChange = "transform";
  const title = document.createElement("div");
  title.textContent = "RelatiV";
  title.setAttribute("aria-hidden","true");
  title.style.cssText = `position:fixed;left:50%;top:calc(50% - ${side*.335}px);color:#000;font:800 ${side*.185}px/1 var(--font-body,system-ui);letter-spacing:-.065em;pointer-events:none;z-index:2147483647;will-change:transform`;
  title.style.transform = titleTransform(0);
  const image = new Image();
  image.src = agentIcon;
  const paint = cloudPainter(ctx);
  busy = true;
  document.body.appendChild(canvas);
  document.body.appendChild(logo);
  document.body.appendChild(title);
  let flight:Animation | undefined;
  let drop:Animation | undefined;
  try {
    let start:number | undefined;
    let opened = false;
    let lastPaint = -1;
    let held = 0;
    while (true) {
      const now = await new Promise<number>(resolve => requestAnimationFrame(resolve));
      if (start === undefined) {
        start = now;
        drop = title.animate?.(titleFrames,{duration:flightDuration,fill:"forwards"});
        flight = logo.animate?.(flightFrames,{duration:flightDuration,fill:"forwards"});
      }
      const elapsed = now-start;
      // Hold the wink briefly on slow navigation, without repeating the spin.
      if (elapsed>=flightDuration && route && location.pathname!==route) {
        held = Math.min(3000,elapsed-flightDuration);
      }
      const ms = elapsed-held;
      if (!opened || ms>reveal) paint(cloudProgress(ms));
      if (!opened && ms>=980) {
        opened=true;
        open();
      }
      if (logoCtx && image.complete && image.naturalWidth) {
        if (lastPaint<0 || (ms>=1370 && lastPaint<2220 && ms!==lastPaint)) {
          drawAgent(logoCtx,image,ms);
          lastPaint=ms;
        }
      }
      if (!flight || !drop || ms>=flightDuration) {
        logo.style.transform=flightTransform(ms);
        title.style.transform=titleTransform(ms);
        flight?.cancel();
        drop?.cancel();
        flight=drop=undefined;
      }
      if (ms>=end) break;
    }
  } finally {
    flight?.cancel();
    drop?.cancel();
    title.remove();
    logo.remove();
    canvas.remove();
    busy=false;
  }
}
