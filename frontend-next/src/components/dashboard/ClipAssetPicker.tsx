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
      className="m-auto w-[min(720px,94vw)] rounded-2xl bg-white text-[#141519] shadow-2xl backdrop:bg-black/55 backdrop:backdrop-blur-sm">
      <div className="flex max-h-[85dvh] flex-col">
        <header className="flex items-center justify-between border-b border-black/10 px-5 py-4">
          <h2 id="choose-assets" className="flex items-center gap-2 text-lg font-bold tracking-tight"><Images size={19} className="text-[#2546D8]" /> Select assets</h2>
          <button type="button" onClick={close} aria-label="Close asset picker" className="cursor-pointer rounded-full bg-black/5 p-2"><X size={16} /></button>
        </header>
        <div className="overflow-y-auto overscroll-contain p-5">
          {error ? <p role="alert">Couldn’t open your Asset Library. Please try again.</p>
            : !items ? <p role="status">Loading assets…</p>
            : !items.length ? <p className="py-8 text-center text-sm">Upload files to Asset Library in this browser to use them here.</p>
            : <>
              <div className="mb-4 flex justify-between text-sm">
                <span className="text-[#666E7D]" aria-live="polite">{draft.length} of {items.length} selected</span>
                <button type="button" className="cursor-pointer font-semibold text-[#2546D8]"
                  onClick={() => setDraft(all ? [] : items.map(a => a.id))}>{all ? "Clear all" : "Select all"}</button>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {items.map(asset => <AssetCard key={asset.id} asset={asset} selected={draft.includes(asset.id)}
                  onToggle={() => setDraft(ids => ids.includes(asset.id) ? ids.filter(id => id !== asset.id) : [...ids, asset.id])} />)}
              </div>
            </>}
        </div>
        <footer className="flex flex-wrap items-center justify-end gap-3 border-t border-black/10 px-5 py-4 text-sm font-semibold">
          <button type="button" className="cursor-pointer px-2 py-2" onClick={close}>Cancel</button>
          <button type="button" disabled={!items || (!draft.length && !selected.length)}
            className="cursor-pointer rounded-xl bg-[#2546D8] px-4 py-2.5 text-white disabled:opacity-40"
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
        <h3 className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight text-[#4B5260]">
          <Images size={14} className="text-blue-600" /> Asset Library
        </h3>
        <button type="button" aria-haspopup="dialog" disabled={!user} onClick={() => setOpen(true)}
          className="cursor-pointer rounded-lg border border-blue-300 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100">
          {lockedCount !== undefined ? `${lockedCount} selected` : selected.length ? `Edit selection (${selected.length})` : "Select assets"}
        </button>
      </div>
      {selected.length > 0 && <>
        <div className="flex flex-wrap gap-1.5">
          {selected.map(asset => <button key={asset.id} type="button" aria-label={`Remove ${asset.file.name} from selection`}
            onClick={() => onChange(selected.filter(a => a.id !== asset.id))}
            className="flex max-w-full cursor-pointer items-center gap-2 rounded-lg bg-[#f1f3f8] px-2 py-1.5 text-xs">
            <span className="max-w-40 truncate">{asset.file.name}</span><X size={12} />
          </button>)}
        </div>
        <p className="text-xs text-[#666E7D]">Each clip uses the selected images and muted videos as overlays. Audio plays under the original sound.</p>
      </>}
      {open && user && <PickerDialog owner={user.id} selected={selected} onChange={onChange} close={() => setOpen(false)} />}
    </section>
  );
}
