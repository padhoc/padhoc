import { ConfirmDialog } from "@/components/ConfirmDialog";
import { IdChip } from "@/components/Fingerprint";
import { DateTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useWorkspaceUser } from "@/lib/queries";
import { useDecideApproval } from "@/lib/queries-data";
import type { ApprovalDetail } from "@/lib/types";
import { Check, ShieldCheck, X } from "lucide-react";
import * as React from "react";

function DecidedBy({ userId }: { userId: string | null }) {
  const ws = useWorkspaceId();
  const user = useWorkspaceUser(ws, userId);
  if (!userId) return <span>–</span>;
  if (user.data) return <span>{user.data.name || user.data.email}</span>;
  return <IdChip value={userId} />;
}

/** Approve / reject with an optional comment, or the decision that was taken. */
export function DecisionPanel({ detail }: { detail: ApprovalDetail }) {
  const ws = useWorkspaceId();
  const { canApprove } = usePermissions();
  const decide = useDecideApproval(ws, detail.approval.id);
  const { toast } = useToast();
  const [comment, setComment] = React.useState("");
  const [confirm, setConfirm] = React.useState<"approve" | "reject" | null>(null);
  const { approval, delivery, snapshot, destination } = detail;

  if (approval.status !== "pending") {
    return (
      <div className="rounded-lg border bg-card p-5">
        <div className="mb-3 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-brand-600" aria-hidden />
          <h2 className="text-sm font-semibold">Decision</h2>
          <StatusBadge status={approval.status} />
          {approval.auto ? <span className="text-xs text-muted-foreground">automatic</span> : null}
        </div>
        <dl className="space-y-2 text-sm">
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">By</dt>
            <dd>
              {approval.auto ? (
                "Policy rule (auto-approve)"
              ) : (
                <DecidedBy userId={approval.decided_by_user_id} />
              )}
            </dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">When</dt>
            <dd>
              <DateTime value={approval.decided_at} />
            </dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">Comment</dt>
            <dd>
              {approval.comment ? (
                <q>{approval.comment}</q>
              ) : (
                <span className="text-muted-foreground">none</span>
              )}
            </dd>
          </div>
          {approval.inherited_from_id ? (
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Inherited from</dt>
              <dd>
                <IdChip value={approval.inherited_from_id} />
              </dd>
            </div>
          ) : null}
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">Delivery</dt>
            <dd>
              <StatusBadge status={delivery.status} />
            </dd>
          </div>
        </dl>
      </div>
    );
  }

  const run = (approve: boolean) =>
    decide.mutate(
      { approve, comment: comment.trim() || undefined },
      {
        onSuccess: (res) => {
          toast({
            title: approve ? "Approved" : "Rejected",
            description: approve
              ? `Delivery is now ${res.delivery_status.replace("_", " ")}.`
              : "The delivery will not happen.",
            variant: "success",
          });
          setConfirm(null);
        },
        onError: (err) => {
          toast({ title: "Decision failed", description: errorMessage(err), variant: "error" });
          setConfirm(null);
        },
      },
    );

  return (
    <div className="rounded-lg border border-seal/40 bg-seal-light/40 p-5">
      <div className="mb-1 flex items-center gap-2">
        <ShieldCheck className="h-4 w-4 text-seal-dark" aria-hidden />
        <h2 className="text-sm font-semibold">Your decision</h2>
      </div>
      <p className="mb-4 text-sm text-foreground/80">
        Approving sends exactly this snapshot (fingerprint above) to <strong>{destination.name}</strong> as “
        {delivery.list_name}”. Nothing else, nothing newer.
      </p>
      <div className="space-y-1.5">
        <Label htmlFor="decision-comment">Comment (optional)</Label>
        <Textarea
          id="decision-comment"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Why you approve or reject; stored in the audit log."
          disabled={!canApprove}
          rows={3}
        />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant="approve"
          onClick={() => setConfirm("approve")}
          disabled={!canApprove || decide.isPending}
        >
          <Check /> Approve
        </Button>
        <Button
          variant="destructive"
          onClick={() => setConfirm("reject")}
          disabled={!canApprove || decide.isPending}
        >
          <X /> Reject
        </Button>
      </div>
      {!canApprove ? (
        <p className="mt-3 text-xs text-muted-foreground">
          Viewers cannot decide. Ask an approver, admin or owner.
        </p>
      ) : null}

      <ConfirmDialog
        open={confirm === "approve"}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={`Approve delivery of snapshot #${snapshot.number}?`}
        description={`${delivery.list_name} will be sent to ${destination.name} (${destination.type}). This cannot be undone once delivered.`}
        confirmLabel="Approve and deliver"
        variant="approve"
        loading={decide.isPending}
        onConfirm={() => run(true)}
      />
      <ConfirmDialog
        open={confirm === "reject"}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={`Reject delivery of snapshot #${snapshot.number}?`}
        description="The agent is told the delivery was rejected. The snapshot itself stays sealed."
        confirmLabel="Reject"
        variant="destructive"
        loading={decide.isPending}
        onConfirm={() => run(false)}
      />
    </div>
  );
}
