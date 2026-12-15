import { EmptyState } from "@/components/EmptyState";
import { Mono } from "@/components/Fingerprint";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { useDestinations } from "@/lib/queries-data";
import { Layers, Plus } from "lucide-react";
import { Link } from "react-router-dom";

export const DESTINATION_TYPE_LABELS: Record<string, string> = {
  brevo: "Brevo",
  resend: "Resend",
  s3: "S3 bucket",
  pull: "Pull via grant",
  feed: "Feed (platform pulls)",
  agent: "Carried by an agent",
};

export function DestinationsPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const destinations = useDestinations(ws);

  return (
    <div>
      <PageHeader
        title="Destinations"
        description="Where approved lists go: an e-mail platform, a bucket, or a consumer that pulls with a service token."
        actions={
          canManage ? (
            <Button asChild>
              <Link to={`/w/${ws}/destinations/new`}>
                <Plus /> Add destination
              </Link>
            </Button>
          ) : null
        }
      />
      <QueryState query={destinations}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Layers}
              title="No destinations"
              description="Add Brevo, Resend, an S3 bucket, a pull or feed destination, or an account an agent delivers into. An agent can also propose one for you to activate."
            />
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Type</th>
                    <th>Accepted keys</th>
                    <th>Approval</th>
                    <th>Credentials</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <Link to={`/w/${ws}/destinations/${d.id}`} className="link-quiet">
                          {d.name}
                        </Link>
                        <div className="text-xs text-muted-foreground">
                          <Mono>{d.slug}</Mono>
                        </div>
                      </td>
                      <td>
                        <Badge variant="neutral">{DESTINATION_TYPE_LABELS[d.type] ?? d.type}</Badge>
                      </td>
                      <td className="text-xs">{d.accepted_key_types.join(", ")}</td>
                      <td className="text-xs">
                        {d.auto_approve.length ? (
                          <span>
                            auto for{" "}
                            {d.auto_approve
                              .filter((r) => r.enabled !== false)
                              .map(
                                (r) =>
                                  `${r.purpose} ≤ ${formatNumber(r.max_rows)}${r.max_change != null ? `, ≤${Math.round(r.max_change * 100)}% change` : ""}`,
                              )
                              .join(", ")}
                          </span>
                        ) : (
                          <span className="text-muted-foreground">always human</span>
                        )}
                      </td>
                      <td className="text-xs">
                        {d.type === "pull" || d.type === "feed" || d.type === "agent" ? (
                          <span className="text-muted-foreground">n/a</span>
                        ) : d.has_credentials ? (
                          "set"
                        ) : (
                          <Badge variant="attention">missing</Badge>
                        )}
                      </td>
                      <td>
                        {d.state === "proposed" ? (
                          <Badge variant="attention">proposed: activate it</Badge>
                        ) : d.state === "declined" ? (
                          <Badge variant="neutral">declined</Badge>
                        ) : (
                          <StatusBadge status={d.enabled ? "enabled" : "disabled"} />
                        )}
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
