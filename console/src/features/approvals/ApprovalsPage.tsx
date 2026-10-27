import { EmptyState } from "@/components/EmptyState";
import { Fingerprint } from "@/components/Fingerprint";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { useApprovals } from "@/lib/queries-data";
import type { ApprovalDetail } from "@/lib/types";
import { CheckSquare } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

const DECIDED = ["approved", "rejected", "expired", "superseded"] as const;

export function ApprovalsPage() {
  const ws = useWorkspaceId();
  const [tab, setTab] = React.useState<"pending" | "decided">("pending");
  const pending = useApprovals(ws, "pending");
  const approved = useApprovals(ws, "approved");
  const rejected = useApprovals(ws, "rejected");
  const expired = useApprovals(ws, "expired");
  const superseded = useApprovals(ws, "superseded");

  const decidedQuery = {
    data:
      approved.data && rejected.data && expired.data && superseded.data
        ? [...approved.data, ...rejected.data, ...expired.data, ...superseded.data].sort((a, b) =>
            (b.approval.decided_at ?? b.approval.created_at).localeCompare(
              a.approval.decided_at ?? a.approval.created_at,
            ),
          )
        : undefined,
    isPending: approved.isPending || rejected.isPending || expired.isPending || superseded.isPending,
    error: approved.error ?? rejected.error ?? expired.error ?? superseded.error,
    refetch: () =>
      Promise.all([approved.refetch(), rejected.refetch(), expired.refetch(), superseded.refetch()]),
  };

  return (
    <div>
      <PageHeader
        title="Approvals"
        description="A human decides which exact list goes to which destination. Pending items need you; decided ones are history."
      >
        <Tabs value={tab} onValueChange={(v) => setTab(v as "pending" | "decided")} className="mt-6">
          <TabsList>
            <TabsTrigger value="pending">
              Pending
              {pending.data?.length ? (
                <span className="ml-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-foreground px-1.5 text-[10.5px] font-semibold tabular-nums text-background">
                  {pending.data.length}
                </span>
              ) : null}
            </TabsTrigger>
            <TabsTrigger value="decided">Decided</TabsTrigger>
          </TabsList>
        </Tabs>
      </PageHeader>

      {tab === "pending" ? (
        <QueryState query={pending}>
          {(items) =>
            items.length === 0 ? (
              <EmptyState
                icon={CheckSquare}
                title="Nothing waiting"
                description="New approval requests appear here and in your inbox."
              />
            ) : (
              <ApprovalTable ws={ws} items={items} />
            )
          }
        </QueryState>
      ) : (
        <QueryState query={decidedQuery}>
          {(items) =>
            items.length === 0 ? (
              <EmptyState
                icon={CheckSquare}
                title="No decisions yet"
                description={`Statuses shown here: ${DECIDED.join(", ")}.`}
              />
            ) : (
              <ApprovalTable ws={ws} items={items} decided />
            )
          }
        </QueryState>
      )}
    </div>
  );
}

function ApprovalTable({
  ws,
  items,
  decided = false,
}: { ws: string; items: ApprovalDetail[]; decided?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
      <table className="data-table">
        <thead>
          <tr>
            <th>Snapshot</th>
            <th className="text-right">Rows</th>
            <th>Purpose</th>
            <th>Destination</th>
            <th>List name</th>
            <th>Fingerprint</th>
            {decided ? <th>Status</th> : null}
            <th>{decided ? "Decided" : "Requested"}</th>
            <th className="w-24" />
          </tr>
        </thead>
        <tbody>
          {items.map(({ approval, delivery, snapshot, destination }) => (
            <tr key={approval.id}>
              <td>
                <Link to={`/w/${ws}/snapshots/${snapshot.id}`} className="link-quiet">
                  #{snapshot.number}
                </Link>
                {snapshot.warnings.length ? (
                  <Badge variant="attention" className="ml-2 font-normal">
                    {snapshot.warnings.length} warning{snapshot.warnings.length > 1 ? "s" : ""}
                  </Badge>
                ) : null}
              </td>
              <td className="text-right tabular-nums">{formatNumber(snapshot.rows?.count)}</td>
              <td>
                <Badge variant="outline">{snapshot.purpose}</Badge>
              </td>
              <td>
                {destination.name}{" "}
                <Badge variant="neutral" className="ml-1 font-normal">
                  {destination.type}
                </Badge>
              </td>
              <td>{delivery.list_name}</td>
              <td>
                <Fingerprint value={approval.fingerprint} />
              </td>
              {decided ? (
                <td>
                  <StatusBadge status={approval.status} />
                  {approval.auto ? <span className="ml-1 text-xs text-muted-foreground">auto</span> : null}
                </td>
              ) : null}
              <td className="text-muted-foreground">
                <RelativeTime
                  value={decided ? (approval.decided_at ?? approval.created_at) : approval.created_at}
                />
              </td>
              <td className="text-right">
                <Button asChild size="sm" variant={decided ? "outline" : "default"}>
                  <Link to={`/w/${ws}/approvals/${approval.id}`}>{decided ? "View" : "Review"}</Link>
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
