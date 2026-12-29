"use client";

import { useEffect, useRef, useState } from "react";
import { Images, X } from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import { listAssets, type Asset } from "@/lib/assetLibrary";
import { AssetCard } from "./AssetLibrary";

type Props = { lockedCount?: number; selected: Asset[]; onChange: (items: Asset[]) => void };

function PickerDialog({ owner, selected, onChange, close }: Props & { owner: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [items, setItems] = useState<Asset[]>();
  const [error, setError] = useState(false);
  const [draft, setDraft] = useState(() => selected.map(item => item.id));
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    let active = true;
    void listAssets(owner).then(assets => {
      if (!active) return;
      setItems(assets);
      setDraft(ids => ids.filter(id => assets.some(asset => asset.id === id)));
    }).catch(() => { if (active) setError(true); });
    return () => { active = false; element.close(); };
  }, [owner]);

  const all = !!items?.length && draft.length === items.length;
  return (
    <dialog ref={dialog} aria-labelledby="choose-assets" onCancel={close}
      onClick={e => { if (e.target === dialog.current) close(); }}
      className="m-auto w-[min(720px,94vw)] rounded-2xl border border-[#F2EFE9]/10 bg-[#15171C] text-[#F2EFE9] shadow-[0_24px_80px_rgba(0,0,0,0.75)] backdrop:bg-[#0E0F12]/80 backdrop:backdrop-blur-sm">
      <div className="flex max-h-[85dvh] flex-col">
        <header className="flex items-center justify-between border-b border-[#F2EFE9]/[0.08] px-5 py-4">
          <h2 id="choose-assets" className="flex items-center gap-2 text-lg font-bold tracking-tight text-[#F2EFE9]"><Images size={19} className="text-[#4D74FF]" /> Select assets</h2>
          <button type="button" onClick={close} aria-label="Close asset picker" className="cursor-pointer rounded-full border border-[#F2EFE9]/[0.08] bg-[#1D2028] p-2 text-[#F2EFE9]/[0.62] transition hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"><X size={16} /></button>
        </header>
        <div className="overflow-y-auto overscroll-contain p-5">
          {error ? <p role="alert" className="text-sm text-rose-300">Couldn’t open your Asset Library. Please try again.</p>
            : !items ? <p role="status" className="text-sm text-[#F2EFE9]/[0.62]">Loading assets…</p>
            : !items.length ? <p className="py-8 text-center text-sm text-[#F2EFE9]/[0.62]">Upload files to Asset Library in this browser to use them here.</p>
            : <>
              <div className="mb-4 flex justify-between text-sm">
                <span className="tabular-nums text-[#F2EFE9]/[0.62]" aria-live="polite">{draft.length} of {items.length} selected</span>
                <button type="button" className="cursor-pointer rounded font-semibold text-[#4D74FF] transition hover:text-[#7694FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                  onClick={() => setDraft(all ? [] : items.map(a => a.id))}>{all ? "Clear all" : "Select all"}</button>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {items.map(asset => <AssetCard key={asset.id} asset={asset} selected={draft.includes(asset.id)}
                  onToggle={() => setDraft(ids => ids.includes(asset.id) ? ids.filter(id => id !== asset.id) : [...ids, asset.id])} />)}
              </div>
            </>}
        </div>
        <footer className="flex flex-wrap items-center justify-end gap-3 border-t border-[#F2EFE9]/[0.08] bg-[#0E0F12]/50 px-5 py-4 text-sm font-semibold">
          <button type="button" className="cursor-pointer rounded-lg px-3 py-2 text-[#F2EFE9]/[0.62] transition hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]" onClick={close}>Cancel</button>
          <button type="button" disabled={!items || (!draft.length && !selected.length)}
            className="cursor-pointer rounded-xl bg-[#4D74FF] px-4 py-2.5 tabular-nums text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-40"
            onClick={() => {
              onChange(draft.map(id => items!.find(a => a.id === id)!));
              close();
            }}>{draft.length ? `Use ${draft.length} asset${draft.length === 1 ? "" : "s"}` : "Clear selection"}</button>
        </footer>
      </div>
    </dialog>
  );
}

export default function ClipAssetPicker({ selected, onChange, lockedCount }: Props) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight text-[#F2EFE9]/80">
          <Images size={14} className="text-[#4D74FF]" /> Asset Library
        </h3>
        <button type="button" aria-haspopup="dialog" disabled={!user} onClick={() => setOpen(true)}
          className="cursor-pointer rounded-lg border border-[#4D74FF]/35 bg-[#4D74FF]/[0.14] px-3 py-2 text-xs font-semibold tabular-nums text-[#F2EFE9] transition hover:border-[#4D74FF]/65 hover:bg-[#4D74FF]/25 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-40">
          {lockedCount !== undefined ? `${lockedCount} selected` : selected.length ? `Edit selection (${selected.length})` : "Select assets"}
        </button>
      </div>
      {selected.length > 0 && <>
        <div className="flex flex-wrap gap-1.5">
          {selected.map(asset => <button key={asset.id} type="button" aria-label={`Remove ${asset.file.name} from selection`}
            onClick={() => onChange(selected.filter(a => a.id !== asset.id))}
            className="flex max-w-full cursor-pointer items-center gap-2 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-2.5 py-1.5 text-xs text-[#F2EFE9] transition hover:border-[#F2EFE9]/[0.16] hover:bg-[#1D2028]/80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
            <span className="max-w-40 truncate">{asset.file.name}</span><X size={12} className="text-[#F2EFE9]/50" />
          </button>)}
        </div>
        <p className="text-xs text-[#F2EFE9]/[0.62]">Each clip uses the selected images and muted videos as overlays. Audio plays under the original sound.</p>
      </>}
      {open && user && <PickerDialog owner={user.id} selected={selected} onChange={onChange} close={() => setOpen(false)} />}
    </section>
  );
}
