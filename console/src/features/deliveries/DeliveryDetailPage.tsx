import { Fingerprint, IdChip } from "@/components/Fingerprint";
import { JsonBlock } from "@/components/JsonView";
import { KeyValue } from "@/components/KeyValue";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { ErrorState, QueryState } from "@/components/QueryState";
import { DateTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DeliveryTimeline } from "@/features/deliveries/DeliveryTimeline";
import { useWorkspaceId } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { useDelivery } from "@/lib/queries-data";
import { Link, useParams } from "react-router-dom";

export function DeliveryDetailPage() {
  const ws = useWorkspaceId();
  const { deliveryId = "" } = useParams();
  const query = useDelivery(ws, deliveryId);

  return (
    <QueryState query={query}>
      {(d) => (
        <div>
          <PageHeader
            crumbs={[{ label: "Deliveries", to: `/w/${ws}/deliveries` }, { label: d.list_name }]}
            title={
              <span className="inline-flex items-center gap-3">
                “{d.list_name}” <StatusBadge status={d.status} />
              </span>
            }
            description={
              <>
                Snapshot #{d.snapshot_number} to {d.destination.name} ({d.destination.type}) for purpose{" "}
                {d.purpose}.
              </>
            }
            actions={
              d.approval ? (
                <Button asChild variant="outline" size="sm">
                  <Link to={`/w/${ws}/approvals/${d.approval.id}`}>Open approval</Link>
                </Button>
              ) : null
            }
          />

          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
            <div className="space-y-6">
              <div className="rounded-lg border bg-card p-5">
                <KeyValue
                  items={[
                    { label: "Delivery id", value: <IdChip value={d.id} chars={36} /> },
                    {
                      label: "Snapshot",
                      value: (
                        <Link
                          to={`/w/${ws}/snapshots/${d.snapshot_id}`}
                          className="text-brand-600 hover:underline"
                        >
                          #{d.snapshot_number}
                        </Link>
                      ),
                    },
                    {
                      label: "Destination",
                      value: (
                        <Link
                          to={`/w/${ws}/destinations/${d.destination.id}`}
                          className="text-brand-600 hover:underline"
                        >
                          {d.destination.name}
                        </Link>
                      ),
                    },
                    { label: "Purpose", value: <Badge variant="brand">{d.purpose}</Badge> },
                    { label: "Requested", value: <DateTime value={d.created_at} /> },
                    { label: "Delivered", value: <DateTime value={d.delivered_at} /> },
                    {
                      label: "Fingerprint",
                      value: <Fingerprint value={d.approval?.fingerprint} full />,
                      wide: true,
                    },
                  ]}
                />
              </div>

              {d.error ? <ErrorState error={new Error(d.error)} title="Delivery error" /> : null}

              {d.approval ? (
                <section>
                  <SectionTitle>Approval</SectionTitle>
                  <div className="rounded-lg border bg-card p-5">
                    <KeyValue
                      columns={3}
                      items={[
                        { label: "Status", value: <StatusBadge status={d.approval.status} /> },
                        { label: "Decided", value: <DateTime value={d.approval.decided_at} /> },
                        {
                          label: "By",
                          value: d.approval.auto ? (
                            "Policy (auto-approve)"
                          ) : d.approval.decided_by_user_id ? (
                            <IdChip value={d.approval.decided_by_user_id} />
                          ) : (
                            "–"
                          ),
                        },
                        {
                          label: "Comment",
                          value: d.approval.comment ? <q>{d.approval.comment}</q> : "–",
                          wide: true,
                        },
                      ]}
                    />
                  </div>
                </section>
              ) : null}

              <section>
                <SectionTitle>Result</SectionTitle>
                {d.result && Object.keys(d.result as object).length ? (
                  <JsonBlock value={d.result} />
                ) : (
                  <p className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
                    {d.status === "delivered"
                      ? "The destination returned no details."
                      : `No result yet (${titleCase(d.status)}).`}
                  </p>
                )}
              </section>
            </div>

            <aside>
              <SectionTitle>Timeline</SectionTitle>
              <div className="rounded-lg border bg-card p-5">
                <DeliveryTimeline delivery={d} />
              </div>
            </aside>
          </div>
        </div>
      )}
    </QueryState>
  );
}
