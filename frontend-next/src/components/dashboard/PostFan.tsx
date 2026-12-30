import { useRef, useState } from "react";
import { Film } from "lucide-react";
import type { AnalyticsVideoItem } from "@/lib/socials";
import styles from "@/app/dashboard/dashboard.module.css";

export default function PostFan({posts, open}:{posts:AnalyticsVideoItem[];open:()=>void}) {
  const [ordered, setOrdered] = useState(() => posts.map((_,i)=>i));
  const drag = useRef<{pointer:number; x:number; step:number; moved:boolean} | null>(null);
  const suppressClick = useRef(false);

  function clearDrag(node:HTMLButtonElement) {
    drag.current=null;
    delete node.dataset.dragging;
    node.style.translate="";
  }

  function move(from:number,to:number) {
    if (to===from || to<0 || to>=ordered.length) return;
    const next = [...ordered];
    next.splice(to,0,...next.splice(from,1));
    setOrdered(next);
  }

  return <div className={styles.frames} role="group" aria-label="Recent posts">
    {ordered.map((id,index)=>{
      const post = posts[id];
      return <button type="button" key={id}
        aria-label={`${post.title}, ${index+1} of ${posts.length}. Use left and right arrows to reorder.`}
        onKeyDown={event=>{
          if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
          event.preventDefault();
          move(index,index+(event.key==="ArrowRight" ? 1 : -1));
        }}
        onClick={event=>{if (!event.detail || !suppressClick.current) open();}}
        onPointerDown={event=>{
          if (!event.isPrimary || event.button!==0 || drag.current) return;
          suppressClick.current=false;
          const node=event.currentTarget;
          const row=node.parentElement!;
          row.getAnimations({subtree:true}).forEach(animation => animation.cancel());
          if (row.children.length<2) return;
          const step=(row.children[1] as HTMLElement).offsetLeft-(row.children[0] as HTMLElement).offsetLeft;
          node.setPointerCapture(event.pointerId);
          drag.current={pointer:event.pointerId,x:event.clientX,step,moved:false};
        }}
        onPointerMove={event=>{
          const state=drag.current;
          if (!state || state.pointer!==event.pointerId) return;
          const dx=event.clientX-state.x;
          if (!state.moved && Math.abs(dx)<5) return;
          state.moved=true;
          suppressClick.current=true;
          const node=event.currentTarget;
          node.dataset.dragging="true";
          node.style.translate=Math.max(-index*state.step,Math.min(dx,(posts.length-index-1)*state.step))+"px";
        }}
        onPointerUp={event=>{
          const state=drag.current;
          if (!state || state.pointer!==event.pointerId) return;
          if (state.moved && state.step>0) {
            const to=index+Math.round((event.clientX-state.x)/state.step);
            move(index,Math.max(0,Math.min(posts.length-1,to)));
          }
          clearDrag(event.currentTarget);
          event.currentTarget.releasePointerCapture(event.pointerId);
        }}
        onLostPointerCapture={event=>{
          if (drag.current?.pointer!==event.pointerId) return;
          clearDrag(event.currentTarget);
        }}>
        <span className={styles.fanFace}><i style={post.thumbnail_url ? {backgroundImage:'url('+JSON.stringify(post.thumbnail_url)+')'} : {}}>
          {!post.thumbnail_url && <Film size={15}/>}
        </i></span>
      </button>;
    })}
  </div>;
}
