import { cn } from "@/lib/utils";
import * as React from "react";

/**
 * Animates content open and closed (height + fade) without measuring, using the
 * `grid-template-rows: 0fr -> 1fr` technique. Children stay mounted while closing so the
 * collapse is visible, then unmount once it has finished.
 */
export function Reveal({
  open,
  children,
  className,
}: {
  open: boolean;
  children: React.ReactNode;
  className?: string;
}) {
  const [mounted, setMounted] = React.useState(open);
  const [expanded, setExpanded] = React.useState(open);

  React.useEffect(() => {
    if (open) {
      setMounted(true);
      // Let the collapsed state paint first so the expansion transitions.
      const frame = requestAnimationFrame(() => requestAnimationFrame(() => setExpanded(true)));
      return () => cancelAnimationFrame(frame);
    }
    setExpanded(false);
    const timer = window.setTimeout(() => setMounted(false), 260);
    return () => window.clearTimeout(timer);
  }, [open]);

  if (!mounted) return null;
  return (
    <div
      className={cn(
        "grid transition-[grid-template-rows,opacity] duration-250 ease-out",
        expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0",
      )}
      aria-hidden={!open || undefined}
    >
      <div className={cn("min-h-0 overflow-hidden", className)}>{children}</div>
    </div>
  );
}
