import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, isApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AlertTriangle, type LucideIcon, RefreshCw } from "lucide-react";
import type * as React from "react";

export function LoadingRows({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} aria-busy="true" aria-live="polite">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-11 w-full" style={{ opacity: 1 - i * 0.14 }} />
      ))}
    </div>
  );
}

/** Monochrome alert box; an inverted icon carries the weight instead of red. */
export function Alert({
  title,
  children,
  className,
  action,
  icon: Icon = AlertTriangle,
}: {
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  action?: React.ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex animate-fade-up items-start gap-3 rounded-xl border border-foreground/15 bg-muted/60 p-4 text-sm",
        className,
      )}
    >
      <span className="mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-foreground text-background">
        <Icon className="h-3 w-3" strokeWidth={2.5} />
      </span>
      <div className="min-w-0 flex-1">
        {title ? <p className="font-medium">{title}</p> : null}
        {children ? (
          <div className={cn("break-words text-muted-foreground", title ? "mt-0.5" : null)}>{children}</div>
        ) : null}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  className,
  title = "Something went wrong",
}: {
  error: unknown;
  onRetry?: () => void;
  className?: string;
  title?: string;
}) {
  const code = isApiError(error) ? error.code : null;
  return (
    <Alert
      title={title}
      className={className}
      action={
        onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw /> Retry
          </Button>
        ) : null
      }
    >
      {errorMessage(error)}
      {code ? (
        <code className="ml-2 rounded-md bg-background px-1.5 py-0.5 font-mono text-xs text-foreground">
          {code}
        </code>
      ) : null}
    </Alert>
  );
}

/** Renders loading / error / content for a react-query result. */
export function QueryState<T>({
  query,
  children,
  rows,
}: {
  query: { data: T | undefined; isPending: boolean; error: unknown; refetch: () => unknown };
  children: (data: T) => React.ReactNode;
  rows?: number;
}) {
  if (query.isPending) return <LoadingRows rows={rows} />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (query.data === undefined) return null;
  return <div className="animate-in fade-in-0 duration-300">{children(query.data)}</div>;
}
