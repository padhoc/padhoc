import { EmptyState } from "@/components/EmptyState";
import { IdChip } from "@/components/Fingerprint";
import { JsonDisclosure } from "@/components/JsonView";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingRows } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useWorkspaceId } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";
import { type AuditFilters, fetchAudit, useAudit } from "@/lib/queries";
import type { AuditEvent } from "@/lib/types";
import { ScrollText, Search } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

const OBJECT_ROUTES: Record<string, string> = {
  snapshot: "snapshots",
  delivery: "deliveries",
  approval: "approvals",
  source: "sources",
  destination: "destinations",
  template: "templates",
  deletion_request: "deletion-requests",
};

function ObjectLink({ ws, event }: { ws: string; event: AuditEvent }) {
  if (!event.object_type) return <span className="text-muted-foreground">–</span>;
  const route = OBJECT_ROUTES[event.object_type];
  return (
    <span className="inline-flex items-center gap-1.5">
      <Badge variant="grey" className="font-normal">
        {event.object_type}
      </Badge>
      {event.object_id ? (
        route ? (
          <Link
            to={`/w/${ws}/${route}/${event.object_id}`}
            className="font-mono text-xs text-brand-600 hover:underline"
          >
            {event.object_id.slice(0, 8)}
          </Link>
        ) : (
          <IdChip value={event.object_id} />
        )
      ) : null}
    </span>
  );
}

function actorVariant(type: AuditEvent["actor_type"]): "brand" | "blue" | "grey" {
  if (type === "user") return "brand";
  if (type === "token") return "blue";
  return "grey";
}

export function AuditPage() {
  const ws = useWorkspaceId();
  const [action, setAction] = React.useState("");
  const [objectId, setObjectId] = React.useState("");
  const [applied, setApplied] = React.useState<AuditFilters>({});
  const first = useAudit(ws, applied);
  const [extra, setExtra] = React.useState<AuditEvent[]>([]);
  const [nextBefore, setNextBefore] = React.useState<number | null | undefined>(undefined);
  const [loadingMore, setLoadingMore] = React.useState(false);
  const [moreError, setMoreError] = React.useState<unknown>(null);

  // biome-ignore lint/correctness/useExhaustiveDependencies: reset pagination when filters change
  React.useEffect(() => {
    setExtra([]);
    setNextBefore(undefined);
  }, [applied]);

  const cursor = nextBefore === undefined ? first.data?.next_before_id : nextBefore;
  const items = [...(first.data?.items ?? []), ...extra];

  const loadMore = async () => {
    if (!cursor) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await fetchAudit(ws, { ...applied, before_id: String(cursor) });
      setExtra((prev) => [...prev, ...page.items]);
      setNextBefore(page.next_before_id);
    } catch (err) {
      setMoreError(err);
    } finally {
      setLoadingMore(false);
    }
  };

  const apply = (event: React.FormEvent) => {
    event.preventDefault();
    setApplied({ action: action.trim() || undefined, object_id: objectId.trim() || undefined });
  };

  return (
    <div>
      <PageHeader
        title="Audit log"
        description="Every change and every agent call, newest first. Details are the exact payload recorded."
      />

      <form onSubmit={apply} className="mb-4 flex flex-wrap items-end gap-3 rounded-lg border bg-card p-3">
        <div className="space-y-1">
          <Label htmlFor="f-action" className="text-xs">
            Action prefix
          </Label>
          <Input
            id="f-action"
            placeholder="snapshot."
            className="h-8 w-48 font-mono text-xs"
            value={action}
            onChange={(e) => setAction(e.target.value)}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="f-object" className="text-xs">
            Object id
          </Label>
          <Input
            id="f-object"
            placeholder="uuid"
            className="h-8 w-72 font-mono text-xs"
            value={objectId}
            onChange={(e) => setObjectId(e.target.value)}
          />
        </div>
        <Button type="submit" size="sm" variant="secondary">
          <Search /> Filter
        </Button>
        {applied.action || applied.object_id ? (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => {
              setAction("");
              setObjectId("");
              setApplied({});
            }}
          >
            Clear
          </Button>
        ) : null}
      </form>

      {first.isPending ? (
        <LoadingRows rows={8} />
      ) : first.error ? (
        <ErrorState error={first.error} onRetry={() => first.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={ScrollText}
          title="No audit events match"
          description="Try a shorter action prefix, e.g. `delivery`."
        />
      ) : (
        <div className="overflow-hidden rounded-lg border bg-card">
          <table className="data-table">
            <thead>
              <tr>
                <th className="w-36">Time</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Object</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {items.map((event) => (
                <tr key={event.id} className="align-top">
                  <td className="text-muted-foreground">
                    <RelativeTime value={event.at} />
                    <div className="text-[11px]">{formatDateTime(event.at)}</div>
                  </td>
                  <td>
                    <Badge variant={actorVariant(event.actor_type)} className="font-normal">
                      {event.actor_label ?? event.actor_type}
                    </Badge>
                  </td>
                  <td>
                    <code className="font-mono text-xs">{event.action}</code>
                  </td>
                  <td>
                    <ObjectLink ws={ws} event={event} />
                  </td>
                  <td className="max-w-md">
                    <JsonDisclosure value={event.details} label="Show details" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-between border-t px-3 py-2 text-xs text-muted-foreground">
            <span>{items.length} events</span>
            {cursor ? (
              <Button size="sm" variant="outline" onClick={loadMore} loading={loadingMore}>
                Load more
              </Button>
            ) : (
              <span>End of log</span>
            )}
          </div>
          {moreError ? <ErrorState error={moreError} className="m-3" /> : null}
        </div>
      )}
    </div>
  );
}
