import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { Check, Copy } from "lucide-react";
import * as React from "react";

export function CopyButton({
  value,
  label = "Copy",
  className,
  size = "icon-sm",
}: {
  value: string;
  label?: string;
  className?: string;
  size?: "icon-sm" | "icon" | "sm";
}) {
  const [copied, setCopied] = React.useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard may be unavailable (http, permissions) */
    }
  };

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size={size}
          onClick={copy}
          aria-label={copied ? "Copied" : label}
          className={cn("text-muted-foreground hover:text-foreground", className)}
        >
          {copied ? (
            <Check key="check" className="animate-in text-foreground zoom-in-50 duration-200" />
          ) : (
            <Copy key="copy" className="animate-in fade-in-0 duration-200" />
          )}
          {size === "sm" ? <span>{copied ? "Copied" : label}</span> : null}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{copied ? "Copied" : label}</TooltipContent>
    </Tooltip>
  );
}
