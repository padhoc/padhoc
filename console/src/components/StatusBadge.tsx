import { Badge, type BadgeProps } from "@/components/ui/badge";
import { titleCase } from "@/lib/format";

type Variant = NonNullable<BadgeProps["variant"]>;

const STATUS_VARIANTS: Record<string, Variant> = {
  // snapshots
  queued: "blue",
  running: "blue",
  sealed: "green",
  failed: "red",
  expired: "grey",
  // deliveries
  pending_approval: "amber",
  approved: "green",
  delivering: "blue",
  delivered: "green",
  rejected: "red",
  // approvals
  pending: "amber",
  superseded: "grey",
  // catalogs
  draft: "amber",
  published: "green",
  // deletion requests
  done: "green",
  processing: "blue",
  // generic
  enabled: "green",
  disabled: "grey",
  revoked: "grey",
  active: "green",
};

export function statusVariant(status: string | null | undefined): Variant {
  if (!status) return "grey";
  return STATUS_VARIANTS[status] ?? "secondary";
}

export function StatusBadge({
  status,
  className,
}: { status: string | null | undefined; className?: string }) {
  if (!status) return null;
  return (
    <Badge variant={statusVariant(status)} className={className}>
      {titleCase(status)}
    </Badge>
  );
}
