import { Mono } from "@/components/Fingerprint";
import { SectionTitle } from "@/components/PageHeader";
import { RelativeTime } from "@/components/RelativeTime";
import { SqlBlock } from "@/components/SqlBlock";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { useDecideSegmentProposal, useSegmentProposals } from "@/lib/queries-data";

/**
 * Segments agents proposed for this template (ADR 0013). Accepting adds one to a catalog draft;
 * agents can use it only after that draft is published.
 */
export function SegmentProposals({
  ws,
  templateId,
  canManage,
  onAccepted,
}: {
  ws: string;
  templateId: string;
  canManage: boolean;
  onAccepted: (catalogVersionId: string) => void;
}) {
  const proposals = useSegmentProposals(ws, templateId);
  const decide = useDecideSegmentProposal(ws, templateId);
  const { toast } = useToast();
  const pending = (proposals.data ?? []).filter((p) => p.status === "proposed");
  if (!pending.length) return null;

  return (
    <section className="mb-8">
      <SectionTitle>Segments agents proposed</SectionTitle>
      <div className="space-y-3">
        {pending.map((proposal) => (
          <div key={proposal.id} className="rounded-xl border bg-card p-5 shadow-xs">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="font-medium">
                  {proposal.name} <Mono className="ml-1 text-xs text-muted-foreground">{proposal.slug}</Mono>
                </div>
                <div className="mt-0.5 text-xs text-muted-foreground">
                  On {proposal.datasets.join(", ")} · proposed <RelativeTime value={proposal.created_at} />
                </div>
                {proposal.description ? <p className="mt-2 text-sm">{proposal.description}</p> : null}
                {proposal.note ? (
                  <p className="mt-1 text-sm text-muted-foreground">Agent’s note: {proposal.note}</p>
                ) : null}
              </div>
              {canManage ? (
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={decide.isPending}
                    onClick={() =>
                      decide.mutate(
                        { id: proposal.id, accept: false },
                        {
                          onSuccess: () => toast({ title: "Proposal declined" }),
                          onError: (err) =>
                            toast({
                              title: "Could not decline",
                              description: errorMessage(err),
                              variant: "error",
                            }),
                        },
                      )
                    }
                  >
                    Decline
                  </Button>
                  <Button
                    size="sm"
                    disabled={decide.isPending}
                    onClick={() =>
                      decide.mutate(
                        { id: proposal.id, accept: true },
                        {
                          onSuccess: (accepted) => {
                            toast({
                              title: "Added to a draft",
                              description: "Publish the draft to let agents use the segment.",
                              variant: "success",
                            });
                            if (accepted.catalog_version_id) onAccepted(accepted.catalog_version_id);
                          },
                          onError: (err) =>
                            toast({
                              title: "Could not accept",
                              description: errorMessage(err),
                              variant: "error",
                            }),
                        },
                      )
                    }
                  >
                    Add to draft
                  </Button>
                </div>
              ) : null}
            </div>
            <SqlBlock sql={proposal.definition} label="Condition, as the agent wrote it" className="mt-3" />
          </div>
        ))}
      </div>
    </section>
  );
}
