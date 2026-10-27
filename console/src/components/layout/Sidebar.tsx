import { UserMenu } from "@/components/layout/UserMenu";
import { WorkspaceSwitcher } from "@/components/layout/WorkspaceSwitcher";
import { MAIN_NAV, type NavGroup, type NavItem, SETTINGS_NAV } from "@/components/layout/nav";
import { usePermissions } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { ChevronLeft, ChevronRight, Settings } from "lucide-react";
import * as React from "react";
import { NavLink, useLocation } from "react-router-dom";

export type SidebarMode = "main" | "settings";

interface Counts {
  unread: number;
  pending: number;
}

/**
 * Two navigation panels side by side in a track twice the sidebar's width. Switching between
 * the app and settings slides the track, so the menu glides sideways instead of re-rendering.
 */
export function Sidebar({
  workspaceId,
  mode,
  counts,
  onOpenSettings,
  onBack,
  className,
}: {
  workspaceId: string;
  mode: SidebarMode;
  counts: Counts;
  onOpenSettings: () => void;
  onBack: () => void;
  className?: string;
}) {
  const base = `/w/${workspaceId}`;
  const inSettings = mode === "settings";

  return (
    <aside className={cn("flex h-full w-full flex-col", className)}>
      <div className="px-3 pb-2 pt-3">
        <WorkspaceSwitcher workspaceId={workspaceId} />
      </div>

      <div className="relative min-h-0 flex-1 overflow-hidden">
        <div
          className="flex h-full w-[200%] transition-transform duration-450 ease-out will-change-transform"
          style={{ transform: inSettings ? "translateX(-50%)" : "translateX(0)" }}
        >
          <Panel active={!inSettings} label="Main">
            <NavGroups base={base} groups={MAIN_NAV} counts={counts} />
            <div className="mt-auto pt-6">
              <button
                type="button"
                onClick={onOpenSettings}
                className="group flex h-8 w-full items-center gap-2.5 rounded-lg px-2.5 text-[13.5px] text-muted-foreground transition-colors duration-150 hover:bg-foreground/[0.05] hover:text-foreground focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-foreground/10"
              >
                <Settings className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden />
                <span className="flex-1 text-left">Settings</span>
                <ChevronRight
                  className="h-3.5 w-3.5 text-subtle-foreground transition-transform duration-200 ease-out group-hover:translate-x-0.5 group-hover:text-muted-foreground"
                  aria-hidden
                />
              </button>
            </div>
          </Panel>

          <Panel active={inSettings} label="Settings">
            <button
              type="button"
              onClick={onBack}
              className="group -ml-0.5 mb-3 flex h-8 w-fit items-center gap-1.5 rounded-lg pl-1.5 pr-2.5 text-[13px] text-muted-foreground transition-colors duration-150 hover:bg-foreground/[0.05] hover:text-foreground focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-foreground/10"
            >
              <ChevronLeft
                className="h-4 w-4 transition-transform duration-200 ease-out group-hover:-translate-x-0.5"
                aria-hidden
              />
              Back to app
            </button>
            <div className="mb-4 px-2.5 text-base font-semibold tracking-[-0.015em]">Settings</div>
            <NavGroups base={base} groups={SETTINGS_NAV} counts={counts} />
          </Panel>
        </div>
      </div>

      <div className="px-3 pb-3 pt-2">
        <UserMenu />
      </div>
    </aside>
  );
}

/** One side of the track. The hidden side is inert so keyboard and screen readers skip it. */
function Panel({ active, label, children }: { active: boolean; label: string; children: React.ReactNode }) {
  const ref = React.useRef<HTMLElement | null>(null);
  React.useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (active) node.removeAttribute("inert");
    else node.setAttribute("inert", "");
  }, [active]);

  return (
    <nav
      ref={ref}
      aria-label={label}
      aria-hidden={!active || undefined}
      className={cn(
        "flex h-full w-1/2 flex-col overflow-y-auto px-3 pb-2 pt-2 transition-opacity ease-out",
        active ? "opacity-100 duration-500" : "opacity-0 duration-200",
      )}
    >
      {children}
    </nav>
  );
}

function NavGroups({ base, groups, counts }: { base: string; groups: NavGroup[]; counts: Counts }) {
  const { canManage } = usePermissions();
  const location = useLocation();
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const [indicator, setIndicator] = React.useState<{ top: number; height: number } | null>(null);
  const [animate, setAnimate] = React.useState(false);

  // Glide a single highlight to the active link instead of swapping backgrounds.
  // biome-ignore lint/correctness/useExhaustiveDependencies: re-measure whenever the route changes
  React.useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const measure = () => {
      const active = container.querySelector<HTMLElement>('a[aria-current="page"]');
      if (!active) {
        setIndicator(null);
        return;
      }
      const box = container.getBoundingClientRect();
      const item = active.getBoundingClientRect();
      setIndicator({ top: item.top - box.top, height: item.height });
    };
    measure();
    const frame = requestAnimationFrame(() => setAnimate(true));
    const resize = new ResizeObserver(measure);
    resize.observe(container);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
    };
  }, [location.pathname, canManage]);

  return (
    <div ref={containerRef} className="relative">
      <span
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-x-0 top-0 rounded-lg bg-foreground/[0.07] dark:bg-foreground/[0.09]",
          animate && "transition-[transform,height,opacity] duration-300 ease-out",
          indicator ? "opacity-100" : "opacity-0",
        )}
        style={{
          height: indicator?.height ?? 32,
          transform: `translateY(${indicator?.top ?? 0}px)`,
        }}
      />
      {groups.map((group, gi) => (
        <div key={group.title ?? gi} className={cn(gi > 0 && "mt-6")}>
          {group.title ? (
            <div className="px-2.5 pb-1.5 text-xs font-medium text-subtle-foreground">{group.title}</div>
          ) : null}
          <ul className="space-y-px">
            {group.items
              .filter((item) => !item.manageOnly || canManage)
              .map((item) => (
                <li key={item.path}>
                  <NavItemLink base={base} item={item} counts={counts} />
                </li>
              ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function NavItemLink({ base, item, counts }: { base: string; item: NavItem; counts: Counts }) {
  const count = item.badge ? counts[item.badge] : 0;
  return (
    <NavLink
      to={`${base}/${item.path}`}
      className={({ isActive }) =>
        cn(
          "relative flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13.5px] transition-colors duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-foreground/10",
          isActive
            ? "font-medium text-foreground"
            : "text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground",
        )
      }
    >
      <item.icon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden />
      <span className="flex-1 truncate">{item.label}</span>
      {count > 0 ? (
        <span
          key={count}
          className="flex h-[18px] min-w-[18px] animate-in items-center justify-center rounded-full bg-foreground px-1.5 text-[10.5px] font-semibold tabular-nums text-background zoom-in-75 duration-300"
          aria-label={`${count} ${item.badge === "pending" ? "pending" : "unread"}`}
        >
          {count > 99 ? "99+" : count}
        </span>
      ) : null}
    </NavLink>
  );
}
