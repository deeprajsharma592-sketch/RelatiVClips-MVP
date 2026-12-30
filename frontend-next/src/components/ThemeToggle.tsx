"use client";

import { useId, useRef, useSyncExternalStore } from "react";
import { Check, Settings2, X } from "lucide-react";
import { appearances, useAppearance } from "./ThemeProvider";
import styles from "./Appearance.module.css";

const subscribe = () => () => {};

export function AppearanceSettings() {
  const {theme, setTheme, loading} = useAppearance();
  const ready = useSyncExternalStore(subscribe,()=>true,()=>false);
  const group = useId();
  return <fieldset disabled={loading} className={styles.picker}>
    <legend>Appearance</legend>
    <p>Choose a glass tint or use Classic for the original site and pitch-black dashboard.</p>
    <div className={styles.options}>
      {appearances.map(({id,label,colors})=><label key={id}>
        <input type="radio" name={group} value={id} checked={ready && theme===id} onChange={()=>setTheme(id)}/>
        <span className={styles.sample} style={{background:`linear-gradient(140deg,${colors[0]},${colors[1]} 56%,#0c0f18)`}}>
          <i/><Check size={16} aria-hidden/>
        </span>
        {label}
      </label>)}
    </div>
    <small>Changes apply immediately and are saved in this browser.</small>
  </fieldset>;
}

export default function ThemeToggle({className=""}:{className?:string}) {
  const dialog = useRef<HTMLDialogElement>(null);
  return <>
    <button type="button" className={`${styles.trigger} ${className}`} aria-label="Appearance settings"
      title="Appearance settings" aria-haspopup="dialog" onClick={()=>dialog.current?.showModal()}>
      <Settings2 size={17} aria-hidden/>
    </button>
    <dialog aria-label="Appearance settings" ref={dialog} className={styles.dialog}
      onClick={e=>{if(e.target===e.currentTarget) dialog.current?.close();}}>
      <div>
        <button type="button" className={styles.close} aria-label="Close appearance settings" onClick={()=>dialog.current?.close()}><X size={17}/></button>
        <AppearanceSettings/>
        <button type="button" className={styles.done} onClick={()=>dialog.current?.close()}>Done</button>
      </div>
    </dialog>
  </>;
}
