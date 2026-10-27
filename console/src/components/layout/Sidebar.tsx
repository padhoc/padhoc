import { SealLogo } from "@/components/SealLogo";
import { usePermissions } from "@/lib/auth";
import { cn } from "@/lib/utils";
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
  Settings,
  Tag,
  Users,
} from "lucide-react";
import { NavLink } from "react-router-dom";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  badge?: number;
  manageOnly?: boolean;
}

interface NavGroup {
  title?: string;
  items: NavItem[];
}

export function Sidebar({
  workspaceId,
  pendingApprovals,
  unread,
  className,
  onNavigate,
}: {
  workspaceId: string;
  pendingApprovals: number;
  unread: number;
  className?: string;
  onNavigate?: () => void;
}) {
  const { canManage } = usePermissions();
  const base = `/w/${workspaceId}`;

  const groups: NavGroup[] = [
    {
      items: [
        { to: `${base}/inbox`, label: "Inbox", icon: Inbox, badge: unread },
        { to: `${base}/approvals`, label: "Approvals", icon: CheckSquare, badge: pendingApprovals },
      ],
    },
    {
      title: "Data",
      items: [
        { to: `${base}/snapshots`, label: "Snapshots", icon: Package },
        { to: `${base}/deliveries`, label: "Deliveries", icon: Send },
        { to: `${base}/sources`, label: "Sources", icon: Database },
        { to: `${base}/templates`, label: "Templates & catalogs", icon: BookOpen },
        { to: `${base}/destinations`, label: "Destinations", icon: Layers },
      ],
    },
    {
      title: "Workspace",
      items: [
        { to: `${base}/purposes`, label: "Purposes", icon: Tag },
        { to: `${base}/tokens`, label: "Tokens", icon: KeyRound, manageOnly: true },
        { to: `${base}/members`, label: "Members", icon: Users },
        { to: `${base}/notifications`, label: "Notifications", icon: BellRing },
        { to: `${base}/deletion-requests`, label: "Deletion requests", icon: Eraser, manageOnly: true },
        { to: `${base}/audit`, label: "Audit log", icon: ScrollText },
        { to: `${base}/settings`, label: "Settings", icon: Settings },
      ],
    },
  ];

  return (
    <aside className={cn("flex h-full w-60 flex-col border-r bg-card", className)}>
      <div className="flex h-14 items-center gap-2.5 border-b px-4">
        <SealLogo size={28} />
        <div className="leading-tight">
          <div className="text-sm font-semibold tracking-tight">Sealpod</div>
          <div className="text-[11px] text-muted-foreground">sealed snapshots for agents</div>
        </div>
      </div>
      <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label="Main">
        {groups.map((group, gi) => (
          <div key={gi} className={cn(gi > 0 && "mt-4")}>
            {group.title ? (
              <div className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                {group.title}
              </div>
            ) : null}
            <ul className="space-y-0.5">
              {group.items
                .filter((item) => !item.manageOnly || canManage)
                .map((item) => (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={onNavigate}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm text-foreground/80 transition-colors hover:bg-accent hover:text-foreground",
                          isActive && "bg-brand-50 font-medium text-brand-700 hover:bg-brand-50",
                        )
                      }
                    >
                      <item.icon className="h-4 w-4 shrink-0" aria-hidden />
                      <span className="flex-1 truncate">{item.label}</span>
                      {item.badge ? (
                        <span className="rounded-full bg-seal px-1.5 py-0.5 text-[11px] font-semibold leading-none text-white">
                          {item.badge > 99 ? "99+" : item.badge}
                        </span>
                      ) : null}
                    </NavLink>
                  </li>
                ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="border-t px-4 py-2 text-[11px] text-muted-foreground">
        AGPL-3.0 ·{" "}
        <a href="/api/openapi.json" className="hover:underline">
          API
        </a>
      </div>
    </aside>
  );
}
