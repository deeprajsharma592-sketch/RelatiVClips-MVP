import { CalendarDays, Vault, PanelsTopLeft, Blocks, type LucideIcon } from "lucide-react";

export type StudioTab = "home" | "projects" | "brand-kit" | "assets" | "analyse" | "socials" | "calendar";

export type NavItem = { id: StudioTab; label: string; icon: LucideIcon; comingSoon?: boolean };

export const CREATE: NavItem[] = [
  { id: "home", label: "Home", icon: PanelsTopLeft },
  { id: "assets", label: "Asset library", icon: Blocks },
  { id: "projects", label: "VOD Vault", icon: Vault },
];

export const PUBLISH: NavItem[] = [
  { id: "calendar", label: "Calendar", icon: CalendarDays },
];
