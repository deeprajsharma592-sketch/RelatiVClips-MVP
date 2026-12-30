"use client";

import { createContext, useContext, useLayoutEffect, useSyncExternalStore } from "react";
import { useAuth } from "@/lib/AuthContext";
import type { ReactNode } from "react";

export const appearances = [
  {id:"glass-smoke", label:"Silver", colors:["#eef3fc","#626675"]},
  {id:"glass-ice", label:"Glacier", colors:["#6ee3ff","#6562ef"]},
  {id:"glass-dusk", label:"Dusk", colors:["#ffb075","#b04cb1"]},
  {id:"glass-jade", label:"Lagoon", colors:["#7efad4","#186195"]},
  {id:"classic", label:"Classic", colors:["#242424","#000000"]},
] as const;
type Appearance = typeof appearances[number]["id"];
const defaultTheme = "glass-smoke";
const AppearanceContext = createContext<{theme: Appearance; loading: boolean; setTheme: (id: Appearance) => void}>({
  theme: defaultTheme, loading: true, setTheme: () => {},
});
export const useAppearance = () => useContext(AppearanceContext);
const changed = "relativ-appearance-change";
const memory = new Map<string, Appearance>();

function subscribe(refresh: () => void) {
  window.addEventListener(changed, refresh);
  window.addEventListener("storage", refresh);
  return () => {
    window.removeEventListener(changed, refresh);
    window.removeEventListener("storage", refresh);
  };
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const key = user ? "relativ-appearance:" + user.id : "relativ-appearance";
  function read() {
    if (memory.has(key)) return memory.get(key)!;
    try {
      const saved = localStorage.getItem(key);
      return appearances.find(item => item.id === saved)?.id ?? defaultTheme;
    } catch { return defaultTheme; }
  }
  const theme = useSyncExternalStore(subscribe, read, () => defaultTheme as Appearance);
  useLayoutEffect(() => {
    document.documentElement.dataset.appearance = theme;
  }, [theme]);
  function setTheme(id: Appearance) {
    try { localStorage.setItem(key, id); memory.delete(key); }
    catch { memory.set(key, id); }
    window.dispatchEvent(new Event(changed));
  }
  return <AppearanceContext.Provider value={{theme, setTheme, loading}}>{children}</AppearanceContext.Provider>;
}
