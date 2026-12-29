"use client";

import { useEffect, useRef, useState } from "react";
import { Download, Film, ImageIcon, Music, Pause, Play, Trash2, Upload } from "lucide-react";

import { accessAssets, listAssets, maxFileSize, type Asset } from "@/lib/assetLibrary";

export function AssetCard({ asset, onDelete, selected, onToggle }: {
  asset: Asset;
  onDelete?: (asset: Asset) => Promise<void>;
  selected?: boolean;
  onToggle?: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [previewError, setPreviewError] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const { file } = asset;
  const [url, setUrl] = useState("");
  useEffect(() => {
    const objectUrl = URL.createObjectURL(file);
    let cancelled = false;
    queueMicrotask(() => { if (!cancelled) setUrl(objectUrl); });
    return () => {
      cancelled = true;
      URL.revokeObjectURL(objectUrl);
    };
  }, [file]);

  const isImage = file.type.startsWith("image/");
  const isVideo = file.type.startsWith("video/");
  return (
    <article data-selected={selected} className="relative min-w-0 overflow-hidden rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] shadow-[0_2px_10px_rgba(0,0,0,0.28)] transition hover:border-[#F2EFE9]/[0.16] data-[selected=true]:border-[#4D74FF]/70 data-[selected=true]:ring-2 data-[selected=true]:ring-[#4D74FF] motion-reduce:transition-none">
      <div className="relative grid aspect-video shrink-0 place-items-center overflow-hidden bg-[#0E0F12] text-[#F2EFE9]/30">
        {url && isImage ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={url} alt="" className="absolute inset-0 h-full w-full object-contain" />
        ) : url && isVideo ? (
          <>
            <video
              ref={video}
              src={url}
              playsInline
              preload="metadata"
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
              onError={() => setPreviewError(true)}
              className="absolute inset-0 h-full w-full object-contain"
            />
            {previewError ? (
              <span role="status" className="relative rounded-md border border-[#F2EFE9]/10 bg-[#0E0F12]/90 px-3 py-1 text-xs text-[#F2EFE9]">Preview unavailable</span>
            ) : (
              <button
                type="button"
                aria-label={`${playing ? "Pause" : "Play"} ${file.name}`}
                onClick={() => {
                  const player = video.current;
                  if (!player) return;
                  if (player.paused) void player.play().catch(() => setPreviewError(true));
                  else player.pause();
                }}
                className={`absolute bottom-2 left-2 z-10 grid size-9 place-items-center rounded-full border border-[#F2EFE9]/15 bg-[#0E0F12]/80 text-[#F2EFE9] backdrop-blur-sm transition hover:border-[#4D74FF]/60 hover:bg-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${playing ? "opacity-75 hover:opacity-100" : ""}`}
              >
                {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
              </button>
            )}
          </>
        ) : url && file.type.startsWith("audio/") ? (
          <audio src={url} controls preload="none" aria-label={file.name} className="relative z-10 w-11/12" />
        ) : <Film aria-hidden="true" />}
      </div>
      <div className="flex items-center gap-2 p-3">
        <p title={file.name} className="min-w-0 flex-1 truncate text-sm font-medium text-[#F2EFE9]">{file.name}</p>
        {onToggle && (
          <label className="absolute inset-0 cursor-pointer rounded-xl has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[#4D74FF]">
            <input type="checkbox" aria-label={file.name} checked={selected} onChange={onToggle}
              className="absolute top-2 right-2 size-5 cursor-pointer rounded accent-[#4D74FF]" />
          </label>
        )}
        {url && onDelete && (
          <a href={url} download={file.name} aria-label={`Download ${file.name}`} className="rounded-lg p-2 text-[#F2EFE9]/[0.62] transition hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
            <Download className="h-4 w-4" aria-hidden="true" />
          </a>
        )}
        {onDelete && <button
          type="button"
          title="Delete asset"
          aria-label={`Delete ${file.name}`}
          disabled={deleting}
          onClick={async () => {
            if (!window.confirm(`Delete “${file.name}” from this library?`)) return;
            setDeleting(true);
            await onDelete(asset);
            setDeleting(false);
          }}
          className="rounded-lg p-2 text-[#F2EFE9]/[0.62] transition hover:bg-rose-500/15 hover:text-rose-400 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-50"
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
        </button>}
      </div>
    </article>
  );
}

export default function AssetLibrary({ owner }: { owner: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    listAssets(owner)
      .then((items: Asset[]) => {
        if (!cancelled) setAssets(items);
      })
      .catch(() => { if (!cancelled) setNotice("Couldn’t open your saved assets in this browser."); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [owner]);

  async function deleteAsset(asset: Asset) {
    try {
      await accessAssets("readwrite", (store) => store.delete(asset.id));
      setAssets((current) => current.filter((item) => item.id !== asset.id));
      setNotice(`Deleted ${asset.file.name}.`);
    } catch {
      setNotice(`Couldn’t delete ${asset.file.name}. Try again.`);
    }
  }

  async function addFiles(files: File[]) {
    if (loading || saving || !files.length) return;
    setSaving(true);
    const saved: Asset[] = [];
    const errors: string[] = [];
    for (const file of files) {
      if (!/^(image|video|audio)\//.test(file.type) || !file.size || file.size > maxFileSize) {
        errors.push(`${file.name} must be a nonempty image, audio, or video file up to 100 MB.`);
        continue;
      }
      const asset = { owner, file, id: crypto.randomUUID(), addedAt: Date.now() };
      try {
        await accessAssets("readwrite", (store) => store.add(asset));
        saved.push(asset);
      } catch {
        errors.push(`Couldn’t save ${file.name} in this browser.`);
      }
    }
    setAssets((current) => [...saved.reverse(), ...current]);
    setNotice([...errors, ...(saved.length ? [`Added ${saved.length} ${saved.length === 1 ? "asset" : "assets"}.`] : [])].join(" "));
    setSaving(false);
  }

  return (
    <section className="space-y-5" aria-labelledby="asset-library-title">
      <header>
        <h2 id="asset-library-title" className="text-2xl font-semibold tracking-[-0.03em] text-[#F2EFE9]">Asset &amp; B-roll Library</h2>
        <p className="mt-1 text-sm text-[#F2EFE9]/[0.62]">Keep memes, sound effects, and B-roll together. Files are saved in this browser.</p>
      </header>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = loading || saving ? "none" : "copy";
          setDragging(!loading && !saving);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          void addFiles(Array.from(event.dataTransfer.files));
        }}
        className={`flex flex-col items-center gap-3 rounded-2xl border border-dashed px-5 py-10 text-center transition motion-reduce:transition-none ${dragging ? "border-[#4D74FF] bg-[#4D74FF]/[0.14]" : "border-[#F2EFE9]/[0.16] bg-[#15171C]"}`}
      >
        <div className="flex items-center gap-3 text-[#4D74FF]" aria-hidden="true">
          <ImageIcon className="h-5 w-5" />
          <Film className="h-5 w-5" />
          <Music className="h-5 w-5" />
        </div>
        <p className="font-semibold text-[#F2EFE9]">Drag and drop assets here</p>
        <p className="text-sm tabular-nums text-[#F2EFE9]/[0.62]">Images, GIFs, audio, and video · Up to 100 MB per file</p>
        <input
          ref={input}
          type="file"
          accept="image/*,audio/*,video/*"
          multiple
          hidden
          onChange={(event) => {
            void addFiles(Array.from(event.currentTarget.files ?? []));
            event.currentTarget.value = "";
          }}
        />
        <button type="button" disabled={loading || saving} onClick={() => input.current?.click()} className="inline-flex items-center gap-2 rounded-lg bg-[#4D74FF] px-4 py-2 text-sm font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-50 motion-reduce:transition-none">
          <Upload className="h-4 w-4" aria-hidden="true" />
          {saving ? "Adding assets…" : "Upload assets"}
        </button>
      </div>
      <p role="status" className="break-words text-sm text-[#F2EFE9]/75 empty:hidden">{notice}</p>
      {assets.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {assets.map((asset) => <AssetCard key={asset.id} asset={asset} onDelete={deleteAsset} />)}
        </div>
      )}
    </section>
  );
}
