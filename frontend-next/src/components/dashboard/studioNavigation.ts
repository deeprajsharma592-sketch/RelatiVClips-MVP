import { BarChart2, Calendar, FolderOpen, Home, Layers, Share2, type LucideIcon } from "lucide-react";

export type StudioTab = "home" | "projects" | "brand-kit" | "assets" | "analyse" | "socials" | "calendar";

export type NavItem = { id: StudioTab; label: string; icon: LucideIcon; comingSoon?: boolean };

export const CREATE: NavItem[] = [
  { id: "home", label: "Home", icon: Home },
  { id: "projects", label: "Clip Vault", icon: FolderOpen },
  { id: "assets", label: "Asset library", icon: Layers },
];

export const PUBLISH: NavItem[] = [
  { id: "calendar", label: "Calendar", icon: Calendar },
  { id: "analyse", label: "Analytics", icon: BarChart2 },
  { id: "socials", label: "Social accounts", icon: Share2 },
];
