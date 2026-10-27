import { cn } from "@/lib/utils";
import type * as React from "react";

export interface KeyValueItem {
  label: React.ReactNode;
  value: React.ReactNode;
  /** Span both columns in a 2-column grid. */
  wide?: boolean;
}

/** Compact definition list used on detail pages. */
export function KeyValue({
  items,
  columns = 2,
  className,
}: { items: KeyValueItem[]; columns?: 1 | 2 | 3; className?: string }) {
  const cols = columns === 1 ? "sm:grid-cols-1" : columns === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2";
  return (
    <dl className={cn("grid grid-cols-1 gap-x-6 gap-y-3", cols, className)}>
      {items.map((item, i) => (
        <div key={i} className={cn("min-w-0", item.wide && "sm:col-span-full")}>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{item.label}</dt>
          <dd className="mt-0.5 break-words text-sm">
            {item.value ?? <span className="text-muted-foreground">–</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
