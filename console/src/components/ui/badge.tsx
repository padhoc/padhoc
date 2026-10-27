import { cn } from "@/lib/utils";
import { type VariantProps, cva } from "class-variance-authority";
import type * as React from "react";

/**
 * Monochrome badges. Tone is carried by fill and outline, not hue:
 * positive = soft fill, progress = soft fill (pulsing dot via StatusBadge),
 * attention = dashed outline, negative = inverted, neutral = muted.
 */
const badgeVariants = cva(
  "inline-flex h-[22px] items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 text-xs font-medium leading-none transition-colors duration-150",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-transparent bg-secondary text-secondary-foreground",
        outline: "border-border bg-transparent text-foreground",
        neutral: "border-transparent bg-muted text-muted-foreground",
        positive: "border-transparent bg-secondary text-foreground",
        progress: "border-transparent bg-secondary text-foreground",
        attention: "border-dashed border-foreground/35 bg-transparent text-foreground",
        negative: "border-transparent bg-foreground text-background",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
