import { FormField, FormGrid } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import {
  AutoApproveEditor,
  type AutoApproveRow,
  rowsToRules,
} from "@/features/destinations/AutoApproveEditor";
import {
  DestinationConfigFields,
  DestinationCredentialFields,
  emptyConfig,
  hasCredentialFields,
  valuesToConfig,
  valuesToCredentials,
} from "@/features/destinations/DestinationConfigForm";
import { DESTINATION_TYPE_LABELS } from "@/features/destinations/DestinationsPage";
import { MappingEditor, type MappingRow, rowsToMapping } from "@/features/destinations/MappingEditor";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { usePurposes } from "@/lib/queries";
import { useCreateDestination } from "@/lib/queries-data";
import { type DestinationType, KEY_TYPES, type KeyType } from "@/lib/types";
import { slugify } from "@/lib/utils";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

const TYPES: DestinationType[] = ["brevo", "resend", "s3", "pull", "feed", "agent"];

export function DestinationNewPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const navigate = useNavigate();
  const purposes = usePurposes(ws);
  const create = useCreateDestination(ws);
  const { toast } = useToast();
  const [type, setType] = React.useState<DestinationType>("brevo");
  const [name, setName] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [keyTypes, setKeyTypes] = React.useState<KeyType[]>(["email"]);
  const [config, setConfig] = React.useState(emptyConfig);
  const [mapping, setMapping] = React.useState<MappingRow[]>([]);
  const [rules, setRules] = React.useState<AutoApproveRow[]>([]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        name: name.trim(),
        slug: slug.trim() || null,
        type,
        config: valuesToConfig(type, config),
        credentials: valuesToCredentials(type, config),
        accepted_key_types: keyTypes,
        attribute_mapping: type === "brevo" || type === "resend" ? rowsToMapping(mapping) : null,
        auto_approve: rowsToRules(rules),
      },
      {
        onSuccess: (d) => {
          toast({ title: "Destination added", variant: "success" });
          navigate(`/w/${ws}/destinations/${d.id}`, { state: { feedAddress: d.feed_address ?? null } });
        },
      },
    );
  };

  if (!canManage) {
    return (
      <div>
        <PageHeader
          crumbs={[{ label: "Destinations", to: `/w/${ws}/destinations` }, { label: "New" }]}
          title="Add destination"
        />
        <p className="text-sm text-muted-foreground">Only owners and admins can add destinations.</p>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="max-w-4xl space-y-6">
      <PageHeader
        crumbs={[{ label: "Destinations", to: `/w/${ws}/destinations` }, { label: "New" }]}
        title="Add destination"
        description="Credentials are stored encrypted and never shown again. You can rotate them later."
      />

      <Card>
        <CardHeader>
          <CardTitle>Identity</CardTitle>
        </CardHeader>
        <CardContent>
          <FormGrid className="sm:grid-cols-3">
            <FormField id="dn-type" label="Type" required>
              <Select value={type} onValueChange={(v) => setType(v as DestinationType)}>
                <SelectTrigger id="dn-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TYPES.map((t) => (
                    <SelectItem key={t} value={t}>
                      {DESTINATION_TYPE_LABELS[t]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField id="dn-name" label="Name" required>
              <Input
                id="dn-name"
                required
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setSlug(slugify(e.target.value));
                }}
              />
            </FormField>
            <FormField id="dn-slug" label="Slug" hint="Agents refer to the destination by slug or id.">
              <Input
                id="dn-slug"
                className="font-mono"
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
              />
            </FormField>
          </FormGrid>
          <fieldset className="mt-4">
            <legend className="mb-1.5 text-sm font-medium">Accepted key types</legend>
            <div className="flex gap-4">
              {KEY_TYPES.map((k) => (
                <label key={k} className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={keyTypes.includes(k)}
                    onCheckedChange={(v) =>
                      setKeyTypes((prev) => (v ? [...prev, k] : prev.filter((x) => x !== k)))
                    }
                  />
                  {k}
                </label>
              ))}
            </div>
          </fieldset>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{DESTINATION_TYPE_LABELS[type]} configuration</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <DestinationConfigFields type={type} values={config} onChange={setConfig} mode="create" />
          {hasCredentialFields(type) ? (
            <div className="border-t pt-4">
              <h3 className="mb-3 text-sm font-semibold text-foreground">Credentials</h3>
              <DestinationCredentialFields type={type} values={config} onChange={setConfig} mode="create" />
            </div>
          ) : null}
        </CardContent>
      </Card>

      {type === "brevo" || type === "resend" ? (
        <Card>
          <CardHeader>
            <CardTitle>Attribute mapping</CardTitle>
            <CardDescription>
              {type === "brevo"
                ? "Snapshot column → Brevo attribute name (e.g. first_name → FIRSTNAME)."
                : "Snapshot column → Resend field (first_name or last_name)."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <MappingEditor
              rows={mapping}
              onChange={setMapping}
              attributePlaceholder={type === "brevo" ? "FIRSTNAME" : "first_name"}
              suggestions={type === "resend" ? ["first_name", "last_name"] : undefined}
            />
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Auto-approve rules</CardTitle>
          <CardDescription>
            Deliveries that match a rule skip human approval. Use sparingly, e.g. small analysis exports.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <AutoApproveEditor rows={rules} onChange={setRules} purposes={purposes.data ?? []} />
        </CardContent>
      </Card>

      {create.error ? <ErrorState error={create.error} title="Could not add destination" /> : null}
      <div className="flex items-center justify-end gap-2">
        <Button asChild variant="outline">
          <Link to={`/w/${ws}/destinations`}>Cancel</Link>
        </Button>
        <Button type="submit" loading={create.isPending}>
          Add destination
        </Button>
      </div>
    </form>
  );
}
