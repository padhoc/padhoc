import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useWorkspaceId } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { useDeliveries } from "@/lib/queries-data";
import { Send } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

const STATUSES = [
  "pending_approval",
  "approved",
  "queued",
  "delivering",
  "delivered",
  "failed",
  "rejected",
  "expired",
];

export function DeliveriesPage() {
  const ws = useWorkspaceId();
  const [status, setStatus] = React.useState("all");
  const deliveries = useDeliveries(ws, status === "all" ? {} : { status });

  return (
    <div>
      <PageHeader
        title="Deliveries"
        description="Every request to send a sealed snapshot to one destination, and what happened to it."
      >
        <div className="mt-3 flex items-center gap-2">
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="h-8 w-44" aria-label="Filter by status">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {titleCase(s)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </PageHeader>
      <QueryState query={deliveries}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Send}
              title="No deliveries"
              description="Agents request deliveries with deliver_snapshot; they show up here."
            />
          ) : (
            <div className="overflow-hidden rounded-lg border bg-card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Snapshot</th>
                    <th>List name</th>
                    <th>Destination</th>
                    <th>Purpose</th>
                    <th>Status</th>
                    <th>Approval</th>
                    <th>Requested</th>
                    <th>Delivered</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <Link
                          to={`/w/${ws}/snapshots/${d.snapshot_id}`}
                          className="font-medium text-brand-600 hover:underline"
                        >
                          #{d.snapshot_number}
                        </Link>
                      </td>
                      <td>
                        <Link to={`/w/${ws}/deliveries/${d.id}`} className="font-medium hover:underline">
                          {d.list_name}
                        </Link>
                      </td>
                      <td>
                        {d.destination.name}{" "}
                        <Badge variant="grey" className="ml-1 font-normal">
                          {d.destination.type}
                        </Badge>
                      </td>
                      <td>
                        <Badge variant="brand">{d.purpose}</Badge>
                      </td>
                      <td>
                        <StatusBadge status={d.status} />
                      </td>
                      <td className="text-xs text-muted-foreground">
                        {d.approval ? (
                          <Link to={`/w/${ws}/approvals/${d.approval.id}`} className="hover:underline">
                            {titleCase(d.approval.status)}
                            {d.approval.auto ? " (auto)" : ""}
                          </Link>
                        ) : (
                          "–"
                        )}
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={d.created_at} />
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={d.delivered_at} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryState>
    </div>
  );
}
