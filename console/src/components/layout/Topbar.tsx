import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useAuth, useCurrentWorkspace } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Bell, Check, ChevronsUpDown, LogOut, Menu, User } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

export function Topbar({
  workspaceId,
  unread,
  onToggleSidebar,
}: {
  workspaceId: string;
  unread: number;
  onToggleSidebar: () => void;
}) {
  const { me, logout } = useAuth();
  const current = useCurrentWorkspace();
  const navigate = useNavigate();

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-card/95 px-4 backdrop-blur md:px-6">
      <Button
        variant="ghost"
        size="icon"
        className="md:hidden"
        onClick={onToggleSidebar}
        aria-label="Toggle navigation"
      >
        <Menu />
      </Button>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" className="max-w-[16rem] justify-between gap-2 font-medium">
            <span className="truncate">{current?.name ?? "Workspace"}</span>
            {current ? (
              <span className="rounded bg-muted px-1 py-0.5 text-[10px] font-medium uppercase text-muted-foreground">
                {current.role}
              </span>
            ) : null}
            <ChevronsUpDown className="h-3.5 w-3.5 text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <DropdownMenuLabel>Switch workspace</DropdownMenuLabel>
          {me?.workspaces.map((ws) => (
            <DropdownMenuItem
              key={ws.id}
              onSelect={() => navigate(`/w/${ws.id}/inbox`)}
              className={cn(ws.id === workspaceId && "font-medium")}
            >
              <span className="flex-1 truncate">{ws.name}</span>
              <span className="text-[10px] uppercase text-muted-foreground">{titleCase(ws.role)}</span>
              {ws.id === workspaceId ? <Check className="h-4 w-4" /> : null}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <div className="flex-1" />

      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="ghost" size="icon" asChild>
            <Link to={`/w/${workspaceId}/inbox`} aria-label={`Inbox, ${unread} unread`} className="relative">
              <Bell />
              {unread > 0 ? (
                <span className="absolute -right-0.5 -top-0.5 min-w-[1.1rem] rounded-full bg-seal px-1 text-center text-[10px] font-semibold leading-[1.1rem] text-white">
                  {unread > 99 ? "99+" : unread}
                </span>
              ) : null}
            </Link>
          </Button>
        </TooltipTrigger>
        <TooltipContent>
          {unread ? `${unread} unread notifications` : "No unread notifications"}
        </TooltipContent>
      </Tooltip>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="sm" className="gap-2">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-100 text-brand-700">
              <User className="h-3.5 w-3.5" />
            </span>
            <span className="hidden max-w-[10rem] truncate sm:inline">{me?.user.name || me?.user.email}</span>
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel className="font-normal">
            <div className="text-sm font-medium text-foreground">{me?.user.name || "Signed in"}</div>
            <div className="truncate text-xs">{me?.user.email}</div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => void logout()}>
            <LogOut /> Log out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
