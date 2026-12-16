import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { Mono } from "@/components/Fingerprint";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { CreateTokenDialog } from "@/features/tokens/CreateTokenDialog";
import { McpSetupPanel } from "@/features/tokens/McpSetupPanel";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useRevokeToken, useTokens } from "@/lib/queries";
import { useDestinations, useSources } from "@/lib/queries-data";
import type { ApiToken } from "@/lib/types";
import { Ban, KeyRound, Plus } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

function tokenStatus(t: ApiToken): string {
  if (t.revoked_at) return "revoked";
  if (t.expires_at && new Date(t.expires_at).getTime() < Date.now()) return "expired";
  return "active";
}

export function TokensPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const tokens = useTokens(ws, canManage);
  const sources = useSources(ws);
  const destinations = useDestinations(ws);
  const revoke = useRevokeToken(ws);
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [toRevoke, setToRevoke] = React.useState<ApiToken | null>(null);

  const sourceName = (id: string) => sources.data?.find((s) => s.id === id)?.name ?? id.slice(0, 8);
  const destinationName = (id: string) => destinations.data?.find((d) => d.id === id)?.name ?? id.slice(0, 8);

  if (!canManage) {
    return (
      <div>
        <PageHeader title="Tokens" />
        <EmptyState icon={KeyRound} title="Only owners and admins manage tokens" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Tokens"
        description="Agent tokens connect over MCP, service tokens pull approved snapshots, approval keys pass on decisions made in your own app, admin tokens script the API. Secrets are shown once."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus /> Create token
          </Button>
        }
      />

      <QueryState query={tokens}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={KeyRound}
              title="No tokens yet"
              description="Create an agent token and paste the MCP snippet below into your agent's configuration."
            />
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Kind</th>
                    <th>Prefix</th>
                    <th>Scopes</th>
                    <th>Last used</th>
                    <th>Expires</th>
                    <th>Status</th>
                    <th className="w-24" />
                  </tr>
                </thead>
                <tbody>
                  {items.map((t) => {
                    const status = tokenStatus(t);
                    const scopeSources = t.scopes.source_ids ?? [];
                    const scopePurposes = t.scopes.purposes ?? [];
                    const scopeDestinations = t.scopes.destination_ids ?? [];
                    return (
                      <tr key={t.id} className={status !== "active" ? "text-muted-foreground" : undefined}>
                        <td className="font-medium">{t.name}</td>
                        <td>
                          <Badge
                            variant={
                              t.kind === "agent" ? "outline" : t.kind === "service" ? "secondary" : "neutral"
                            }
                          >
                            {t.kind}
                          </Badge>
                        </td>
                        <td>
                          <Mono>{t.prefix}…</Mono>
                        </td>
                        <td className="text-xs">
                          {t.kind === "service" && t.destination_id ? (
                            <span>
                              destination{" "}
                              <Link to={`/w/${ws}/destinations/${t.destination_id}`} className="link">
                                {destinationName(t.destination_id)}
                              </Link>
                            </span>
                          ) : scopeSources.length || scopePurposes.length ? (
                            <span>
                              {scopeSources.length
                                ? `sources: ${scopeSources.map(sourceName).join(", ")}`
                                : null}
                              {scopeSources.length && scopePurposes.length ? " · " : null}
                              {scopePurposes.length ? `purposes: ${scopePurposes.join(", ")}` : null}
                            </span>
                          ) : (
                            <span className="text-muted-foreground">
                              {scopeDestinations.length || t.scopes.carry_deliveries
                                ? "every source and purpose"
                                : "unrestricted"}
                            </span>
                          )}
                          {scopeDestinations.length ? (
                            <div>
                              {t.kind === "approval" ? "decides for: " : "delivers to: "}
                              {scopeDestinations.map(destinationName).join(", ")}
                            </div>
                          ) : null}
                          {t.kind === "approval" && t.scopes.max_delivery_rows ? (
                            <div>approves ≤ {t.scopes.max_delivery_rows.toLocaleString()} rows</div>
                          ) : null}
                          {t.scopes.carry_deliveries ? (
                            <div className="mt-1">
                              <Badge variant="outline">carries approved files</Badge>
                              {t.scopes.max_delivery_rows ? (
                                <span className="ml-1">
                                  ≤ {t.scopes.max_delivery_rows.toLocaleString()} rows
                                </span>
                              ) : null}
                            </div>
                          ) : null}
                        </td>
                        <td>
                          <RelativeTime value={t.last_used_at} />
                        </td>
                        <td>
                          {t.expires_at ? (
                            <RelativeTime value={t.expires_at} />
                          ) : (
                            <span className="text-muted-foreground">never</span>
                          )}
                        </td>
                        <td>
                          <StatusBadge status={status} />
                        </td>
                        <td className="text-right">
                          {status === "active" ? (
                            <Button variant="ghost" size="sm" onClick={() => setToRevoke(t)}>
                              <Ban /> Revoke
                            </Button>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryState>

      <McpSetupPanel />

      <CreateTokenDialog open={open} onOpenChange={setOpen} />

      <ConfirmDialog
        open={toRevoke !== null}
        onOpenChange={(o) => !o && setToRevoke(null)}
        title={`Revoke “${toRevoke?.name}”?`}
        description="Every request with this token is refused from now on. This cannot be undone; create a new token instead."
        confirmLabel="Revoke"
        variant="destructive"
        loading={revoke.isPending}
        onConfirm={() =>
          toRevoke &&
          revoke.mutate(toRevoke.id, {
            onSuccess: () => {
              toast({ title: "Token revoked", variant: "success" });
              setToRevoke(null);
            },
            onError: (err) =>
              toast({ title: "Could not revoke", description: errorMessage(err), variant: "error" }),
          })
        }
      />
    </div>
  );
}
