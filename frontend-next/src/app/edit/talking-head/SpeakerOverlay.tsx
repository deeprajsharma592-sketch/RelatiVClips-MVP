import { cropWindowToMediaStyle, rectToPercentStyle, type ResolvedSpeakerLayout } from "@/lib/speaker-layouts";
import { unifiedMediaUrl, type UnifiedTimeline } from "@/lib/unified-edit-api";

export default function SpeakerOverlay({ state: s, timeline }: {
  state: ResolvedSpeakerLayout;
  timeline: UnifiedTimeline;
}) {
  const { visual_rect: visual, divider_rect: divider, step_state: step, colors,
    keyword_state: keyword, chapter_bar: bar, recap_state: recap } = s;
  const id = step?.active_step.asset_id ?? s.assets_used[0];
  const src = unifiedMediaUrl(timeline.assets?.[id]?.asset_url);
  const mask = timeline.assets?.[keyword?.mask_asset_id ?? ""];
  const maskUrl = unifiedMediaUrl(mask?.asset_url);
  const crop = step?.step_crop ?? s.visual_crop;
  const u = (v: number) => `${100 * v / s.frame_width}cqw`;
  const text = step?.active_step.label || s.pip_label || s.visual_label;
  return <>
    <div style={{ position: "absolute", inset: 0, background: colors.bg }} />
    {visual && <div style={{ position: "absolute", ...rectToPercentStyle(visual), overflow: "hidden",
      zIndex: s.render_mode === "presenter_inset" ? 0 : 2, background: colors.panel_bg, color: colors.panel_text,
      opacity: s.render_mode === "pip" ? s.entry_opacity : 1,
      translate: s.render_mode === "pip" ? `0 ${u(s.entry_slide_px)}` : undefined,
      outline: `${u(s.inset_border_px)} solid ${colors.border}` }}>
      {src && crop ? <div style={{ position: "absolute", width: "100%", overflow: "hidden",
        top: `${crop.top * 100}%`, height: `${crop.height * 100}%` }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt="" style={{ position: "absolute", maxWidth: "none", ...cropWindowToMediaStyle(crop) }} />
      </div> : <div style={{position:"absolute", inset:"25% 8%", textAlign:"center", fontSize:"4cqw"}}>
        {s.visual_kicker}<div style={{fontSize:"8cqw"}}>{s.visual_hero}</div>
      </div>}
      {text && <span style={{position:"absolute", top:"4%", left:"4%", color:colors.text, background:colors.bg,
        fontSize:"2.6cqw", padding:"1cqw 2cqw", borderRadius:"3cqw"}}>{text}</span>}
    </div>}
    {step && <div style={{position:"absolute", zIndex:3, ...rectToPercentStyle(step.progress_bar_rect),
      background:colors.border, overflow:"hidden"}}>
      <div style={{width:`${100*(step.active_index+step.step_progress)/step.total_steps}%`,height:"100%",background:colors.accent}} />
    </div>}
    {divider && <div style={{position:"absolute", ...rectToPercentStyle(divider), zIndex:3, background:colors.divider}} />}
    {keyword && <div style={{position:"absolute", inset:0, zIndex:3,
      ...(keyword.mask_applied && maskUrl ? {
        maskImage:`linear-gradient(black,black), url("${maskUrl}")`, maskComposite:"exclude",
        maskMode:mask?.matte?.has_alpha ? "alpha, alpha" : "alpha, luminance",
        maskSize:"100% 100%", maskRepeat:"no-repeat",
      } : {})}}>
      <strong style={{position:"absolute", left:"8%",width:"84%",textAlign:"center",lineHeight:1,
        top:`${keyword.keyword_y_norm*100}%`, transform:`translateY(calc(-50% + ${u(s.entry_slide_px)}))`,
        color:keyword.keyword_color, fontSize:u(keyword.keyword_size_px), overflowWrap:"anywhere"}}>
        {keyword.keyword}
      </strong>
    </div>}
    {recap && <div style={{position:"absolute", ...rectToPercentStyle(recap.card_rect), zIndex:3,
      background:colors.panel_bg, color:colors.panel_text, padding:"5cqw", fontSize:"4cqw", lineHeight:1.2}}>
      <small>{recap.kicker} · {recap.reading_time_label}</small>
      <h3 style={{fontSize:"7cqw",marginBlock:"3cqw"}}>{recap.title}</h3>
      {recap.bullets.filter(b=>b.visible).map(b=><p key={b.index} style={{marginBlock:"3cqw",opacity:b.opacity}}>{b.text}</p>)}
      {recap.cta}
    </div>}
    {bar?.tabs.map(tab=><span key={tab.index} style={{position:"absolute",...rectToPercentStyle(tab.rect),
      display:"grid", placeItems:"center", fontSize:"2.6cqw", zIndex:5,
      color:tab.active?bar.active_text:bar.inactive_text, background:tab.active?bar.active_bg:bar.inactive_bg}}>
      {tab.display_label}
    </span>)}
  </>;
}
