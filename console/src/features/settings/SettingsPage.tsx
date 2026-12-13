import { CopyButton } from "@/components/CopyButton";
import { FormField, FormGrid } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { usePublicKey, useUpdateWorkspace, useWorkspace } from "@/lib/queries";
import type { Policy, PolicyKey, Workspace } from "@/lib/types";
import { Info } from "lucide-react";
import * as React from "react";

const POLICY_FIELDS: { key: PolicyKey; label: string; hint: string }[] = [
  {
    key: "default_ttl_days",
    label: "Default TTL (days)",
    hint: "How long a snapshot's data is kept when the agent gives no TTL.",
  },
  { key: "max_ttl_days", label: "Maximum TTL (days)", hint: "Agents cannot ask for a longer retention." },
  {
    key: "k_anonymity",
    label: "k-anonymity threshold",
    hint: "Distributions with groups smaller than this are suppressed in reports.",
  },
  {
    key: "audit_retention_days",
    label: "Audit retention (days)",
    hint: "Audit events older than this may be pruned.",
  },
  {
    key: "rate_limit_previews_per_hour",
    label: "Previews per hour",
    hint: "Rate limit per token for preview_query.",
  },
  {
    key: "rate_limit_snapshots_per_hour",
    label: "Snapshots per hour",
    hint: "Rate limit per token for create_snapshot.",
  },
  {
    key: "rate_limit_deliveries_per_hour",
    label: "Delivery requests per hour",
    hint: "Rate limit per token for deliver_snapshot, list deliveries included.",
  },
  {
    key: "rate_limit_proposals_per_hour",
    label: "Proposals per hour",
    hint: "Rate limit per token for proposing destinations and segments together.",
  },
  {
    key: "default_max_rows",
    label: "Default max rows",
    hint: "Row cap for sources that do not set their own.",
  },
];

export function SettingsPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const workspace = useWorkspace(ws);
  const publicKey = usePublicKey(ws);

  return (
    <div className="space-y-8">
      <PageHeader
        title="General"
        description="Workspace name, policy limits, and the key consumers use to verify manifests."
      />

      <QueryState query={workspace}>
        {(data) => <WorkspaceForm workspace={data} canManage={canManage} />}
      </QueryState>

      <Card>
        <CardHeader>
          <CardTitle>Signing public key</CardTitle>
          <CardDescription>
            Every manifest is signed with this workspace's Ed25519 key. Consumers pin the public key to verify
            that a delivered list is exactly the sealed snapshot.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <QueryState query={publicKey} rows={1}>
            {(key) => (
              <div className="flex flex-wrap items-center gap-2">
                <code className="break-all rounded-lg border bg-muted/60 px-2.5 py-1.5 font-mono text-xs">
                  {key.public_key}
                </code>
                <span className="text-xs text-muted-foreground">{key.algorithm}</span>
                <CopyButton value={key.public_key} label="Copy public key" />
              </div>
            )}
          </QueryState>
        </CardContent>
      </Card>

      <Card className="border-dashed bg-muted/30 shadow-none">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Info className="h-4 w-4 text-muted-foreground" /> How it works
          </CardTitle>
        </CardHeader>
        <CardContent className="text-sm leading-relaxed text-muted-foreground">
          <ol className="list-decimal space-y-2 pl-5 marker:text-subtle-foreground">
            <li>
              An agent connects through MCP with an agent token and reads the published catalog of a source.
            </li>
            <li>
              It previews a SQL question, then asks for a snapshot. Padhoc runs it read-only and freezes the
              result as Parquet plus a signed manifest with a fingerprint.
            </li>
            <li>
              The agent requests delivery of that exact snapshot to one destination. Unless a rule
              auto-approves it, a human reviews the report here and approves or rejects.
            </li>
            <li>
              Padhoc delivers (Brevo, Resend, S3) or lets a consumer pull via a grant. Every step is
              audit-logged; deletion requests remove keys from sealed data.
            </li>
          </ol>
        </CardContent>
      </Card>
    </div>
  );
}

function WorkspaceForm({ workspace, canManage }: { workspace: Workspace; canManage: boolean }) {
  const ws = useWorkspaceId();
  const update = useUpdateWorkspace(ws);
  const { toast } = useToast();
  const [name, setName] = React.useState(workspace.name);
  const [values, setValues] = React.useState<Record<PolicyKey, string>>(() => toStrings(workspace.policy));

  React.useEffect(() => {
    setName(workspace.name);
    setValues(toStrings(workspace.policy));
  }, [workspace]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const settings: Partial<Record<PolicyKey, number | null>> = {};
    for (const field of POLICY_FIELDS) {
      const raw = values[field.key].trim();
      const num = raw === "" ? null : Number(raw);
      if (num !== null && (!Number.isInteger(num) || num <= 0)) {
        toast({ title: `${field.label} must be a positive whole number`, variant: "error" });
        return;
      }
      if (num !== workspace.policy[field.key]) settings[field.key] = num;
    }
    const body: { name?: string; settings?: typeof settings } = {};
    if (name.trim() && name.trim() !== workspace.name) body.name = name.trim();
    if (Object.keys(settings).length) body.settings = settings;
    if (!body.name && !body.settings) {
      toast({ title: "Nothing changed" });
      return;
    }
    update.mutate(body, {
      onSuccess: () => toast({ title: "Settings saved", variant: "success" }),
      onError: (err) => toast({ title: "Could not save", description: errorMessage(err), variant: "error" }),
    });
  };

  return (
    <form onSubmit={submit}>
      <Card>
        <CardHeader>
          <CardTitle>Workspace</CardTitle>
          <CardDescription>
            Slug <code className="font-mono">{workspace.slug}</code> · id{" "}
            <code className="font-mono">{workspace.id}</code>
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          <FormField id="ws-name" label="Name" className="max-w-md">
            <Input
              id="ws-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={!canManage}
            />
          </FormField>
          <div>
            <h3 className="mb-4 text-sm font-semibold text-foreground">Policy</h3>
            <FormGrid className="lg:grid-cols-3">
              {POLICY_FIELDS.map((field) => (
                <FormField
                  key={field.key}
                  id={`policy-${field.key}`}
                  label={field.label}
                  hint={
                    workspace.settings[field.key] !== undefined
                      ? field.hint
                      : `${field.hint} Server default: ${formatNumber(workspace.policy[field.key])}.`
                  }
                >
                  <Input
                    id={`policy-${field.key}`}
                    type="number"
                    min={1}
                    step={1}
                    inputMode="numeric"
                    value={values[field.key]}
                    onChange={(e) => setValues((v) => ({ ...v, [field.key]: e.target.value }))}
                    disabled={!canManage}
                  />
                </FormField>
              ))}
            </FormGrid>
          </div>
          {canManage ? (
            <div className="flex justify-end border-t pt-5">
              <Button type="submit" loading={update.isPending}>
                Save settings
              </Button>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Only owners and admins can change settings.</p>
          )}
        </CardContent>
      </Card>
    </form>
  );
}

function toStrings(policy: Policy): Record<PolicyKey, string> {
  return {
    default_ttl_days: String(policy.default_ttl_days),
    max_ttl_days: String(policy.max_ttl_days),
    k_anonymity: String(policy.k_anonymity),
    audit_retention_days: String(policy.audit_retention_days),
    rate_limit_previews_per_hour: String(policy.rate_limit_previews_per_hour),
    rate_limit_snapshots_per_hour: String(policy.rate_limit_snapshots_per_hour),
    rate_limit_deliveries_per_hour: String(policy.rate_limit_deliveries_per_hour),
    rate_limit_proposals_per_hour: String(policy.rate_limit_proposals_per_hour),
    default_max_rows: String(policy.default_max_rows),
  };
}
