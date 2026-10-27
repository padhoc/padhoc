import { cn } from "@/lib/utils";
import type * as React from "react";

/** A soft shimmer rather than a blinking block. */
function Skeleton({ className, style, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("animate-shimmer rounded-lg", className)}
      style={{
        backgroundImage:
          "linear-gradient(90deg, hsl(var(--muted)) 0%, hsl(var(--accent)) 40%, hsl(var(--muted)) 80%)",
        backgroundSize: "200% 100%",
        ...style,
      }}
      {...props}
    />
  );
}

export { Skeleton };
