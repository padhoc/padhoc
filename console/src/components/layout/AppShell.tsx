import { Sidebar, type SidebarMode } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { isSettingsPath } from "@/components/layout/nav";
import { useAuth } from "@/lib/auth";
import { useInbox } from "@/lib/queries";
import { cn } from "@/lib/utils";
import * as React from "react";
import { Navigate, Outlet, useLocation, useNavigate, useParams } from "react-router-dom";

/**
 * Workspace shell: the sidebar sits on the canvas and the page lives in an inset panel
 * (Linear-style). On small screens the sidebar becomes a drawer behind a slim top bar.
 */
export function AppShell() {
  const { workspaceId = "" } = useParams<{ workspaceId: string }>();
  const { me } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = React.useState(false);
  const inbox = useInbox(workspaceId, { enabled: Boolean(workspaceId) });
  const scrollRef = React.useRef<HTMLElement | null>(null);

  const base = `/w/${workspaceId}`;
  const mode: SidebarMode = isSettingsPath(location.pathname) ? "settings" : "main";

  // Remember where the user was in the app so "Back to app" returns there.
  const lastAppPath = React.useRef<string | null>(null);
  React.useEffect(() => {
    if (mode === "main") lastAppPath.current = location.pathname + location.search;
  }, [mode, location.pathname, location.search]);

  // Switching between the app and settings keeps the mobile drawer open, so the menu can be
  // seen sliding and the next page picked from it.
  const keepDrawerOpen = React.useRef(false);

  // New page: start at the top and close the mobile drawer.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs on navigation
  React.useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 });
    window.scrollTo({ top: 0 });
    if (keepDrawerOpen.current) keepDrawerOpen.current = false;
    else setDrawerOpen(false);
  }, [location.pathname]);

  React.useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const known = me?.workspaces.some((w) => w.id === workspaceId);
  if (me && !known) {
    const first = me.workspaces[0];
    return <Navigate to={first ? `/w/${first.id}/inbox` : "/login"} replace />;
  }

  const counts = {
    unread: inbox.data?.unread ?? 0,
    pending: inbox.data?.pending_approvals ?? 0,
  };
  const openSettings = () => {
    keepDrawerOpen.current = drawerOpen;
    navigate(`${base}/settings`);
  };
  const backToApp = () => {
    keepDrawerOpen.current = drawerOpen;
    const target = lastAppPath.current;
    navigate(target?.startsWith(`${base}/`) ? target : `${base}/inbox`);
  };

  const sidebar = (
    <Sidebar
      workspaceId={workspaceId}
      mode={mode}
      counts={counts}
      onOpenSettings={openSettings}
      onBack={backToApp}
    />
  );

  return (
    <div className="flex min-h-dvh bg-canvas md:h-dvh md:min-h-0">
      <div className="hidden w-[248px] shrink-0 md:block">{sidebar}</div>

      <MobileDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)}>
        {sidebar}
      </MobileDrawer>

      <div className="flex min-w-0 flex-1 flex-col md:py-2 md:pr-2">
        <Topbar unread={counts.unread} workspaceId={workspaceId} onOpenMenu={() => setDrawerOpen(true)} />
        <main
          ref={scrollRef}
          className="min-h-0 flex-1 bg-background md:overflow-y-auto md:rounded-xl md:border md:shadow-xs"
        >
          <div className="page-gutter py-8 md:py-12">
            <div key={location.pathname} className="mx-auto w-full max-w-6xl animate-page-in">
              <Outlet />
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}

/** Always mounted so it can slide out as smoothly as it slides in. */
function MobileDrawer({
  open,
  onClose,
  children,
}: {
  open: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const panelRef = React.useRef<HTMLDivElement | null>(null);
  React.useEffect(() => {
    const node = panelRef.current;
    if (!node) return;
    if (open) node.removeAttribute("inert");
    else node.setAttribute("inert", "");
  }, [open]);

  return (
    <div className={cn("fixed inset-0 z-40 md:hidden", !open && "pointer-events-none")} aria-hidden={!open}>
      <button
        type="button"
        tabIndex={-1}
        aria-label="Close navigation"
        onClick={onClose}
        className={cn(
          "absolute inset-0 bg-overlay/30 backdrop-blur-[2px] transition-opacity duration-300 ease-out dark:bg-overlay/60",
          open ? "opacity-100" : "opacity-0",
        )}
      />
      <div
        ref={panelRef}
        className={cn(
          "absolute inset-y-0 left-0 w-[280px] max-w-[85vw] border-r bg-canvas shadow-lg transition-transform duration-400 ease-out",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        {children}
      </div>
    </div>
  );
}
