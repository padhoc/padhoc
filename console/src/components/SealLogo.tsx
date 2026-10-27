import { cn } from "@/lib/utils";

/** The seal mascot: a simple silhouette, inline so no asset request is needed. */
export function SealLogo({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden
      className={cn("shrink-0", className)}
      role="img"
    >
      <title>Sealpod</title>
      <rect width="32" height="32" rx="8" fill="currentColor" className="text-foreground" />
      <path
        d="M6 21c2-6 6-9 11-9 3 0 5 1 7 3l2-3c.4-.6 1.3-.4 1.4.3L28 16c.2 1-.3 1.6-1 1.6-1.6 0-2.4.6-3.2 1.8-1.3 2.1-4 3.6-7.8 3.6-3.2 0-5.4-.8-7.4-2.2L7.4 24.2c-.5.5-1.3.3-1.4-.4L6 21z"
        fill="currentColor"
        className="text-background"
      />
      <circle cx="23.3" cy="15.4" r=".9" fill="currentColor" className="text-foreground" />
    </svg>
  );
}
