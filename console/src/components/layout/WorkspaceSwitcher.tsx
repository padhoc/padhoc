import { Logo } from "@/components/Logo";
import { CreateWorkspaceDialog } from "@/components/layout/CreateWorkspaceDialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuth, useCurrentWorkspace } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Check, ChevronsUpDown, Plus, Settings } from "lucide-react";
import * as React from "react";
import { useNavigate } from "react-router-dom";

export function WorkspaceSwitcher({ workspaceId }: { workspaceId: string }) {
  const { me } = useAuth();
  const current = useCurrentWorkspace();
  const navigate = useNavigate();
  const [creating, setCreating] = React.useState(false);

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            className="group flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left outline-none transition-colors duration-150 hover:bg-foreground/[0.05] focus-visible:ring-4 focus-visible:ring-foreground/10 data-[state=open]:bg-foreground/[0.05]"
          >
            <Logo size={22} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13.5px] font-semibold leading-tight">
                {current?.name ?? "Padhoc"}
              </span>
              <span className="block truncate text-xs leading-tight text-muted-foreground">
                {current ? titleCase(current.role) : "Workspace"}
              </span>
            </span>
            <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-subtle-foreground transition-colors group-hover:text-muted-foreground" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" sideOffset={6} className="w-64">
          <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
          {me?.workspaces.map((ws) => (
            <DropdownMenuItem
              key={ws.id}
              onSelect={() => navigate(`/w/${ws.id}/inbox`)}
              className={cn(ws.id === workspaceId && "font-medium")}
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-foreground text-[10px] font-semibold uppercase text-background">
                {ws.name.slice(0, 1)}
              </span>
              <span className="flex-1 truncate">{ws.name}</span>
              <span className="text-xs text-muted-foreground">{titleCase(ws.role)}</span>
              {ws.id === workspaceId ? <Check className="!text-foreground" /> : <span className="w-4" />}
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setCreating(true)}>
            <Plus /> New workspace
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => navigate(`/w/${workspaceId}/settings`)}>
            <Settings /> Workspace settings
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {/* Beside the menu, not inside it: the menu unmounts its content when it closes. */}
      <CreateWorkspaceDialog open={creating} onOpenChange={setCreating} />
    </>
  );
}
