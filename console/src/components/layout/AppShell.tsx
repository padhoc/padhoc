import { Sidebar } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { useAuth } from "@/lib/auth";
import { useInbox } from "@/lib/queries";
import { cn } from "@/lib/utils";
import * as React from "react";
import { Navigate, Outlet, useParams } from "react-router-dom";

/** Workspace shell: sticky sidebar, top bar with bell + switcher + user menu, routed content. */
export function AppShell() {
  const { workspaceId = "" } = useParams<{ workspaceId: string }>();
  const { me } = useAuth();
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const inbox = useInbox(workspaceId, { enabled: Boolean(workspaceId) });

  const known = me?.workspaces.some((w) => w.id === workspaceId);
  if (me && !known) {
    const first = me.workspaces[0];
    return <Navigate to={first ? `/w/${first.id}/inbox` : "/login"} replace />;
  }

  const unread = inbox.data?.unread ?? 0;
  const pending = inbox.data?.pending_approvals ?? 0;

  return (
    <div className="flex min-h-screen">
      <div className="sticky top-0 hidden h-screen md:block">
        <Sidebar workspaceId={workspaceId} unread={unread} pendingApprovals={pending} />
      </div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 md:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-brand-900/40"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 animate-in slide-in-from-left">
            <Sidebar
              workspaceId={workspaceId}
              unread={unread}
              pendingApprovals={pending}
              onNavigate={() => setMobileOpen(false)}
            />
          </div>
        </div>
      ) : null}

      <div className={cn("flex min-w-0 flex-1 flex-col")}>
        <Topbar workspaceId={workspaceId} unread={unread} onToggleSidebar={() => setMobileOpen((o) => !o)} />
        <main className="page-gutter flex-1 py-6">
          <div className="mx-auto w-full max-w-7xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
