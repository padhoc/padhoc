import { EmptyState } from "@/components/EmptyState";
import { Mono } from "@/components/Fingerprint";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { useSources } from "@/lib/queries-data";
import { Database, Plus } from "lucide-react";
import { Link } from "react-router-dom";

export function SourcesPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const sources = useSources(ws);

  return (
    <div>
      <PageHeader
        title="Sources"
        description="Postgres databases Sealpod reads from, through a read-only role and the views of a template."
        actions={
          canManage ? (
            <Button asChild>
              <Link to={`/w/${ws}/sources/new`}>
                <Plus /> Add source
              </Link>
            </Button>
          ) : null
        }
      />
      <QueryState query={sources}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No sources yet"
              description="Add a Postgres database with a read-only user; the catalog of its template tells agents what they may query."
              action={
                canManage ? (
                  <Button asChild>
                    <Link to={`/w/${ws}/sources/new`}>Add source</Link>
                  </Button>
                ) : null
              }
            />
          ) : (
            <div className="overflow-hidden rounded-lg border bg-card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Slug</th>
                    <th>Template</th>
                    <th>Connection</th>
                    <th>Key</th>
                    <th className="text-right">Max rows</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <Link
                          to={`/w/${ws}/sources/${s.id}`}
                          className="font-medium text-brand-600 hover:underline"
                        >
                          {s.name}
                        </Link>
                      </td>
                      <td>
                        <Mono>{s.slug}</Mono>
                      </td>
                      <td>
                        <Link to={`/w/${ws}/templates/${s.template_id}`} className="hover:underline">
                          {s.template_slug ?? s.template_id.slice(0, 8)}
                        </Link>
                      </td>
                      <td className="font-mono text-xs text-muted-foreground">
                        {s.connection.user}@{s.connection.host}:{s.connection.port}/{s.connection.dbname}
                      </td>
                      <td>
                        <Mono>{s.key_column}</Mono>{" "}
                        <Badge variant="grey" className="ml-1 font-normal">
                          {s.key_type}
                        </Badge>
                      </td>
                      <td className="text-right tabular-nums">{formatNumber(s.max_rows)}</td>
                      <td>
                        <StatusBadge status={s.enabled ? "enabled" : "disabled"} />
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={s.created_at} />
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
