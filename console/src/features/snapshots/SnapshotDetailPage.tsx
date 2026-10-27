import { IdChip } from "@/components/Fingerprint";
import { JsonBlock } from "@/components/JsonView";
import { KeyValue } from "@/components/KeyValue";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { ErrorState, LoadingRows, QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SnapshotReportView } from "@/features/snapshots/SnapshotReport";
import { api, wsPath } from "@/lib/api";
import { useWorkspaceId } from "@/lib/auth";
import { formatNumber, titleCase } from "@/lib/format";
import { dataKeys, useSnapshot } from "@/lib/queries-data";
import type { Snapshot } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import * as React from "react";
import { Link, useParams } from "react-router-dom";

export function SnapshotDetailPage() {
  const ws = useWorkspaceId();
  const { snapshotId = "" } = useParams();
  const query = useSnapshot(ws, snapshotId);

  return (
    <QueryState query={query}>
      {(s) => (
        <div>
          <PageHeader
            crumbs={[{ label: "Snapshots", to: `/w/${ws}/snapshots` }, { label: `#${s.number}` }]}
            title={
              <span className="inline-flex items-center gap-3">
                Snapshot #{s.number} <StatusBadge status={s.status} />
              </span>
            }
            description={
              <>
                Created <RelativeTime value={s.created_at} />
                {s.sealed_at ? (
                  <>
                    , sealed <RelativeTime value={s.sealed_at} />
                  </>
                ) : null}
                {s.expires_at ? (
                  <>
                    , data expires <RelativeTime value={s.expires_at} />
                  </>
                ) : null}
                {s.data_deleted_at ? (
                  <>
                    , data deleted <RelativeTime value={s.data_deleted_at} />
                  </>
                ) : null}
                .
              </>
            }
          />

          {s.error ? (
            <ErrorState error={new Error(s.error)} title="Snapshot failed" className="mb-6" />
          ) : null}

          <Lineage ws={ws} snapshot={s} />

          <SnapshotReportView ws={ws} snapshot={s} parent={null} />

          <section className="mt-6">
            <SectionTitle>Deliveries of this snapshot</SectionTitle>
            {s.deliveries?.length ? (
              <div className="overflow-hidden rounded-lg border bg-card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>List name</th>
                      <th>Destination</th>
                      <th>Status</th>
                      <th>Approval</th>
                      <th>Requested</th>
                      <th>Delivered</th>
                    </tr>
                  </thead>
                  <tbody>
                    {s.deliveries.map((d) => (
                      <tr key={d.id}>
                        <td>
                          <Link
                            to={`/w/${ws}/deliveries/${d.id}`}
                            className="font-medium text-brand-600 hover:underline"
                          >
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
                          <StatusBadge status={d.status} />
                        </td>
                        <td className="text-xs">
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
            ) : (
              <p className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
                This snapshot has not been delivered anywhere.
              </p>
            )}
          </section>

          <ManifestSection ws={ws} snapshotId={s.id} />
        </div>
      )}
    </QueryState>
  );
}

function Lineage({ ws, snapshot }: { ws: string; snapshot: Snapshot }) {
  const hasLineage =
    snapshot.parent_id || snapshot.superseded_by_id || snapshot.derivation || snapshot.children?.length;
  if (!hasLineage) return null;
  return (
    <section className="mb-6 rounded-lg border bg-card p-5">
      <SectionTitle>Lineage</SectionTitle>
      <KeyValue
        columns={3}
        items={[
          {
            label: "Parent",
            value: snapshot.parent_id ? <SnapshotRef ws={ws} id={snapshot.parent_id} /> : "–",
          },
          {
            label: "Superseded by",
            value: snapshot.superseded_by_id ? <SnapshotRef ws={ws} id={snapshot.superseded_by_id} /> : "–",
          },
          {
            label: "Derivation",
            value: snapshot.derivation ? (
              <span>
                {titleCase(snapshot.derivation.type)}
                {snapshot.derivation.reason ? ` (${titleCase(snapshot.derivation.reason)})` : ""}
                {typeof snapshot.derivation.requested_keys === "number"
                  ? `, ${formatNumber(snapshot.derivation.requested_keys)} key(s)`
                  : ""}
                {snapshot.derivation.request_id ? (
                  <>
                    {" · "}
                    <Link
                      to={`/w/${ws}/deletion-requests/${snapshot.derivation.request_id}`}
                      className="text-brand-600 hover:underline"
                    >
                      deletion request
                    </Link>
                  </>
                ) : null}
              </span>
            ) : (
              "–"
            ),
          },
          {
            label: "Children",
            wide: true,
            value: snapshot.children?.length ? (
              <ul className="flex flex-wrap gap-2">
                {snapshot.children.map((c) => (
                  <li key={c.id}>
                    <Link
                      to={`/w/${ws}/snapshots/${c.id}`}
                      className="inline-flex items-center gap-1 rounded-md border bg-card px-2 py-1 text-xs hover:bg-accent"
                    >
                      #{c.number} <StatusBadge status={c.status} />{" "}
                      <span className="tabular-nums text-muted-foreground">
                        {formatNumber(c.row_count)} rows
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              "–"
            ),
          },
        ]}
      />
    </section>
  );
}

function ManifestSection({ ws, snapshotId }: { ws: string; snapshotId: string }) {
  const [open, setOpen] = React.useState(false);
  // Only fetch with include_manifest once the section is opened.
  const query = useQuery({
    queryKey: dataKeys.snapshot(ws, snapshotId, true),
    queryFn: () => api.get<Snapshot>(wsPath(ws, `/snapshots/${snapshotId}`), { include_manifest: true }),
    enabled: open,
  });
  const enabledQuery = open ? query : null;
  return (
    <section className="mt-6">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="mb-2 inline-flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground"
      >
        <ChevronRight className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-90")} aria-hidden />
        Manifest & signature
      </button>
      {open ? (
        enabledQuery?.isPending ? (
          <LoadingRows rows={3} />
        ) : enabledQuery?.error ? (
          <ErrorState error={enabledQuery.error} />
        ) : enabledQuery?.data ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <div className="mb-1 text-xs text-muted-foreground">manifest.json</div>
              <JsonBlock value={enabledQuery.data.manifest ?? null} maxHeight="32rem" />
            </div>
            <div>
              <div className="mb-1 text-xs text-muted-foreground">signature.json</div>
              <JsonBlock value={enabledQuery.data.signature ?? null} maxHeight="32rem" />
              <div className="mt-3 text-xs text-muted-foreground">
                Verify with the workspace public key on the{" "}
                <Button asChild variant="link" className="h-auto p-0 text-xs">
                  <Link to={`/w/${ws}/settings`}>settings page</Link>
                </Button>
                . Snapshot id <IdChip value={snapshotId} />
              </div>
            </div>
          </div>
        ) : null
      ) : null}
    </section>
  );
}

/** Link to another snapshot by id, showing its number once loaded. */
function SnapshotRef({ ws, id }: { ws: string; id: string }) {
  const query = useSnapshot(ws, id);
  return (
    <Link to={`/w/${ws}/snapshots/${id}`} className="text-brand-600 hover:underline">
      {query.data ? `#${query.data.number}` : `${id.slice(0, 8)}…`}
      {query.data ? (
        <span className="ml-2 text-xs text-muted-foreground">{titleCase(query.data.status)}</span>
      ) : null}
    </Link>
  );
}
