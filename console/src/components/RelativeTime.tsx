import { formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import * as React from "react";

/** Relative time ("3 hours ago") with the full timestamp on hover and in the `title`. */
export function RelativeTime({ value, className }: { value: string | null | undefined; className?: string }) {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, []);
  if (!value) return <span className={cn("text-muted-foreground", className)}>–</span>;
  return (
    <time dateTime={value} title={formatDateTime(value)} className={cn("whitespace-nowrap", className)}>
      {formatRelative(value, now)}
    </time>
  );
}

export function DateTime({ value, className }: { value: string | null | undefined; className?: string }) {
  if (!value) return <span className={cn("text-muted-foreground", className)}>–</span>;
  return (
    <time dateTime={value} className={cn("whitespace-nowrap", className)}>
      {formatDateTime(value)}
    </time>
  );
}
