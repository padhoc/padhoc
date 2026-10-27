import {
  BellRing,
  BookOpen,
  CheckSquare,
  Database,
  Eraser,
  Inbox,
  KeyRound,
  Layers,
  type LucideIcon,
  Package,
  ScrollText,
  Send,
  SlidersHorizontal,
  Tag,
  Users,
} from "lucide-react";

export interface NavItem {
  /** Path segment under `/w/:workspaceId/`. */
  path: string;
  label: string;
  icon: LucideIcon;
  badge?: "unread" | "pending";
  manageOnly?: boolean;
}

export interface NavGroup {
  title?: string;
  items: NavItem[];
}

/** The everyday app: what is waiting, and the data it works with. */
export const MAIN_NAV: NavGroup[] = [
  {
    items: [
      { path: "inbox", label: "Inbox", icon: Inbox, badge: "unread" },
      { path: "approvals", label: "Approvals", icon: CheckSquare, badge: "pending" },
    ],
  },
  {
    title: "Data",
    items: [
      { path: "snapshots", label: "Snapshots", icon: Package },
      { path: "deliveries", label: "Deliveries", icon: Send },
      { path: "sources", label: "Sources", icon: Database },
      { path: "templates", label: "Templates & catalogs", icon: BookOpen },
      { path: "destinations", label: "Destinations", icon: Layers },
    ],
  },
];

/** Workspace configuration, shown in place of the main nav after clicking Settings. */
export const SETTINGS_NAV: NavGroup[] = [
  {
    title: "Workspace",
    items: [
      { path: "settings", label: "General", icon: SlidersHorizontal },
      { path: "members", label: "Members", icon: Users },
      { path: "notifications", label: "Notifications", icon: BellRing },
      { path: "purposes", label: "Purposes", icon: Tag },
      { path: "tokens", label: "Tokens", icon: KeyRound, manageOnly: true },
      { path: "deletion-requests", label: "Deletion requests", icon: Eraser, manageOnly: true },
      { path: "audit", label: "Audit log", icon: ScrollText },
    ],
  },
];

const SETTINGS_PATHS = new Set(SETTINGS_NAV.flatMap((group) => group.items.map((item) => item.path)));

/** Whether a `/w/:id/...` pathname belongs to the settings section. */
export function isSettingsPath(pathname: string): boolean {
  const segment = pathname.split("/")[3] ?? "";
  return SETTINGS_PATHS.has(segment);
}
