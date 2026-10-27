import { cn } from "@/lib/utils";

/**
 * The Padhoc mark: a geometric lowercase "p" cut out of a rounded square. Drawn with
 * currentColor so it inverts with the theme; inline so no asset request is needed.
 */
export function Logo({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden
      className={cn("shrink-0 text-foreground", className)}
      role="img"
    >
      <title>Padhoc</title>
      <rect width="32" height="32" rx="8" fill="currentColor" />
      <g className="text-background" fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinecap="round">
        <circle cx="16" cy="13.6" r="5.4" />
        <path d="M10.6 8.6V23.8" />
      </g>
    </svg>
  );
}
