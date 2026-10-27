import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuth } from "@/lib/auth";
import { type ThemePreference, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { BookText, ChevronsUpDown, LogOut, type LucideIcon, Monitor, Moon, Sun } from "lucide-react";

const THEMES: { value: ThemePreference; label: string; icon: LucideIcon }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

function initials(name: string | null | undefined, email: string | null | undefined): string {
  const source = (name || email || "?").trim();
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  const letters = parts.length > 1 ? `${parts[0]![0]}${parts[1]![0]}` : source.slice(0, 2);
  return letters.toUpperCase();
}

export function Avatar({ name, email, className }: { name?: string; email?: string; className?: string }) {
  return (
    <span
      className={cn(
        "flex h-7 w-7 shrink-0 items-center justify-center rounded-full border bg-background text-[11px] font-semibold tracking-wide text-foreground shadow-xs",
        className,
      )}
      aria-hidden
    >
      {initials(name, email)}
    </span>
  );
}

/** Account menu at the foot of the sidebar: who you are, theme, API docs, log out. */
export function UserMenu() {
  const { me, logout, status } = useAuth();
  const { theme, setTheme } = useTheme();
  const user = me?.user;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="group flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left outline-none transition-colors duration-150 hover:bg-foreground/[0.05] focus-visible:ring-4 focus-visible:ring-foreground/10 data-[state=open]:bg-foreground/[0.05]"
        >
          <Avatar name={user?.name} email={user?.email} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium leading-tight">
              {user?.name || user?.email || "Signed in"}
            </span>
            {user?.name ? (
              <span className="block truncate text-xs leading-tight text-muted-foreground">{user.email}</span>
            ) : null}
          </span>
          <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-subtle-foreground transition-colors group-hover:text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" sideOffset={8} className="w-[15rem]">
        <DropdownMenuLabel className="pb-2">
          <span className="block truncate text-sm font-medium text-foreground">
            {user?.name || "Signed in"}
          </span>
          <span className="block truncate text-xs font-normal">{user?.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>Theme</DropdownMenuLabel>
        <DropdownMenuGroup
          className="mx-1 mb-1 grid grid-cols-3 gap-1 rounded-lg bg-muted p-1"
          aria-label="Theme"
        >
          {THEMES.map((option) => (
            <DropdownMenuItem
              key={option.value}
              role="menuitemradio"
              aria-checked={theme === option.value}
              onSelect={(event) => {
                // Keep the menu open so the change can be seen and undone.
                event.preventDefault();
                setTheme(option.value);
              }}
              className={cn(
                "flex-col gap-1 rounded-md px-1 py-1.5 text-xs text-muted-foreground focus:bg-background/70 [&>svg]:size-3.5",
                theme === option.value &&
                  "bg-background text-foreground shadow-xs focus:bg-background dark:bg-accent [&>svg]:text-foreground",
              )}
            >
              <option.icon />
              {option.label}
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <a href="/api/openapi.json" target="_blank" rel="noreferrer">
            <BookText /> API reference
          </a>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void logout()}>
          <LogOut /> Log out
        </DropdownMenuItem>
        {status?.version ? (
          <div className="px-2.5 pb-1 pt-2 text-2xs text-subtle-foreground">
            Sealpod {status.version} · AGPL-3.0
          </div>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
