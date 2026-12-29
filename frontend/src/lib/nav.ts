/** Where things live in the app. The sidebar, header and quick switcher all read this. */

import {
  Activity,
  BookMarked,
  Bot,
  Cable,
  CircleDot,
  FileText,
  FolderTree,
  MessageSquare,
  Plug,
  Settings,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import { routeHref, type Route } from "../hooks/useHashRoute";

export type NavItem = { route: Route["name"]; href: string; label: string; Icon: LucideIcon };
export type NavGroup = { id: string; label: string; items: NavItem[] };

/** Daily work: always visible, never collapsed. */
export const PRIMARY_NAV: NavItem[] = [
  { route: "chat", href: routeHref.chat(), label: "Chat", Icon: MessageSquare },
  { route: "approvals", href: routeHref.approvals, label: "Approvals", Icon: ShieldCheck },
];

export const NAV_GROUPS: NavGroup[] = [
  {
    id: "projects",
    label: "Projects",
    items: [
      { route: "specs", href: routeHref.specs, label: "Specs", Icon: FileText },
      { route: "issues", href: routeHref.issues, label: "Issues", Icon: CircleDot },
      { route: "workspaces", href: routeHref.workspaces, label: "Workspaces", Icon: FolderTree },
      { route: "memory", href: routeHref.memory, label: "Memory", Icon: BookMarked },
    ],
  },
  {
    id: "configure",
    label: "Configure",
    items: [
      { route: "agents", href: routeHref.agents, label: "Agents & workflows", Icon: Bot },
      { route: "skills", href: routeHref.skills, label: "Skills", Icon: Sparkles },
      { route: "providers", href: routeHref.providers, label: "AI providers", Icon: Cable },
      { route: "integrations", href: routeHref.integrations, label: "Integrations", Icon: Plug },
    ],
  },
];

/** Visited now and then: pinned to the bottom of the sidebar. */
export const FOOTER_NAV: NavItem[] = [
  { route: "monitoring", href: routeHref.monitoring, label: "Monitoring", Icon: Activity },
  { route: "settings", href: routeHref.settings, label: "Settings", Icon: Settings },
];

export const ALL_NAV: NavItem[] = [
  ...PRIMARY_NAV,
  ...NAV_GROUPS.flatMap((group) => group.items),
  ...FOOTER_NAV,
];

export function pageLabel(name: Route["name"]): string {
  if (name === "new") return "New task";
  if (name === "run") return "Task";
  return ALL_NAV.find((item) => item.route === name)?.label ?? "AgentForge";
}

/** The sidebar group a page belongs to, for breadcrumbs. */
export function groupLabel(name: Route["name"]): string | null {
  return NAV_GROUPS.find((group) => group.items.some((item) => item.route === name))?.label ?? null;
}
