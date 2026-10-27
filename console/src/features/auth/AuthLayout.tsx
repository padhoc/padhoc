import { SealLogo } from "@/components/SealLogo";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { Moon, Sun } from "lucide-react";
import type * as React from "react";

function ThemeToggle() {
  const { resolved, setTheme } = useTheme();
  const next = resolved === "dark" ? "light" : "dark";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => setTheme(next)}
          aria-label={`Switch to ${next} theme`}
        >
          {resolved === "dark" ? <Sun /> : <Moon />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{resolved === "dark" ? "Light theme" : "Dark theme"}</TooltipContent>
    </Tooltip>
  );
}

/** Centered, card-less layout for the public pages (login, setup, magic link). */
export function AuthLayout({
  title,
  description,
  children,
}: { title: string; description?: React.ReactNode; children: React.ReactNode }) {
  const { status } = useAuth();
  return (
    <div className="relative flex min-h-dvh flex-col bg-canvas">
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>
      <div className="flex flex-1 flex-col items-center justify-center px-5 py-16">
        <div className="stagger w-full max-w-[360px]">
          <div className="mb-10 flex justify-center">
            <SealLogo size={40} />
          </div>
          <div className="mb-8 text-center" style={{ "--i": 1 } as React.CSSProperties}>
            <h1 className="text-2xl font-semibold tracking-[-0.022em]">{title}</h1>
            {description ? (
              <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{description}</p>
            ) : null}
          </div>
          <div style={{ "--i": 2 } as React.CSSProperties}>{children}</div>
        </div>
      </div>
      <footer className="pb-6 text-center text-xs text-subtle-foreground">
        Sealpod{status?.version ? ` ${status.version}` : ""} · sealed snapshots for agents
      </footer>
    </div>
  );
}
