import { Badge } from "@/components/ui/badge";
import { titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";

export type StatusTone = "positive" | "progress" | "attention" | "negative" | "neutral";

const STATUS_TONES: Record<string, StatusTone> = {
  // snapshots
  queued: "progress",
  running: "progress",
  sealed: "positive",
  failed: "negative",
  expired: "neutral",
  // deliveries
  pending_approval: "attention",
  approved: "positive",
  delivering: "progress",
  delivered: "positive",
  rejected: "negative",
  // approvals
  pending: "attention",
  superseded: "neutral",
  // catalogs
  draft: "attention",
  published: "positive",
  // deletion requests
  done: "positive",
  processing: "progress",
  // generic
  enabled: "positive",
  disabled: "neutral",
  revoked: "neutral",
  active: "positive",
};

export function statusTone(status: string | null | undefined): StatusTone {
  if (!status) return "neutral";
  return STATUS_TONES[status] ?? "neutral";
}

/**
 * A small shape that says the state without colour:
 * filled = done, pulsing = in progress, ring = waiting, crossed = failed, faint = inactive.
 */
export function StatusDot({ tone, className }: { tone: StatusTone; className?: string }) {
  if (tone === "progress") {
    return (
      <span className={cn("relative flex h-2 w-2 shrink-0", className)} aria-hidden>
        <span className="absolute inset-0 animate-ping-soft rounded-full bg-foreground/50" />
        <span className="relative h-2 w-2 rounded-full bg-foreground" />
      </span>
    );
  }
  if (tone === "attention") {
    return (
      <span
        className={cn("h-2 w-2 shrink-0 rounded-full border-[1.5px] border-foreground", className)}
        aria-hidden
      />
    );
  }
  if (tone === "negative") {
    return <span className={cn("h-2 w-2 shrink-0 rounded-full bg-background", className)} aria-hidden />;
  }
  return (
    <span
      className={cn(
        "h-2 w-2 shrink-0 rounded-full",
        tone === "positive" ? "bg-foreground" : "bg-subtle-foreground/60",
        className,
      )}
      aria-hidden
    />
  );
}

export function StatusBadge({
  status,
  className,
}: { status: string | null | undefined; className?: string }) {
  if (!status) return null;
  const tone = statusTone(status);
  return (
    <Badge variant={tone} className={cn("pl-2", className)}>
      <StatusDot tone={tone} />
      {titleCase(status)}
    </Badge>
  );
}
