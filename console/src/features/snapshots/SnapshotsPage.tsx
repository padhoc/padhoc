import { EmptyState } from "@/components/EmptyState";
import { Fingerprint } from "@/components/Fingerprint";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useWorkspaceId } from "@/lib/auth";
import { formatNumber, titleCase } from "@/lib/format";
import { usePurposes } from "@/lib/queries";
import { useSnapshots, useSources } from "@/lib/queries-data";
import { Package } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

const STATUSES = ["queued", "running", "sealed", "failed", "expired"];

export function SnapshotsPage() {
  const ws = useWorkspaceId();
  const [status, setStatus] = React.useState("all");
  const [purpose, setPurpose] = React.useState("all");
  const purposes = usePurposes(ws);
  const sources = useSources(ws);
  const snapshots = useSnapshots(ws, {
    status: status === "all" ? undefined : status,
    purpose: purpose === "all" ? undefined : purpose,
  });
  const sourceName = (id: string) => sources.data?.find((s) => s.id === id)?.name ?? id.slice(0, 8);

  return (
    <div>
      <PageHeader
        title="Snapshots"
        description="Frozen query results: Parquet plus a signed manifest. A snapshot never changes once sealed."
      >
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="h-8 w-40" aria-label="Filter by status">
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
          <Select value={purpose} onValueChange={setPurpose}>
            <SelectTrigger className="h-8 w-44" aria-label="Filter by purpose">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All purposes</SelectItem>
              {(purposes.data ?? []).map((p) => (
                <SelectItem key={p.slug} value={p.slug}>
                  {p.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </PageHeader>
      <QueryState query={snapshots}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Package}
              title="No snapshots"
              description="Agents create snapshots through MCP with create_snapshot."
            />
          ) : (
            <div className="overflow-hidden rounded-lg border bg-card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Status</th>
                    <th>Source</th>
                    <th>Purpose</th>
                    <th className="text-right">Rows</th>
                    <th>Created</th>
                    <th>Expires</th>
                    <th>Fingerprint</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <Link
                          to={`/w/${ws}/snapshots/${s.id}`}
                          className="font-medium text-brand-600 hover:underline"
                        >
                          #{s.number}
                        </Link>
                        {s.derivation ? (
                          <Badge variant="grey" className="ml-2 font-normal">
                            derived
                          </Badge>
                        ) : null}
                        {s.superseded_by_id ? (
                          <Badge variant="grey" className="ml-2 font-normal">
                            superseded
                          </Badge>
                        ) : null}
                      </td>
                      <td>
                        <StatusBadge status={s.status} />
                      </td>
                      <td>{sourceName(s.source_id)}</td>
                      <td>
                        <Badge variant="brand">{s.purpose}</Badge>
                      </td>
                      <td className="text-right tabular-nums">{formatNumber(s.row_count)}</td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={s.created_at} />
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={s.expires_at} />
                      </td>
                      <td>
                        <Fingerprint value={s.fingerprint} />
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
