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
import { shortFingerprint } from "@/lib/format";
import { useWorkspaceUser } from "@/lib/queries";
import { useDecideApproval } from "@/lib/queries-data";
import type { Approval, ApprovalDetail, RuleCheck } from "@/lib/types";
import { Check, ShieldCheck, X } from "lucide-react";
import * as React from "react";

/** A member, or somebody in a connected app as that app named them: Padhoc did not check who. */
export function DecidedBy({ approval }: { approval: Approval }) {
  const ws = useWorkspaceId();
  const userId = approval.decided_by_user_id;
  const user = useWorkspaceUser(ws, userId);
  if (approval.decided_by) {
    return (
      <span>
        {approval.decided_by.name}{" "}
        <span className="text-muted-foreground">in {approval.decided_by.app ?? "a connected app"}</span>
      </span>
    );
  }
  if (!userId) return <span>–</span>;
  if (user.data) return <span>{user.data.name || user.data.email}</span>;
  return <IdChip value={userId} />;
}

/** Why a rule approved this file, or why none did. */
function RuleCheckSummary({ check }: { check: RuleCheck | null | undefined }) {
  if (!check?.results?.length) return null;
  const change = check.facts?.change;
  if (check.approved_by) {
    return (
      <div>
        <dt className="text-xs text-muted-foreground">Rule</dt>
        <dd>
          Rule {check.approved_by.rule_id} v{check.approved_by.version} held for{" "}
          {check.facts?.rows.toLocaleString()} rows
          {change?.fraction != null
            ? `, ${(change.fraction * 100).toFixed(1)}% changed since the delivery of snapshot #${change.measured_against?.snapshot_number} a person approved`
            : ""}
          .
        </dd>
      </div>
    );
  }
  return (
    <div className="mb-4 rounded-lg border bg-muted/40 p-3 text-xs">
      <p className="mb-1 font-medium">No rule approved this file</p>
      <ul className="list-disc space-y-0.5 pl-4 text-muted-foreground">
        {check.results.flatMap((r) =>
          r.failed.map((f) => (
            <li key={`${r.rule_id}-${f.condition}`}>
              Rule {r.rule_id}: {f.message}
            </li>
          )),
        )}
      </ul>
    </div>
  );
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
  const columns = detail.rendition?.header ?? snapshot.columns;

  if (approval.status !== "pending") {
    return (
      <div className="rounded-xl border bg-card p-5 shadow-xs">
        <div className="mb-4 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-foreground" aria-hidden />
          <h2 className="text-sm font-semibold">Decision</h2>
          <StatusBadge status={approval.status} />
          {approval.auto ? <span className="text-xs text-muted-foreground">automatic</span> : null}
        </div>
        <dl className="space-y-3 text-sm">
          <div>
            <dt className="text-xs text-muted-foreground">By</dt>
            <dd>{approval.auto ? "A rule an admin set" : <DecidedBy approval={approval} />}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">When</dt>
            <dd>
              <DateTime value={approval.decided_at} />
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Comment</dt>
            <dd>
              {approval.comment ? (
                <q>{approval.comment}</q>
              ) : (
                <span className="text-muted-foreground">none</span>
              )}
            </dd>
          </div>
          {approval.auto ? <RuleCheckSummary check={approval.rule_check} /> : null}
          {approval.inherited_from_id ? (
            <div>
              <dt className="text-xs text-muted-foreground">Inherited from</dt>
              <dd>
                <IdChip value={approval.inherited_from_id} />
              </dd>
            </div>
          ) : null}
          <div>
            <dt className="text-xs text-muted-foreground">Delivery</dt>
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
    <div className="relative overflow-hidden rounded-xl border border-foreground/20 bg-card p-5 shadow-md">
      <div className="mb-2 flex items-center gap-2">
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-foreground text-background">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
        </span>
        <h2 className="text-[15px] font-semibold">Your decision</h2>
      </div>
      <RuleCheckSummary check={approval.rule_check} />
      <p className="mb-5 text-sm leading-relaxed text-muted-foreground">
        Approving sends exactly this snapshot (fingerprint{" "}
        <span className="font-mono text-xs text-foreground">{shortFingerprint(snapshot.fingerprint)}</span>)
        to <strong className="font-medium text-foreground">{destination.name}</strong> as “
        {delivery.list_name}”. Nothing else, nothing newer.
      </p>
      {/* On a phone the report stands below the buttons: what leaves and why are read first. */}
      <dl className="mb-5 space-y-3 text-sm lg:hidden">
        <div>
          <dt className="text-xs text-muted-foreground">Columns that leave</dt>
          <dd className="font-mono text-xs">{columns.join(", ")}</dd>
        </div>
        {delivery.rationale ? (
          <div>
            <dt className="text-xs text-muted-foreground">Why, according to the agent</dt>
            <dd>
              <q>{delivery.rationale}</q>
            </dd>
          </div>
        ) : null}
      </dl>
      <div className="space-y-2">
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
      <div className="mt-4 grid grid-cols-2 gap-2">
        <Button
          variant="approve"
          onClick={() => setConfirm("approve")}
          disabled={!canApprove || decide.isPending}
        >
          <Check /> Approve
        </Button>
        <Button
          variant="outline"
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
