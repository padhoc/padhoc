import { SealLogo } from "@/components/SealLogo";
import { Button } from "@/components/ui/button";
import { useCurrentWorkspace } from "@/lib/auth";
import { Inbox, Menu } from "lucide-react";
import { Link } from "react-router-dom";

/** Slim bar for small screens only; on desktop the sidebar carries all of this. */
export function Topbar({
  workspaceId,
  unread,
  onOpenMenu,
}: {
  workspaceId: string;
  unread: number;
  onOpenMenu: () => void;
}) {
  const current = useCurrentWorkspace();

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur-xl md:hidden">
      <Button variant="ghost" size="icon" onClick={onOpenMenu} aria-label="Open navigation">
        <Menu />
      </Button>
      <Link to={`/w/${workspaceId}/inbox`} className="flex min-w-0 items-center gap-2">
        <SealLogo size={22} />
        <span className="truncate text-sm font-semibold">{current?.name ?? "Sealpod"}</span>
      </Link>
      <div className="flex-1" />
      <Button variant="ghost" size="icon" asChild>
        <Link to={`/w/${workspaceId}/inbox`} aria-label={`Inbox, ${unread} unread`} className="relative">
          <Inbox />
          {unread > 0 ? (
            <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-foreground px-1 text-[10px] font-semibold tabular-nums text-background">
              {unread > 99 ? "99+" : unread}
            </span>
          ) : null}
        </Link>
      </Button>
    </header>
  );
}
