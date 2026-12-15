import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { useWorkspaceId } from "@/lib/auth";
import { useDecideDestination } from "@/lib/queries-data";
import type { Destination } from "@/lib/types";
import { Check, X } from "lucide-react";
import * as React from "react";

/**
 * A destination an agent proposed (propose_destination): nothing can be delivered there until an owner or admin
 * activates it. Enabling it is a different switch; this is the decision where data may go.
 */
export function ProposalCard({
  destination: d,
  canManage,
}: { destination: Destination; canManage: boolean }) {
  const ws = useWorkspaceId();
  const { toast } = useToast();
  const decide = useDecideDestination(ws, d.id);
  const [asking, setAsking] = React.useState<"activate" | "decline" | null>(null);
  const declined = d.state === "declined";
  const account = d.agent?.account
    ? ` into ${d.agent.platform === "other" ? "" : `${d.agent.platform} `}${d.agent.account}`
    : "";
  return (
    <Card className="border-dashed border-foreground/35">
      <CardHeader>
        <CardTitle>{declined ? "Declined" : "Proposed by an agent"}</CardTitle>
        <CardDescription>
          {declined
            ? "Nothing can be delivered here."
            : `An agent asks to deliver files${account} itself. Nothing can be delivered here until an owner or admin activates it. Each file still waits for an approval, or a rule you set below.`}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {d.proposal_note ? (
          <p className="rounded-lg bg-muted/60 p-3 text-sm">
            <span className="font-medium">Why, in the agent's words: </span>
            {d.proposal_note}
          </p>
        ) : null}
        {declined ? null : canManage ? (
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setAsking("activate")}>
              <Check /> Activate
            </Button>
            <Button size="sm" variant="outline" onClick={() => setAsking("decline")}>
              <X /> Decline
            </Button>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Only owners and admins can activate a destination.</p>
        )}
      </CardContent>
      <ConfirmDialog
        open={asking !== null}
        onOpenChange={(open) => {
          if (!open) setAsking(null);
        }}
        title={asking === "activate" ? `Activate ${d.name}?` : `Decline ${d.name}?`}
        description={
          asking === "activate"
            ? "It is enabled at once, and agents can ask to deliver here. A token carries a file only when you allowed it to carry deliveries, and each file waits for an approval or a rule."
            : "Nothing can be delivered here, and a declined destination cannot be activated later."
        }
        confirmLabel={asking === "activate" ? "Activate" : "Decline"}
        variant={asking === "decline" ? "destructive" : "default"}
        loading={decide.isPending}
        onConfirm={() =>
          decide.mutate(asking === "activate", {
            onSuccess: (next) => {
              setAsking(null);
              toast({
                title: next.state === "active" ? "Destination activated" : "Destination declined",
                variant: "success",
              });
            },
            onError: (err) =>
              toast({ title: "Could not decide", description: errorMessage(err), variant: "error" }),
          })
        }
      />
    </Card>
  );
}
