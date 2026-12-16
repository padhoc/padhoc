import { Mono } from "@/components/Fingerprint";
import { KeyValue } from "@/components/KeyValue";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DecisionPanel } from "@/features/approvals/DecisionPanel";
import { Reasoning } from "@/features/approvals/Reasoning";
import { SnapshotReportView } from "@/features/snapshots/SnapshotReport";
import { useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { useApproval } from "@/lib/queries-data";
import type { Destination } from "@/lib/types";
import { Link, useParams } from "react-router-dom";

function DestinationCard({
  ws,
  destination,
  listName,
}: { ws: string; destination: Destination; listName: string }) {
  const mapping = Object.entries(destination.attribute_mapping ?? {});
  return (
    <div className="rounded-xl border bg-card p-5 shadow-xs">
      <KeyValue
        columns={1}
        items={[
          {
            label: "Destination",
            value: (
              <span className="inline-flex items-center gap-2">
                <Link to={`/w/${ws}/destinations/${destination.id}`} className="link-quiet">
                  {destination.name}
                </Link>
                <Badge variant="neutral">{destination.type}</Badge>
                {!destination.enabled ? <Badge variant="negative">disabled</Badge> : null}
              </span>
            ),
          },
          { label: "List name", value: <q>{listName}</q> },
          {
            label: "Accepted key types",
            value: destination.accepted_key_types.map((k) => (
              <Badge key={k} variant="outline" className="mr-1">
                {k}
              </Badge>
            )),
          },
          {
            label: "Attribute mapping",
            value: mapping.length ? (
              <ul className="space-y-0.5 font-mono text-xs">
                {mapping.map(([col, attr]) => (
                  <li key={col}>
                    {col} <span className="text-muted-foreground">→</span> {attr}
                  </li>
                ))}
              </ul>
            ) : (
              <span className="text-muted-foreground">none (columns are passed as-is)</span>
            ),
          },
          {
            label: "Auto-approve rules",
            value: destination.auto_approve.length ? (
              <ul className="text-xs">
                {destination.auto_approve.map((r, i) => (
                  <li key={i}>
                    <Mono>{r.purpose}</Mono> up to {formatNumber(r.max_rows)} rows
                  </li>
                ))}
              </ul>
            ) : (
              <span className="text-muted-foreground">none; every delivery needs a human</span>
            ),
          },
        ]}
      />
    </div>
  );
}

export function ApprovalDetailPage() {
  const ws = useWorkspaceId();
  const { approvalId = "" } = useParams();
  const query = useApproval(ws, approvalId);

  return (
    <QueryState query={query}>
      {(detail) => {
        const { approval, delivery, snapshot, parent, destination } = detail;
        return (
          <div>
            <PageHeader
              crumbs={[
                { label: "Approvals", to: `/w/${ws}/approvals` },
                { label: `Snapshot #${snapshot.number}` },
              ]}
              title={
                <span className="inline-flex flex-wrap items-center gap-3">
                  Deliver snapshot #{snapshot.number} to {destination.name}
                  <StatusBadge status={approval.status} />
                </span>
              }
              description={
                <>
                  Requested <RelativeTime value={approval.created_at} /> ·{" "}
                  {formatNumber(snapshot.rows?.count)} rows · purpose{" "}
                  <Badge variant="outline">{snapshot.purpose}</Badge> · list “{delivery.list_name}”
                </>
              }
              actions={
                <>
                  <Button asChild variant="outline" size="sm">
                    <Link to={`/w/${ws}/snapshots/${snapshot.id}`}>Snapshot</Link>
                  </Button>
                  <Button asChild variant="outline" size="sm">
                    <Link to={`/w/${ws}/deliveries/${delivery.id}`}>Delivery</Link>
                  </Button>
                </>
              }
            />

            <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_22rem]">
              <div className="min-w-0 space-y-8">
                <Reasoning rationale={delivery.rationale} questions={detail.questions ?? []} />
                <SnapshotReportView ws={ws} snapshot={snapshot} parent={parent} />
              </div>
              <aside className="order-first space-y-6 lg:sticky lg:top-8 lg:order-none lg:self-start">
                <DecisionPanel detail={detail} />
                <section>
                  <SectionTitle>Where it goes</SectionTitle>
                  <DestinationCard ws={ws} destination={destination} listName={delivery.list_name} />
                </section>
                {parent ? (
                  <section>
                    <SectionTitle>Parent snapshot</SectionTitle>
                    <div className="rounded-xl border bg-card p-4 text-sm">
                      <Link to={`/w/${ws}/snapshots/${parent.id}`} className="link-quiet">
                        #{parent.number}
                      </Link>{" "}
                      <StatusBadge status={parent.status} /> · {formatNumber(parent.row_count)} rows ·{" "}
                      <RelativeTime value={parent.created_at} />
                    </div>
                  </section>
                ) : null}
              </aside>
            </div>
          </div>
        );
      }}
    </QueryState>
  );
}
