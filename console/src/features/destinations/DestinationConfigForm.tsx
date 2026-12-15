import { FormField, FormGrid } from "@/components/FormField";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { AgentDestinationFields } from "@/features/destinations/AgentDestinationFields";
import type { DestinationType } from "@/lib/types";

/** All type-specific config and credential fields as strings; converted on submit. */
export interface ConfigValues {
  // brevo
  folder_id: string;
  list_id: string;
  update_existing_contacts: boolean;
  brevo_api_base: string;
  // resend
  audience_id: string;
  resend_api_base: string;
  // s3
  bucket: string;
  endpoint: string;
  region: string;
  prefix: string;
  path_style: boolean;
  format: "parquet" | "csv";
  // pull, feed
  description: string;
  // agent
  platform: string;
  account: string;
  recipe: string;
  notes: string;
  // credentials
  api_key: string;
  access_key: string;
  secret_key: string;
}

export function emptyConfig(): ConfigValues {
  return {
    folder_id: "",
    list_id: "",
    update_existing_contacts: true,
    brevo_api_base: "https://api.brevo.com/v3",
    audience_id: "",
    resend_api_base: "https://api.resend.com",
    bucket: "",
    endpoint: "",
    region: "",
    prefix: "",
    path_style: false,
    format: "parquet",
    description: "",
    platform: "other",
    account: "",
    recipe: "",
    notes: "",
    api_key: "",
    access_key: "",
    secret_key: "",
  };
}

export function configToValues(type: DestinationType, config: Record<string, unknown>): ConfigValues {
  const v = emptyConfig();
  const str = (key: string) => (config[key] === null || config[key] === undefined ? "" : String(config[key]));
  if (type === "brevo") {
    v.folder_id = str("folder_id");
    v.list_id = str("list_id");
    v.update_existing_contacts = config.update_existing_contacts !== false;
    v.brevo_api_base = str("api_base") || v.brevo_api_base;
  } else if (type === "resend") {
    v.audience_id = str("audience_id");
    v.resend_api_base = str("api_base") || v.resend_api_base;
  } else if (type === "s3") {
    v.bucket = str("bucket");
    v.endpoint = str("endpoint");
    v.region = str("region");
    v.prefix = str("prefix");
    v.path_style = config.path_style === true;
    v.format = config.format === "csv" ? "csv" : "parquet";
  } else if (type === "pull" || type === "feed") {
    v.description = str("description");
  } else if (type === "agent") {
    v.platform = str("platform") || "other";
    v.account = str("account");
    v.recipe = str("recipe");
    v.notes = str("notes");
  }
  return v;
}

function intOrNull(value: string): number | null {
  const t = value.trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? Math.trunc(n) : null;
}

export function valuesToConfig(type: DestinationType, v: ConfigValues): Record<string, unknown> {
  switch (type) {
    case "brevo":
      return {
        folder_id: intOrNull(v.folder_id),
        list_id: intOrNull(v.list_id),
        update_existing_contacts: v.update_existing_contacts,
        api_base: v.brevo_api_base.trim() || "https://api.brevo.com/v3",
      };
    case "resend":
      return {
        audience_id: v.audience_id.trim(),
        api_base: v.resend_api_base.trim() || "https://api.resend.com",
      };
    case "s3":
      return {
        bucket: v.bucket.trim(),
        endpoint: v.endpoint.trim() || null,
        region: v.region.trim() || null,
        prefix: v.prefix.trim(),
        path_style: v.path_style,
        format: v.format,
      };
    case "pull":
    case "feed":
      return { description: v.description.trim() };
    case "agent":
      return {
        platform: v.platform,
        account: v.account.trim(),
        recipe: v.recipe || null,
        notes: v.notes.trim(),
      };
  }
}

/** Credentials for the type, or null when none were entered (keep existing). */
export function valuesToCredentials(type: DestinationType, v: ConfigValues): Record<string, string> | null {
  if (type === "brevo" || type === "resend") return v.api_key ? { api_key: v.api_key } : null;
  if (type === "s3")
    return v.access_key || v.secret_key ? { access_key: v.access_key, secret_key: v.secret_key } : null;
  return null;
}

/** An agent's credentials for its platform live in its own runtime, never in Padhoc (ADR 0009). */
export function hasCredentialFields(type: DestinationType): boolean {
  return type !== "pull" && type !== "feed" && type !== "agent";
}

export function DestinationConfigFields({
  type,
  values,
  onChange,
  mode,
}: {
  type: DestinationType;
  values: ConfigValues;
  onChange: (next: ConfigValues) => void;
  mode: "create" | "edit";
}) {
  const set = <K extends keyof ConfigValues>(key: K, value: ConfigValues[K]) =>
    onChange({ ...values, [key]: value });

  if (type === "brevo") {
    return (
      <FormGrid>
        <FormField
          id="d-list"
          label="List id"
          hint="Existing Brevo list to add contacts to; empty creates a new list per delivery."
        >
          <Input
            id="d-list"
            type="number"
            value={values.list_id}
            onChange={(e) => set("list_id", e.target.value)}
          />
        </FormField>
        <FormField id="d-folder" label="Folder id" hint="Folder for lists Padhoc creates.">
          <Input
            id="d-folder"
            type="number"
            value={values.folder_id}
            onChange={(e) => set("folder_id", e.target.value)}
          />
        </FormField>
        <FormField id="d-base" label="API base">
          <Input
            id="d-base"
            className="font-mono text-xs"
            value={values.brevo_api_base}
            onChange={(e) => set("brevo_api_base", e.target.value)}
          />
        </FormField>
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <Checkbox
            checked={values.update_existing_contacts}
            onCheckedChange={(v) => set("update_existing_contacts", v === true)}
          />
          Update existing contacts
        </label>
      </FormGrid>
    );
  }
  if (type === "resend") {
    return (
      <FormGrid>
        <FormField id="d-audience" label="Audience id" required>
          <Input
            id="d-audience"
            required
            className="font-mono text-xs"
            value={values.audience_id}
            onChange={(e) => set("audience_id", e.target.value)}
          />
        </FormField>
        <FormField id="d-rbase" label="API base">
          <Input
            id="d-rbase"
            className="font-mono text-xs"
            value={values.resend_api_base}
            onChange={(e) => set("resend_api_base", e.target.value)}
          />
        </FormField>
      </FormGrid>
    );
  }
  if (type === "s3") {
    return (
      <FormGrid>
        <FormField id="d-bucket" label="Bucket" required>
          <Input
            id="d-bucket"
            required
            className="font-mono text-xs"
            value={values.bucket}
            onChange={(e) => set("bucket", e.target.value)}
          />
        </FormField>
        <FormField
          id="d-prefix"
          label="Prefix"
          hint="Objects are written under <prefix><number>-<list name>/."
        >
          <Input
            id="d-prefix"
            className="font-mono text-xs"
            value={values.prefix}
            onChange={(e) => set("prefix", e.target.value)}
            placeholder="exports/"
          />
        </FormField>
        <FormField id="d-endpoint" label="Endpoint" hint="Leave empty for AWS; set for MinIO, R2, etc.">
          <Input
            id="d-endpoint"
            className="font-mono text-xs"
            value={values.endpoint}
            onChange={(e) => set("endpoint", e.target.value)}
            placeholder="https://s3.eu-west-1.amazonaws.com"
          />
        </FormField>
        <FormField id="d-region" label="Region">
          <Input
            id="d-region"
            className="font-mono text-xs"
            value={values.region}
            onChange={(e) => set("region", e.target.value)}
            placeholder="eu-west-1"
          />
        </FormField>
        <FormField id="d-format" label="Format">
          <Select value={values.format} onValueChange={(v) => set("format", v as "parquet" | "csv")}>
            <SelectTrigger id="d-format">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="parquet">Parquet</SelectItem>
              <SelectItem value="csv">CSV</SelectItem>
            </SelectContent>
          </Select>
        </FormField>
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <Checkbox checked={values.path_style} onCheckedChange={(v) => set("path_style", v === true)} />
          Path-style addressing
        </label>
      </FormGrid>
    );
  }
  if (type === "agent") return <AgentDestinationFields values={values} onChange={onChange} />;
  return (
    <FormField
      id="d-desc"
      label="Description"
      hint={mode === "create" ? "Shown to approvers; explain who pulls and why." : undefined}
    >
      <Textarea
        id="d-desc"
        value={values.description}
        onChange={(e) => set("description", e.target.value)}
        rows={3}
      />
    </FormField>
  );
}

export function DestinationCredentialFields({
  type,
  values,
  onChange,
  mode,
}: {
  type: DestinationType;
  values: ConfigValues;
  onChange: (next: ConfigValues) => void;
  mode: "create" | "edit";
}) {
  const set = <K extends keyof ConfigValues>(key: K, value: ConfigValues[K]) =>
    onChange({ ...values, [key]: value });
  const keepHint = mode === "edit" ? "Leave empty to keep the stored value." : undefined;
  if (type === "brevo" || type === "resend") {
    return (
      <FormField id="d-apikey" label="API key" required={mode === "create"} hint={keepHint}>
        <Input
          id="d-apikey"
          type="password"
          autoComplete="off"
          className="font-mono text-xs"
          value={values.api_key}
          onChange={(e) => set("api_key", e.target.value)}
        />
      </FormField>
    );
  }
  if (type === "s3") {
    return (
      <FormGrid>
        <FormField id="d-access" label="Access key" required={mode === "create"} hint={keepHint}>
          <Input
            id="d-access"
            autoComplete="off"
            className="font-mono text-xs"
            value={values.access_key}
            onChange={(e) => set("access_key", e.target.value)}
          />
        </FormField>
        <FormField id="d-secret" label="Secret key" required={mode === "create"} hint={keepHint}>
          <Input
            id="d-secret"
            type="password"
            autoComplete="off"
            className="font-mono text-xs"
            value={values.secret_key}
            onChange={(e) => set("secret_key", e.target.value)}
          />
        </FormField>
      </FormGrid>
    );
  }
  return null;
}
