import React from "react";
import type { TH1Beat, TH1Run } from "./th1-math";

// One drawing surface, evaluated entirely from source time (including reverse seeks).
const range = (length: number) => Array.from({ length }, (_, i) => i);
const clamp = (x: number) => Math.max(0, Math.min(1, x));
const arrive = (x: number) => 1 - (1 - clamp(x)) ** 4;
const ease = (x: number) => clamp(x) ** 2 * (3 - 2 * clamp(x));
const red = "#eb233c";

type Node = { label: string; at: number };
type Board = { kind: string; start: number; end: number; nodes: Node[]; cues: TH1Beat[] };

// Reserve all final positions before the first reveal so earlier labels don't
// jump when the next word arrives. A callback can highlight an existing node.
function boards(run: TH1Run) {
  const result: Board[] = [];
  let board: Board | undefined;
  for (const beat of run.beats) {
    if (beat.action === "clear" || beat.asset) {
      if (board) board.end = beat.t;
      board = undefined;
      continue;
    }
    if (beat.action === "hold") continue;
    if (!board || beat.kind !== board.kind || beat.action === "transform") {
      if (board) board.end = beat.t;
      board = { kind: beat.kind, start: beat.t, end: run.t1, nodes: [], cues: [] };
      result.push(board);
    }
    board.cues.push(beat);
    const prior = board.nodes;
    const labels = beat.labels.map(l => l.trim()).filter(Boolean);
    let offset = 0;
    for (const label of labels) {
      if (!prior.some(n => n.label === label)) prior.push({label, at: beat.t + offset++ * 0.12});
    }
  }
  return result;
}

// Original line art on a 100-unit optical grid. Never substitute a product
// screenshot, measured trend or numeric date when the plan supplies none.
function symbol(label: string, kind: string) {
  const s = label.toLowerCase();
  if (/phone|calls?\b/.test(s))
    return <path d="M17 12H31L41 34 30 45Q39 62 55 70L66 59 88 69V83Q87 92 73 89Q22 77 11 27Q8 14 17 12ZM58 12Q82 16 88 42M58 28Q70 30 72 42"/>;
  if (/privacy|secure|private/.test(s))
    return <path d="M50 8Q63 19 83 22V48Q83 74 50 92Q17 74 17 48V22Q37 19 50 8ZM34 48L46 60 68 37"/>;
  if (/memory|recall/.test(s))
    return <path d="M50 85V20C50 3 22 7 24 28C9 27 6 45 15 53C4 69 20 84 28 79C32 93 50 93 50 85C50 93 68 93 72 79C80 84 96 69 85 53C94 45 91 27 76 28C78 7 50 3 50 20M24 28Q25 39 36 39M76 28Q75 39 64 39M15 53Q30 49 32 63M85 53Q70 49 68 63"/>;
  if (/voice|speech|talking|audio|mic/.test(s))
    return <>{[26,49,72,45,86,60,31].map((h,i)=><path key={i} d={`M${11+i*13} ${50-h/2}v${h}`} strokeWidth="7"/>)}</>;
  if (/chat|talk|message|conversation|said|text|inbox|whatsapp|dm\b/.test(s))
    return <><path d="M21 18H79Q91 18 91 30V60Q91 72 79 72H46L22 88V72Q9 72 9 60V30Q9 18 21 18Z"/><path d="M28 38H72M28 53H55"/></>;
  if (/deliver|ship|dispatch|truck/.test(s))
    return <><path d="M8 71V25H59V71M60 39H76L92 56V71H87M8 71H16M33 71H68M74 43V56H92"/><circle cx="25" cy="73" r="8"/><circle cx="78" cy="73" r="8"/><path d="M20 46L28 54 45 37"/></>;
  if (/person|client|customer|people|audience|buyer|user|team/.test(s) || kind === "audience")
    return <><circle cx="50" cy="33" r="19"/><path d="M15 86Q20 62 50 62Q80 62 85 86Z"/></>;
  if (/money|pay|cost|price|revenue|cash/.test(s))
    return <><path d="M84 40V30H20Q9 30 9 21Q9 12 21 12H72V29M9 21V75Q9 86 20 86H84V69M91 42H67A13 13 0 0 0 67 68H91Z"/><circle cx="69" cy="55" r="1"/></>;
  if (/order|product|box|parcel|package/.test(s))
    return <path d="M12 29L50 9 88 29V71L50 91 12 71ZM12 29L50 49 88 29M50 49V91M30 20L68 40V58"/>;
  if (/time|hour|minute|late|delay|wait|clock/.test(s))
    return <><circle cx="50" cy="50" r="39"/><path d="M50 26V51L66 60"/></>;
  if (/date|calendar|day|tomorrow|schedule|week|month|deadline/.test(s) || kind === "calendar")
    return <><rect x="12" y="20" width="76" height="68" rx="10"/><path d="M12 40H88M30 10V28M70 10V28M33 62L45 73 67 52"/></>;
  if (/track|record|list|task|ledger|system|note/.test(s))
    return <><rect x="18" y="14" width="64" height="73" rx="8"/><path d="M31 34H69M31 50H56M31 66H48M61 68L68 75 83 59"/></>;
  if (/lost|forgot|forget|miss|fail|risk|problem/.test(s))
    return <><path d="M44 15Q50 5 56 15L92 79Q95 86 86 86H14Q5 86 8 79ZM50 39V55M50 70V71"/></>;
  if (/promise|commit|done|confirm|complete|kept|fulfil|resolved|agree/.test(s))
    return <><circle cx="50" cy="50" r="39"/><path d="M30 50L44 64 71 36"/></>;
  return <path d="M50 9L91 32 50 54 9 32ZM9 51L50 73 91 51M9 69L50 91 91 69"/>;
}

function glyph(label: string, kind: string, size: number) {
  return <g transform={`scale(${size/100}) translate(-50 -50)`} fill="none" stroke="currentColor"
    strokeWidth="5.4" strokeLinecap="round" strokeLinejoin="round">{symbol(label,kind)}</g>;
}

function caption(label: string, y: number, width: number, size = 43) {
  const units = Array.from(label).reduce((sum, c) => sum + (/[ilr1 .,]/.test(c) ? 0.36 : /[MW@]/.test(c) ? 0.98 : 0.68), 0);
  return <text x="0" y={y} fill="currentColor" textAnchor="middle" fontSize={Math.min(size,width/Math.max(1,units))}
    fontWeight="750" letterSpacing="-0.035em">{label}</text>;
}

function chapterRows(nodes: Node[], t: number, focus: number, light: boolean, kind: string) {
  const step = Math.min(152, 790 / nodes.length);
  const isCopy = kind === "script" || kind === "prompt" || kind === "cta";
  return nodes.map(({label, at}, i) => {
    const p = arrive((t-at)/0.43);
    const active = i === focus;
    const y = 748 + (i - (nodes.length-1)/2)*step;
    const h = step * 0.81;
    return <g key={i} transform={`translate(${540+58*(1-p)} ${y})`} opacity={p}>
      <rect x="-401" y={-h/2} width="802" height={h} rx="20" fill={active ? "url(#th1-red)" : "url(#th1-base)"}
        stroke={active ? "#ff737e" : light ? "#c3c3c3" : "#48484b"} strokeWidth="2"/>
      <g color={active ? "#fff" : undefined}>
        {!isCopy && <g transform="translate(-326 0)">{glyph(label, kind, h*0.58)}</g>}
        <g transform={isCopy ? undefined : "translate(40 0)"}>{caption(label,h*0.139,isCopy?735:602,Math.min(52,h*.43))}</g>
      </g>
    </g>;
  });
}

function crowd(node: Node, start: number, t: number, light: boolean) {
  const elapsed = t-start;
  const p = arrive(elapsed/.46);
  const wave = clamp((t-node.at)/.83);
  return <g transform="translate(540 712)">
    {range(6).map(ring => {
      const radius = 146 + 42*ring;
      const n = 22 + 7*ring;
      const a = arrive((elapsed-ring*.053)/.54);
      return <g key={ring} opacity={a}>
        {range(n).map(i => {
          const angle = (i+ring*.5)*2*Math.PI/n;
          const r = radius*(.77+.23*a);
          const lit = wave > (ring + i/n)/6;
          return <path key={i} transform={`translate(${r*Math.cos(angle)} ${r*Math.sin(angle)})`}
            d="M-5 -6a5 5 0 1 0 10 0a5 5 0 1 0 -10 0M-10 10q0-9 10-9t10 9Z"
            fill={lit ? red : "currentColor"} opacity={lit ? 1-ring*.107 : .25}/>;
        })}
      </g>;
    })}
    <circle r={375*arrive(elapsed/.85)} fill="none" stroke="currentColor" opacity={light ? .27 : .37}
      strokeWidth="2" strokeDasharray="2 7"/>
    <circle r={102*p} fill="url(#th1-red)"/>
    <g color="#fff" transform={`scale(${p})`}>{glyph(node.label,"audience",128)}</g>
    {caption(node.label,451,835,57)}
  </g>;
}

function flow(nodes: Node[], kind: string, focus: number, t: number, variant: string, light: boolean) {
  const radial = kind === "radial";
  const count = nodes.length;
  const points = nodes.map((_,i) => {
    if (count === 1) return [540,684];
    if (count === 2) return i ? [773,887] : [307,562];
    if (radial) {
      if (!i) return [540,713];
      const theta = Math.PI*2*(i-1)/(count-1);
      return [540+306*Math.cos(theta),713+270*Math.sin(theta)];
    }
    return [261+558*i/(count-1),489+496*i/(count-1)];
  });
  const half = count === 1 ? 158 : count === 2 ? 115 : radial ? 72 : 88;
  return <>
    {nodes.map((node,i) => {
      if (!i) return null;
      const [x1,y1] = points[radial ? 0 : i-1];
      const [x2,y2] = points[i];
      const p = ease((t-node.at+.12)/.48);
      const d = radial ? `M${x1} ${y1} L${x2} ${y2}` :
        `M${x1} ${y1} H${x2-68} Q${x2} ${y1} ${x2} ${y1+68} V${y2}`;
      return <g key={i} fill="none" strokeLinecap="round">
        <path d={d} stroke="currentColor" opacity={.22*p} strokeWidth="3"/>
        <path d={d} stroke={focus === i ? red : "currentColor"} opacity={focus===i?1:.56}
          strokeWidth="3.5" pathLength="1" strokeDasharray="1" strokeDashoffset={1-p}/>
      </g>;
    })}
    {nodes.map(({label,at},i) => {
      const [x,y] = points[i];
      const active = i===focus;
      const delay = i && variant!=="B" ? .12 : 0;
      const rise = arrive((t-at-delay)/.4);
      const p = variant==="B" && i ? .33*arrive((t-at+.12)/.2) + .67*arrive((t-at-.12)/.36) : rise;
      const side = 2*half;
      return <g key={i} transform={`translate(${x} ${y+39*(1-rise)}) scale(${.92+.08*rise})`} opacity={p}>
        {active && <circle r={half*2.26} fill="url(#th1-halo)"/>}
        {count===1 && <g fill="none" stroke="currentColor" transform={`scale(${.8+.2*rise})`}>
          <circle r="238" strokeWidth="2" opacity=".19"/>
          <circle r="257" strokeWidth="12" strokeDasharray="2 15.95" opacity=".27"/>
        </g>}
        <rect x={-half} y={-half+10} width={side} height={side} rx={half*.32} fill="#000" opacity={light ? .11 : .55}/>
        <rect x={-half} y={-half} width={side} height={side} rx={half*.32} fill="url(#th1-base)"
          stroke={light ? "#bbb" : "#58585e"} strokeWidth="2"/>
        <rect x={-half} y={-half} width={side} height={side} rx={half*.32} fill="url(#th1-red)"
          stroke="#ff7c8d" strokeWidth="2" opacity={active ? 1 : 0}/>
        <g color={active ? "#fff" : undefined}>{glyph(label,kind,half*1.14)}</g>
        {caption(label,count===1?353:half+59,count===1?815:count===2?417:radial?260:343,count===1?64:count===2?47:40)}
      </g>;
    })}
  </>;
}

// Quantities come only from the plan. One object per bag means that the
// audience can verify the shortfall before its label even appears.
function orderGrid(nodes: Node[], t: number, light: boolean) {
  if (!/^\d+ ordered$/i.test(nodes[0].label) || nodes.length > 3) return null;
  const [, delivered, missing] = nodes;
  if (delivered && !/^\d+ delivered$/i.test(delivered.label)) return null;
  if (missing && !/^\d+ pending$/i.test(missing.label)) return null;
  const total = parseInt(nodes[0].label, 10);
  const done = delivered ? parseInt(delivered.label, 10) : 0;
  if (total < 1 || total > 12 || done > total ||
      (missing && done + parseInt(missing.label, 10) !== total)) return null;
  const columns = Math.min(4, total);
  const rows = Math.ceil(total / columns);
  const pitch = Math.min(258, 696/rows);
  return <>
    <defs>
      <linearGradient id="th1-kraft" x1="0" x2=".86" y1="0" y2="1">
        <stop stopColor="#ffe8bd"/><stop offset="0.48" stopColor="#dfb67c"/><stop offset="1" stopColor="#c69456"/>
      </linearGradient>
    </defs>
    {range(total).map(i=>{
      const p = arrive((t-nodes[0].at-i*.052)/.43);
      const ok = delivered && i<done ? arrive((t-delivered.at-i*.061)/.31) : 0;
      const pending = missing && i>=done ? arrive((t-missing.at-(i-done)*.09)/.31) : 0;
      const x = 540 + ((i%columns) - (columns-1)/2)*213;
      const y = 656 + (Math.floor(i/columns) - (rows-1)/2)*pitch;
      return <g key={i} transform={`translate(${x} ${y+65*(1-p)-9*pending}) scale(${(.88+.12*p)*pitch/258})`} opacity={p}>
        <ellipse rx="83" ry="10" cy="90" fill="#000" opacity={light ? .11 : .6}/>
        <g opacity={1-.83*pending}>
          <path d="M-15 -43V-68a26 26 0 0 1 52 0V-43" stroke="#a57444" fill="none" strokeWidth="6"/>
          <path d="M-61 -47L-44 -60H61L74 73 54 85Z" fill="#af7942"/>
          <path d="M61 -60L59 66 72 73Z" fill="#7d4e2f"/>
          <path d="M-61 -47H49L55 85H-70Z" fill="url(#th1-kraft)" stroke="#f0d5a8" strokeWidth="1.2"/>
          <path d="M-68 69L-51 53H37L54 69M-60 -44H48" fill="none" stroke="#835427" opacity=".26"/>
          <path d="M-33 -28V-59a26 26 0 0 1 52 0V-28" stroke="#694223" fill="none" strokeWidth="6" strokeLinecap="round"/>
          <path d="M-33 -30V-60a26 26 0 0 1 52 0V-30" stroke="#fff0ce" fill="none" strokeWidth="3"/>
        </g>
        <g opacity={ok} transform={`translate(42 59) scale(${.72+.28*ok})`}>
          <circle r="30" fill="#098859" stroke="#d7fce5" strokeWidth="2"/>
          <path d="M-14 -1L-4 10 15 -10" pathLength="1" strokeDasharray="1" strokeDashoffset={1-ok} strokeLinecap="round" strokeLinejoin="round" stroke="#fff" strokeWidth="6" fill="none"/>
        </g>
        <g opacity={pending}>
          <rect x="-89" y="-116" width="178" height="222" rx="24" fill="none" stroke={red} strokeWidth="4" strokeDasharray="10 9"/>
          <circle cy="6" r="28" fill={red}/>
          <path d="M-11 6H11" stroke="#fff" strokeWidth="5" strokeLinecap="round"/>
        </g>
      </g>;
    })}
    {nodes.slice(0,3).map((n,i)=>{
      const p=arrive((t-n.at)/.38);
      return <g key={i} transform={`translate(${540+(i-(nodes.length-1)/2)*289} ${1042+23*(1-p)})`} opacity={p}>
        <rect x="-137" y="-48" width="274" height="94" rx="47" fill={i===2?"url(#th1-red)":"url(#th1-base)"} stroke={i===2?"#f86478":light?"#bbb":"#48484b"} strokeWidth="2"/>
        <g color={i===2?"#fff":undefined}>{caption(n.label,12,244,41)}</g>
      </g>;
    })}
  </>;
}

function art(board: Board, t:number, light:boolean, variant:string) {
  const {kind,nodes,start} = board;
  const cue = board.cues.filter(c => c.t <= t).at(-1);
  const anchor = cue?.labels.at(-1)?.trim();
  const current = nodes.filter(n => n.at <= t).at(-1);
  if (!current) return null;
  const focused = nodes.find(n => n.label===anchor && n.at<=t) ?? current;
  const index = nodes.indexOf(focused);
  if (kind === "chapters") {
    const grid = orderGrid(nodes, t, light);
    if (grid) return grid;
  }
  if (kind==="audience") return crowd(focused,start,t,light);
  if (["pipeline","roadmap","calendar","radial"].includes(kind) && nodes.length <= (kind==="radial"?5:3))
    return flow(nodes,kind,index,t,variant,light);
  const offset = Math.floor(index/6)*6;
  return chapterRows(nodes.slice(offset,offset+6),t,index-offset,light,kind);
}

export function TH1Board({run,t,variant="A"}:{run:TH1Run;t:number;variant?:string}) {
  const light = run.layout==="light";
  return <svg viewBox="0 0 1080 1920" width="1080" height="1920"
    style={{position:"absolute",inset:0,color:light?"#17171a":"#fafaf8"}}>
    <defs>
      <linearGradient id="th1-base" x1="0" y1="0" x2=".4" y2="1">
        <stop stopColor={light?"#fff":"#37383d"}/><stop offset="1" stopColor={light?"#e8e8e6":"#131317"}/>
      </linearGradient>
      <linearGradient id="th1-red" x1=".2" y1="0" x2=".6" y2="1">
        <stop stopColor="#ff4756"/><stop offset=".55" stopColor="#d71532"/><stop offset="1" stopColor="#a40520"/>
      </linearGradient>
      <radialGradient id="th1-halo">
        <stop stopColor={red} stopOpacity=".55"/><stop offset="1" stopColor={red} stopOpacity="0"/>
      </radialGradient>
    </defs>
    {boards(run).map((b,i) => {
      if (t<b.start || t>=b.end+.16) return null;
      const exit = ease((t-b.end)/.16);
      return <g key={i} opacity={1-exit} transform={`translate(0 ${-24*exit})`}>{art(b,t,light,variant)}</g>;
    })}
  </svg>;
}
