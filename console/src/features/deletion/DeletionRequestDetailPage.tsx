import { IdChip } from "@/components/Fingerprint";
import { KeyValue } from "@/components/KeyValue";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { ErrorState, QueryState } from "@/components/QueryState";
import { DateTime, RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { useWorkspaceId } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { useDeletionRequest } from "@/lib/queries";
import { Link, useParams } from "react-router-dom";

const ACTION_HELP: Record<string, string> = {
  logged_delivered:
    "Already delivered: the match is logged so the destination can be informed; the data cannot be recalled.",
  derive_child:
    "Not delivered yet: a child snapshot without this key was sealed and supersedes the original.",
  none: "No action needed.",
};

export function DeletionRequestDetailPage() {
  const ws = useWorkspaceId();
  const { requestId = "" } = useParams();
  const query = useDeletionRequest(ws, requestId);

  return (
    <div>
      <QueryState query={query}>
        {(req) => (
          <>
            <PageHeader
              crumbs={[
                { label: "Deletion requests", to: `/w/${ws}/deletion-requests` },
                { label: req.masked_key },
              ]}
              title={
                <span className="inline-flex items-center gap-3">
                  <span className="font-mono">{req.masked_key}</span>
                  <StatusBadge status={req.status} />
                </span>
              }
              description="Which sealed snapshots contained this key and what Sealpod did about each."
            />
            <div className="rounded-lg border bg-card p-5">
              <KeyValue
                columns={3}
                items={[
                  { label: "Request id", value: <IdChip value={req.id} chars={36} /> },
                  { label: "Key type", value: <Badge variant="grey">{req.key_type}</Badge> },
                  { label: "Created", value: <DateTime value={req.created_at} /> },
                  {
                    label: "Completed",
                    value: req.completed_at ? (
                      <DateTime value={req.completed_at} />
                    ) : (
                      <RelativeTime value={null} />
                    ),
                  },
                  { label: "Matches", value: req.matches ? req.matches.length : "pending" },
                ]}
              />
              {req.error ? (
                <ErrorState error={new Error(req.error)} title="Processing failed" className="mt-4" />
              ) : null}
            </div>

            <section className="mt-6">
              <SectionTitle>Matches</SectionTitle>
              {!req.matches ? (
                <p className="text-sm text-muted-foreground">Still scanning snapshots…</p>
              ) : req.matches.length === 0 ? (
                <p className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
                  No sealed snapshot contained this key.
                </p>
              ) : (
                <div className="overflow-hidden rounded-lg border bg-card">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Snapshot</th>
                        <th>Status</th>
                        <th>Delivered</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {req.matches.map((m) => (
                        <tr key={m.snapshot_id}>
                          <td>
                            <Link
                              to={`/w/${ws}/snapshots/${m.snapshot_id}`}
                              className="font-medium text-brand-600 hover:underline"
                            >
                              #{m.number}
                            </Link>
                          </td>
                          <td>
                            <StatusBadge status={m.status} />
                          </td>
                          <td>{m.delivered ? "Yes" : "No"}</td>
                          <td>
                            <div className="font-medium">{titleCase(m.action)}</div>
                            <div className="text-xs text-muted-foreground">{ACTION_HELP[m.action]}</div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </QueryState>
    </div>
  );
}
