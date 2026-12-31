"use client";
import { createContext, useContext, useState, type ReactNode } from "react";
import { useAuth } from "@/lib/AuthContext";
import type { EditDraft } from "@/lib/editor-flight";
import type { ClipPricing } from "./ClipControls";

export type WorkspaceDraft =
  | {
      mode: "clip";
      url: string;
      count: number;
      pricing: ClipPricing;
      folder?: string;
    }
  | (Omit<EditDraft, "id"> & { mode: "talking-head" | "faceless"; taskId?: string });

const Context = createContext<{
  resultNotice: string | null;
  setResultNotice: (notice: string | null) => void;
  draft: WorkspaceDraft | null;
  setDraft: (draft: WorkspaceDraft | null) => void;
} | null>(null);

export function useWorkspaceDraft() {
  return useContext(Context);
}

// Keep files in the shared dashboard layout, never in history or browser storage.
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return <Session key={user?.id ?? "guest"}>{children}</Session>;
}

function Session({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState<WorkspaceDraft | null>(null);
  const [resultNotice, setResultNotice] = useState<string | null>(null);
  return <Context value={{ draft, setDraft, resultNotice, setResultNotice }}>{children}</Context>;
}
