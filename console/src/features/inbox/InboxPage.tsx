import { EmptyState } from "@/components/EmptyState";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { formatNumber, titleCase } from "@/lib/format";
import { useInbox, useMarkRead } from "@/lib/queries";
import { useApprovals } from "@/lib/queries-data";
import type { Notification } from "@/lib/types";
import { cn } from "@/lib/utils";
import { BellOff, CheckCheck, CheckSquare, ExternalLink } from "lucide-react";
import type * as React from "react";
import { Link } from "react-router-dom";

/** Notification links from the API are absolute (`http://host/approvals/<id>`); map them into this workspace. */
function notificationTarget(ws: string, n: Notification): string | null {
  if (n.approval_id) return `/w/${ws}/approvals/${n.approval_id}`;
  if (n.delivery_id) return `/w/${ws}/deliveries/${n.delivery_id}`;
  if (n.snapshot_id) return `/w/${ws}/snapshots/${n.snapshot_id}`;
  if (n.link) {
    try {
      const url = new URL(n.link, window.location.origin);
      return `/w/${ws}${url.pathname}`;
    } catch {
      return null;
    }
  }
  return null;
}

export function InboxPage() {
  const ws = useWorkspaceId();
  const { canApprove } = usePermissions();
  const inbox = useInbox(ws);
  const pending = useApprovals(ws, "pending");
  const markRead = useMarkRead(ws);
  const { toast } = useToast();

  const mark = (ids?: string[]) =>
    markRead.mutate(ids, {
      onError: (err) =>
        toast({ title: "Could not mark as read", description: errorMessage(err), variant: "error" }),
    });

  return (
    <div>
      <PageHeader
        title="Inbox"
        description="Deliveries waiting for a decision and everything Sealpod wants you to know."
      />

      {canApprove ? (
        <section className="mb-12">
          <SectionTitle>Waiting for your approval</SectionTitle>
          <QueryState query={pending} rows={2}>
            {(items) =>
              items.length === 0 ? (
                <EmptyState
                  icon={CheckSquare}
                  title="Nothing to approve"
                  description="When an agent asks to deliver a snapshot to a destination that requires approval, it shows up here."
                />
              ) : (
                <ul className="stagger divide-y overflow-hidden rounded-xl border bg-card shadow-xs">
                  {items.map(({ approval, delivery, snapshot, destination }) => (
                    <li
                      key={approval.id}
                      className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-4 transition-colors duration-150 hover:bg-accent/50"
                    >
                      <div className="min-w-[8rem]">
                        <div className="font-medium">Snapshot #{snapshot.number}</div>
                        <div className="text-xs text-muted-foreground">
                          <RelativeTime value={approval.created_at} />
                        </div>
                      </div>
                      <div className="text-sm">
                        <span className="font-medium tabular-nums">{formatNumber(snapshot.rows?.count)}</span>{" "}
                        <span className="text-muted-foreground">rows</span>
                      </div>
                      <Badge variant="outline">{snapshot.purpose}</Badge>
                      <div className="text-sm">
                        <span className="text-muted-foreground">to </span>
                        {destination.name}
                        <span className="text-muted-foreground"> as </span>“{delivery.list_name}”
                      </div>
                      <div className="ml-auto">
                        <Button asChild size="sm">
                          <Link to={`/w/${ws}/approvals/${approval.id}`}>Review</Link>
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )
            }
          </QueryState>
        </section>
      ) : null}

      <section>
        <SectionTitle
          actions={
            inbox.data && inbox.data.unread > 0 ? (
              <Button variant="ghost" size="sm" onClick={() => mark()} loading={markRead.isPending}>
                <CheckCheck /> Mark all as read
              </Button>
            ) : null
          }
        >
          Notifications
        </SectionTitle>
        <QueryState query={inbox} rows={4}>
          {(data) =>
            data.items.length === 0 ? (
              <EmptyState
                icon={BellOff}
                title="No notifications yet"
                description="Approval requests, deliveries and failures will be listed here."
              />
            ) : (
              <ul className="stagger divide-y overflow-hidden rounded-xl border bg-card shadow-xs">
                {data.items.map((n, i) => {
                  const target = notificationTarget(ws, n);
                  const unread = !n.read_at;
                  return (
                    <li
                      key={n.id}
                      style={{ "--i": i } as React.CSSProperties}
                      className={cn(
                        "group flex gap-3 px-5 py-4 transition-colors duration-150 hover:bg-accent/50",
                        unread && "bg-accent/40",
                      )}
                    >
                      <span
                        className={cn(
                          "mt-[7px] h-2 w-2 shrink-0 rounded-full transition-[background-color,transform] duration-300 ease-out",
                          unread ? "bg-foreground" : "scale-50 bg-transparent",
                        )}
                        aria-label={unread ? "Unread" : undefined}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={cn("text-sm", unread && "font-medium")}>{n.title}</span>
                          <StatusBadge status={n.type.includes("failed") ? "failed" : undefined} />
                          <Badge variant="neutral" className="font-normal">
                            {titleCase(n.type)}
                          </Badge>
                        </div>
                        {n.body ? <p className="mt-0.5 text-sm text-muted-foreground">{n.body}</p> : null}
                        <div className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
                          <RelativeTime value={n.created_at} />
                          {target ? (
                            <Link to={target} className="link-quiet inline-flex items-center gap-1">
                              Open <ExternalLink className="h-3 w-3" />
                            </Link>
                          ) : null}
                          {unread ? (
                            <button
                              type="button"
                              className="transition-colors duration-150 hover:text-foreground"
                              onClick={() => mark([n.id])}
                            >
                              Mark as read
                            </button>
                          ) : null}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )
          }
        </QueryState>
      </section>
    </div>
  );
}
