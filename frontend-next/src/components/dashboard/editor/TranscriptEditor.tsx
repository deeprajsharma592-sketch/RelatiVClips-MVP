"use client";

import { useMemo, useState } from "react";
import { RotateCcw, Star, Trash2 } from "lucide-react";
import type { EditorWord } from "@/types/editor";

function stamp(value: number) {
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  return `${minutes.toString().padStart(2, "0")}:${seconds.toFixed(1).padStart(4, "0")}`;
}

export default function TranscriptEditor({
  words,
  currentTime,
  onSeek,
  onChange,
}: {
  words: EditorWord[];
  currentTime: number;
  onSeek: (time: number) => void;
  onChange: (words: EditorWord[]) => void;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const selectedWord = words.find((word) => word.id === selected);
  const lines = useMemo(() => {
    const result: EditorWord[][] = [];
    words.forEach((word) => {
      const line = result.at(-1);
      if (!line || word.start - line.at(-1)!.end > 0.4 || line.length >= 11) result.push([word]);
      else line.push(word);
    });
    return result;
  }, [words]);

  const update = (id: string, patch: Partial<EditorWord>) => onChange(words.map((word) => word.id === id ? { ...word, ...patch } : word));

  return (
    <div className="flex h-full min-h-0 flex-col bg-[#15171C]">
      <div className="border-b border-[#F2EFE9]/[0.08] px-4 py-3">
        <div className="text-xs font-semibold text-[#F2EFE9]">Synchronized script</div>
        <div className="mt-1 text-[11px] text-[#F2EFE9]/[0.62]">Click to seek · double-click to correct</div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 [scrollbar-color:#2A2E39_transparent]">
        <div className="space-y-4">
          {lines.map((line, lineIndex) => (
            <div key={`${lineIndex}-${line[0]?.id}`} className="relative border-l border-[#F2EFE9]/[0.08] pl-3">
              <span className="mb-1.5 block font-mono text-[10px] tabular-nums text-[#F2EFE9]/40">{stamp(line[0]?.start || 0)}</span>
              <p className="flex flex-wrap gap-x-1.5 gap-y-1.5 leading-7">
                {line.map((word) => {
                  const active = currentTime >= word.start && currentTime <= word.end + 0.08;
                  const isSelected = selected === word.id;
                  if (editing === word.id) return (
                    <input
                      key={word.id}
                      autoFocus
                      defaultValue={word.w}
                      onBlur={(event) => { update(word.id, { w: event.target.value.trim() || word.w }); setEditing(null); }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") event.currentTarget.blur();
                        if (event.key === "Escape") setEditing(null);
                      }}
                      className="h-7 w-24 rounded border border-[#4D74FF] bg-[#0E0F12] px-1.5 text-sm text-[#F2EFE9] outline-none"
                    />
                  );
                  return (
                    <button
                      key={word.id}
                      type="button"
                      onClick={() => { setSelected(word.id); onSeek(word.start); }}
                      onDoubleClick={() => setEditing(word.id)}
                      className={`relative rounded px-0.5 text-[13px] transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                        word.deleted
                          ? "text-[#F2EFE9]/30 line-through"
                          : word.emph
                            ? "bg-[#E8A849]/15 px-1 text-[#E8A849]"
                            : active
                              ? "font-medium text-[#F2EFE9]"
                              : isSelected
                                ? "bg-[#1D2028] text-[#F2EFE9]"
                                : "text-[#F2EFE9]/75 hover:text-[#F2EFE9]"
                      }`}
                    >
                      {word.w}
                      {active && !word.deleted && <span className="absolute inset-x-0 -bottom-0.5 h-[2px] rounded-full bg-[#4D74FF] shadow-[0_0_8px_rgba(77,116,255,0.65)]" />}
                    </button>
                  );
                })}
              </p>
            </div>
          ))}
        </div>
      </div>
      <div className="border-t border-[#F2EFE9]/[0.08] bg-[#0E0F12] p-3">
        {selectedWord ? (
          <div className="flex items-center gap-1.5">
            <button type="button" onClick={() => update(selectedWord.id, { emph: selectedWord.emph ? 0 : 1 })} className={`flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border text-[11px] font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${selectedWord.emph ? "border-[#E8A849]/45 bg-[#E8A849]/12 text-[#E8A849]" : "border-[#F2EFE9]/[0.08] bg-[#1D2028] text-[#F2EFE9]/85 hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9]"}`}><Star className="size-3" /> Emphasize</button>
            <button type="button" onClick={() => update(selectedWord.id, { deleted: !selectedWord.deleted })} className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] text-[11px] font-medium text-[#F2EFE9]/85 transition hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
              {selectedWord.deleted ? <RotateCcw className="size-3" /> : <Trash2 className="size-3" />} {selectedWord.deleted ? "Restore" : "Cut word"}
            </button>
          </div>
        ) : <div className="h-8 text-center text-[11px] leading-8 text-[#F2EFE9]/45">Select a word to edit</div>}
      </div>
    </div>
  );
}
