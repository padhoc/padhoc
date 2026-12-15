import { ConfirmDialog } from "@/components/ConfirmDialog";
import { IdChip, Mono } from "@/components/Fingerprint";
import { FormField } from "@/components/FormField";
import { JsonDisclosure } from "@/components/JsonView";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { AutoApproveEditor, rowsToRules, rulesToRows } from "@/features/destinations/AutoApproveEditor";
import {
  DestinationConfigFields,
  DestinationCredentialFields,
  configToValues,
  emptyConfig,
  hasCredentialFields,
  valuesToConfig,
  valuesToCredentials,
} from "@/features/destinations/DestinationConfigForm";
import { DESTINATION_TYPE_LABELS } from "@/features/destinations/DestinationsPage";
import { MappingEditor, mappingToRows, rowsToMapping } from "@/features/destinations/MappingEditor";
import { ProposalCard } from "@/features/destinations/ProposalCard";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { usePurposes } from "@/lib/queries";
import { useDestination, useRotateFeedSecret, useUpdateDestination } from "@/lib/queries-data";
import { type Destination, KEY_TYPES, type KeyType } from "@/lib/types";
import { KeyRound, Power } from "lucide-react";
import * as React from "react";
import { useLocation, useParams } from "react-router-dom";

export function DestinationDetailPage() {
  const ws = useWorkspaceId();
  const { destinationId = "" } = useParams();
  const query = useDestination(ws, destinationId);
  return <QueryState query={query}>{(d) => <DestinationDetail destination={d} />}</QueryState>;
}

function DestinationDetail({ destination: d }: { destination: Destination }) {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const { toast } = useToast();
  const purposes = usePurposes(ws);
  const update = useUpdateDestination(ws, d.id);

  const [name, setName] = React.useState(d.name);
  const [keyTypes, setKeyTypes] = React.useState<KeyType[]>(d.accepted_key_types);
  const [config, setConfig] = React.useState(() => configToValues(d.type, d.config));
  const [mapping, setMapping] = React.useState(() => mappingToRows(d.attribute_mapping ?? {}));
  const [rules, setRules] = React.useState(() => rulesToRows(d.auto_approve ?? []));
  const [creds, setCreds] = React.useState(emptyConfig);
  const [confirmToggle, setConfirmToggle] = React.useState(false);

  React.useEffect(() => {
    setName(d.name);
    setKeyTypes(d.accepted_key_types);
    setConfig(configToValues(d.type, d.config));
    setMapping(mappingToRows(d.attribute_mapping ?? {}));
    setRules(rulesToRows(d.auto_approve ?? []));
  }, [d]);

  const notify = {
    onSuccess: () => toast({ title: "Destination saved", variant: "success" as const }),
    onError: (err: unknown) =>
      toast({ title: "Could not save", description: errorMessage(err), variant: "error" as const }),
  };

  const saveGeneral = (event: React.FormEvent) => {
    event.preventDefault();
    update.mutate(
      { name: name.trim(), accepted_key_types: keyTypes, config: valuesToConfig(d.type, config) },
      notify,
    );
  };
  const saveMapping = (event: React.FormEvent) => {
    event.preventDefault();
    update.mutate({ attribute_mapping: rowsToMapping(mapping) }, notify);
  };
  const saveRules = (event: React.FormEvent) => {
    event.preventDefault();
    update.mutate({ auto_approve: rowsToRules(rules) }, notify);
  };
  const rotate = (event: React.FormEvent) => {
    event.preventDefault();
    const credentials = valuesToCredentials(d.type, creds);
    if (!credentials) {
      toast({ title: "Enter the new credentials first", variant: "error" });
      return;
    }
    update.mutate(
      { credentials },
      {
        onSuccess: () => {
          toast({ title: "Credentials rotated", variant: "success" });
          setCreds(emptyConfig());
        },
        onError: notify.onError,
      },
    );
  };
  const toggle = () =>
    update.mutate(
      { enabled: !d.enabled },
      {
        onSuccess: (next) => {
          toast({ title: next.enabled ? "Destination enabled" : "Destination disabled", variant: "success" });
          setConfirmToggle(false);
        },
        onError: notify.onError,
      },
    );

  const ro = !canManage;

  return (
    <div className="max-w-4xl space-y-6">
      <PageHeader
        crumbs={[{ label: "Destinations", to: `/w/${ws}/destinations` }, { label: d.name }]}
        title={
          <span className="inline-flex items-center gap-3">
            {d.name} <Badge variant="neutral">{DESTINATION_TYPE_LABELS[d.type] ?? d.type}</Badge>{" "}
            {d.state === "proposed" || d.state === "declined" ? (
              <Badge variant={d.state === "proposed" ? "attention" : "neutral"}>{d.state}</Badge>
            ) : (
              <StatusBadge status={d.enabled ? "enabled" : "disabled"} />
            )}
          </span>
        }
        description={
          <>
            <Mono>{d.slug}</Mono> · id <IdChip value={d.id} chars={36} />
            {d.requires_approval ? " · requires approval" : " · auto-approval possible"}
          </>
        }
        actions={
          // A proposal is decided by Activate or Decline below; enabling it alone delivers nothing.
          canManage && (d.state ?? "active") === "active" ? (
            <Button
              variant={d.enabled ? "outline" : "default"}
              size="sm"
              onClick={() => setConfirmToggle(true)}
            >
              <Power /> {d.enabled ? "Disable" : "Enable"}
            </Button>
          ) : null
        }
      />

      {d.state === "proposed" || d.state === "declined" ? (
        <ProposalCard destination={d} canManage={canManage} />
      ) : null}
      {d.type === "feed" ? <FeedAddressCard destination={d} canManage={canManage} /> : null}

      <form onSubmit={saveGeneral}>
        <Card>
          <CardHeader>
            <CardTitle>General & configuration</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <FormField id="dd-name" label="Name" className="max-w-md">
              <Input id="dd-name" value={name} onChange={(e) => setName(e.target.value)} disabled={ro} />
            </FormField>
            <fieldset>
              <legend className="mb-1.5 text-sm font-medium">Accepted key types</legend>
              <div className="flex gap-4">
                {KEY_TYPES.map((k) => (
                  <label key={k} className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={keyTypes.includes(k)}
                      disabled={ro}
                      onCheckedChange={(v) =>
                        setKeyTypes((prev) => (v ? [...prev, k] : prev.filter((x) => x !== k)))
                      }
                    />
                    {k}
                  </label>
                ))}
              </div>
            </fieldset>
            <DestinationConfigFields type={d.type} values={config} onChange={setConfig} mode="edit" />
            {canManage ? (
              <div className="flex justify-end">
                <Button type="submit" loading={update.isPending}>
                  Save
                </Button>
              </div>
            ) : null}
            <JsonDisclosure value={d.config} label="Raw config" />
          </CardContent>
        </Card>
      </form>

      {hasCredentialFields(d.type) ? (
        <form onSubmit={rotate}>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-4 w-4" /> Credentials
              </CardTitle>
              <CardDescription>
                {d.has_credentials
                  ? "Credentials are stored encrypted. Enter new values to rotate them."
                  : "No credentials stored yet; deliveries will fail until you add them."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <DestinationCredentialFields type={d.type} values={creds} onChange={setCreds} mode="edit" />
              {canManage ? (
                <div className="flex justify-end">
                  <Button type="submit" variant="outline" loading={update.isPending}>
                    Rotate credentials
                  </Button>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </form>
      ) : null}

      {d.type === "brevo" || d.type === "resend" ? (
        <form onSubmit={saveMapping}>
          <Card>
            <CardHeader>
              <CardTitle>Attribute mapping</CardTitle>
              <CardDescription>
                {d.type === "brevo"
                  ? "Snapshot column → Brevo attribute name."
                  : "Snapshot column → Resend field (first_name, last_name)."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <MappingEditor
                rows={mapping}
                onChange={setMapping}
                disabled={ro}
                attributePlaceholder={d.type === "brevo" ? "FIRSTNAME" : "first_name"}
                suggestions={d.type === "resend" ? ["first_name", "last_name"] : undefined}
              />
              {canManage ? (
                <div className="flex justify-end">
                  <Button type="submit" loading={update.isPending}>
                    Save mapping
                  </Button>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </form>
      ) : null}

      <form onSubmit={saveRules}>
        <Card>
          <CardHeader>
            <CardTitle>Auto-approve rules</CardTitle>
            <CardDescription>
              Deliveries matching a rule (purpose and at most this many rows) are approved by policy without a
              human.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <AutoApproveEditor
              rows={rules}
              onChange={setRules}
              purposes={purposes.data ?? []}
              disabled={ro}
            />
            {canManage ? (
              <div className="flex justify-end">
                <Button type="submit" loading={update.isPending}>
                  Save rules
                </Button>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </form>

      <ConfirmDialog
        open={confirmToggle}
        onOpenChange={setConfirmToggle}
        title={d.enabled ? "Disable this destination?" : "Enable this destination?"}
        description={
          d.enabled
            ? "New deliveries to it are refused. Pending approvals stay pending."
            : "Agents can request deliveries to it again."
        }
        confirmLabel={d.enabled ? "Disable" : "Enable"}
        variant={d.enabled ? "destructive" : "default"}
        loading={update.isPending}
        onConfirm={toggle}
      />
    </div>
  );
}

/** A feed's address carries a secret that is shown once, when it is issued. */
function FeedAddressCard({ destination: d, canManage }: { destination: Destination; canManage: boolean }) {
  const ws = useWorkspaceId();
  const { toast } = useToast();
  const location = useLocation();
  const rotate = useRotateFeedSecret(ws, d.id);
  const [confirm, setConfirm] = React.useState(false);
  const issued = (location.state as { feedAddress?: string | null } | null)?.feedAddress ?? null;
  const address = rotate.data?.feed_address ?? issued;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Feed address</CardTitle>
        <CardDescription>
          A platform fetches the latest approved file of a list at{" "}
          <Mono>&lt;address&gt;/&lt;list-name&gt;.csv</Mono>. Each fetch is in the audit log. The address
          contains a secret: whoever has it can fetch what you approved.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {address ? (
          <div className="space-y-1">
            <p className="text-xs font-medium">Copy it now; it is not shown again.</p>
            <Input
              readOnly
              value={address}
              className="font-mono text-xs"
              onFocus={(e) => e.target.select()}
            />
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            The address was shown when it was issued. Issue a new one if you lost it; the old one stops
            working.
          </p>
        )}
        {canManage ? (
          <Button variant="outline" size="sm" onClick={() => setConfirm(true)} disabled={rotate.isPending}>
            <KeyRound /> New address
          </Button>
        ) : null}
      </CardContent>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Issue a new feed address?"
        description="Platforms using the current address stop receiving files until you give them the new one."
        confirmLabel="Issue new address"
        loading={rotate.isPending}
        onConfirm={() =>
          rotate.mutate(undefined, {
            onSuccess: () => setConfirm(false),
            onError: (err) =>
              toast({
                title: "Could not issue an address",
                description: errorMessage(err),
                variant: "error",
              }),
          })
        }
      />
    </Card>
  );
}
