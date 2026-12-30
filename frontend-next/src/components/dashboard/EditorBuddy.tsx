import { useEffect, useState } from "react";
import css from "./EditorBuddy.module.css";

const letters: Record<string,string[]> = {
  a:["0000","1110","0001","1111","1001","1111"],
  l:["110","010","010","010","010","011"],
  r:["0000","1011","1100","1000","1000","1000"],
  "!":["1","1","1","1","0","1"],
  ",":["00","00","00","00","01","10"],
  " ":["00","00","00","00","00","00"],
};

function PixelText({text}:{text:string}) {
  let x = 0;
  const path = [...text].map(letter => {
    const rows = letters[letter];
    const pixels = rows.map((row,y) => [...row].map((v,i) =>
      v === "1" ? `M${x+i} ${y}h1v1h-1z` : "").join("")).join("");
    x += rows[0].length + 1;
    return pixels;
  }).join("");
  return <svg width={x*2} height="12" viewBox={`0 0 ${x} 6`} shapeRendering="crispEdges"><path d={path} fill="currentColor"/></svg>;
}

export default function EditorBuddy({text, file}: {text:string; file:File | null}) {
  const awake = !!(text || file);
  const [quiet, setQuiet] = useState<{text:string;file:File|null} | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setQuiet({text,file}), 1700);
    return () => clearTimeout(timer);
  }, [text,file]);
  const nodding = awake && (quiet?.text !== text || quiet.file !== file);
  return <span className={css.buddy} aria-hidden="true" data-awake={awake} data-nod={nodding}>
    <span className={css.figure}>
      <span className={css.pants}/>
      <span className={css.torso}/>
      <span className={css.seat}>
        <span className={css.leg}/><span className={css.leg}/>
      </span>
      <span className={css.hand}/>
      <span className={css.arm}/>
      <span className={css.head}><span className={css.cap}/></span>
    </span>
    {nodding && <span className={css.bubble}><PixelText text={file ? "alr!" : text.length < 4 ? "alr" : text.length < 10 ? "alr!" : "alr, alr!"}/></span>}
  </span>;
}
