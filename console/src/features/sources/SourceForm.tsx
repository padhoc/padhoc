import { FormField, FormGrid } from "@/components/FormField";
import { Alert } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { errorMessage } from "@/lib/api";
import { useWorkspaceId } from "@/lib/auth";
import { useTemplates, useTestConnection } from "@/lib/queries-data";
import {
  type ConnectionBody,
  type ConnectionTestResult,
  KEY_TYPES,
  type KeyType,
  type Source,
} from "@/lib/types";
import { slugify } from "@/lib/utils";
import { AlertTriangle, Check, Plug } from "lucide-react";
import * as React from "react";

export interface SourceFormValues {
  name: string;
  slug: string;
  template_id: string;
  kind: "postgres" | "trino";
  catalog: string;
  http_scheme: "http" | "https";
  host: string;
  port: string;
  dbname: string;
  user: string;
  password: string;
  sslmode: string;
  key_column: string;
  key_type: KeyType;
  default_country: string;
  max_rows: string;
  statement_timeout_ms: string;
  default_ttl_days: string;
  agent_sql: boolean;
}

export function emptySourceForm(): SourceFormValues {
  return {
    name: "",
    slug: "",
    template_id: "",
    kind: "postgres",
    catalog: "",
    http_scheme: "https",
    host: "",
    port: "5432",
    dbname: "",
    user: "",
    password: "",
    sslmode: "prefer",
    key_column: "email",
    key_type: "email",
    default_country: "",
    max_rows: "",
    statement_timeout_ms: "",
    default_ttl_days: "",
    agent_sql: false,
  };
}

export function sourceToForm(source: Source): SourceFormValues {
  return {
    name: source.name,
    slug: source.slug,
    template_id: source.template_id,
    kind: source.type === "trino" ? "trino" : "postgres",
    catalog: source.connection.catalog ?? "",
    http_scheme: source.connection.http_scheme ?? "https",
    host: source.connection.host,
    port: String(source.connection.port),
    dbname: source.connection.dbname ?? "",
    user: source.connection.user,
    password: "",
    sslmode: source.connection.sslmode ?? "prefer",
    key_column: source.key_column,
    key_type: source.key_type,
    default_country: source.default_country ?? "",
    max_rows: String(source.max_rows),
    statement_timeout_ms: String(source.statement_timeout_ms),
    default_ttl_days: String(source.default_ttl_days),
    agent_sql: source.agent_sql,
  };
}

export function connectionFromForm(v: SourceFormValues): ConnectionBody {
  if (v.kind === "trino") {
    return {
      type: "trino",
      host: v.host.trim(),
      port: Number(v.port) || 443,
      user: v.user.trim(),
      password: v.password,
      catalog: v.catalog.trim(),
      http_scheme: v.http_scheme,
    };
  }
  return {
    type: "postgres",
    host: v.host.trim(),
    port: Number(v.port) || 5432,
    dbname: v.dbname.trim(),
    user: v.user.trim(),
    password: v.password,
    sslmode: v.sslmode,
  };
}

export function optionalInt(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? Math.trunc(n) : null;
}

const SSL_MODES = ["disable", "allow", "prefer", "require", "verify-ca", "verify-full"];

export function ConnectionTestBadge({
  result,
  error,
}: { result: ConnectionTestResult | undefined; error: unknown }) {
  if (error) {
    return <Alert title="Connection failed">{errorMessage(error)}</Alert>;
  }
  if (!result) return null;
  if (!result.ok) {
    return <Alert title="Connection failed">{result.error ?? "The server gave no reason."}</Alert>;
  }
  const checks: [string, boolean | undefined][] = [
    ["read-only transaction", result.transaction_read_only],
    ["padhoc schema present", result.has_padhoc_schema],
    ["cannot write temp tables", result.can_write_temp === false],
  ];
  return (
    <div className="animate-fade-up rounded-xl border bg-card px-4 py-3 text-sm shadow-xs">
      <div className="flex items-center gap-2 font-medium">
        <span className="flex h-4 w-4 items-center justify-center rounded-full bg-foreground text-background">
          <Check className="h-2.5 w-2.5" strokeWidth={3} aria-hidden />
        </span>
        Connected as {result.user} · {result.server_version}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs">
        {checks.map(([label, ok]) => (
          <li
            key={label}
            className={
              ok ? "flex items-center gap-1.5 text-muted-foreground" : "flex items-center gap-1.5 font-medium"
            }
          >
            {ok ? (
              <Check className="h-3 w-3" aria-hidden />
            ) : (
              <AlertTriangle className="h-3 w-3" aria-hidden />
            )}
            {label}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The editable fields of a source. `mode` controls which ones are shown. */
export function SourceFormFields({
  values,
  onChange,
  mode,
}: {
  values: SourceFormValues;
  onChange: (next: SourceFormValues) => void;
  mode: "create" | "edit";
}) {
  const ws = useWorkspaceId();
  const templates = useTemplates(ws);
  const test = useTestConnection(ws);
  const [slugTouched, setSlugTouched] = React.useState(mode === "edit");
  const set = <K extends keyof SourceFormValues>(key: K, value: SourceFormValues[K]) =>
    onChange({ ...values, [key]: value });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Identity</CardTitle>
          <CardDescription>
            The template decides which catalog (datasets, columns, segments) agents see for this source.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <FormGrid>
            <FormField id="s-name" label="Name" required>
              <Input
                id="s-name"
                required
                value={values.name}
                onChange={(e) => {
                  set("name", e.target.value);
                  if (!slugTouched)
                    onChange({ ...values, name: e.target.value, slug: slugify(e.target.value) });
                }}
              />
            </FormField>
            <FormField
              id="s-slug"
              label="Slug"
              hint={mode === "edit" ? "The slug cannot be changed." : "Used in MCP tool calls and URLs."}
            >
              <Input
                id="s-slug"
                className="font-mono"
                value={values.slug}
                disabled={mode === "edit"}
                onChange={(e) => {
                  setSlugTouched(true);
                  set("slug", e.target.value);
                }}
              />
            </FormField>
            <FormField
              id="s-template"
              label="Template"
              required
              hint={mode === "edit" ? "The template cannot be changed." : undefined}
            >
              <Select
                value={values.template_id}
                onValueChange={(v) => set("template_id", v)}
                disabled={mode === "edit"}
              >
                <SelectTrigger id="s-template">
                  <SelectValue placeholder={templates.isPending ? "Loading…" : "Choose a template"} />
                </SelectTrigger>
                <SelectContent>
                  {(templates.data ?? []).map((t) => (
                    <SelectItem key={t.id} value={t.id}>
                      {t.name}{" "}
                      {t.published_version ? `(catalog v${t.published_version})` : "(no published catalog)"}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
          </FormGrid>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Connection</CardTitle>
          <CardDescription>
            Use a read-only role that can only see the template's views schema. The password is stored
            encrypted and never shown again. For a lakehouse, connect to Trino with a user that may only
            select from the views schema.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <FormGrid className="sm:grid-cols-3">
            <FormField id="s-kind" label="Engine">
              <Select
                value={values.kind}
                disabled={mode === "edit"}
                onValueChange={(v) => {
                  const kind = v as "postgres" | "trino";
                  const port = kind === "trino" && values.port === "5432" ? "443" : values.port;
                  onChange({ ...values, kind, port: kind === "postgres" && port === "443" ? "5432" : port });
                }}
              >
                <SelectTrigger id="s-kind">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="postgres">PostgreSQL</SelectItem>
                  <SelectItem value="trino">Trino (lakehouse)</SelectItem>
                </SelectContent>
              </Select>
            </FormField>
            <FormField id="s-host" label="Host" required className="sm:col-span-2">
              <Input id="s-host" required value={values.host} onChange={(e) => set("host", e.target.value)} />
            </FormField>
            <FormField id="s-port" label="Port" required>
              <Input
                id="s-port"
                type="number"
                min={1}
                max={65535}
                required
                value={values.port}
                onChange={(e) => set("port", e.target.value)}
              />
            </FormField>
            {values.kind === "trino" ? (
              <FormField
                id="s-catalog"
                label="Catalog"
                required
                hint="The Trino catalog that holds the views schema"
              >
                <Input
                  id="s-catalog"
                  required
                  value={values.catalog}
                  onChange={(e) => set("catalog", e.target.value)}
                />
              </FormField>
            ) : (
              <FormField id="s-dbname" label="Database" required>
                <Input
                  id="s-dbname"
                  required
                  value={values.dbname}
                  onChange={(e) => set("dbname", e.target.value)}
                />
              </FormField>
            )}
            <FormField id="s-user" label="User" required>
              <Input
                id="s-user"
                required
                autoComplete="off"
                value={values.user}
                onChange={(e) => set("user", e.target.value)}
              />
            </FormField>
            <FormField
              id="s-password"
              label="Password"
              required={mode === "create" && values.kind === "postgres"}
              hint={
                mode === "edit"
                  ? "Leave empty to keep the stored connection. Required when changing any connection field."
                  : undefined
              }
            >
              <Input
                id="s-password"
                type="password"
                autoComplete="new-password"
                value={values.password}
                onChange={(e) => set("password", e.target.value)}
              />
            </FormField>
            {values.kind === "trino" ? (
              <FormField id="s-scheme" label="Scheme">
                <Select
                  value={values.http_scheme}
                  onValueChange={(v) => set("http_scheme", v as "http" | "https")}
                >
                  <SelectTrigger id="s-scheme">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="https">https</SelectItem>
                    <SelectItem value="http">http (no password)</SelectItem>
                  </SelectContent>
                </Select>
              </FormField>
            ) : (
              <FormField id="s-ssl" label="SSL mode">
                <Select value={values.sslmode} onValueChange={(v) => set("sslmode", v)}>
                  <SelectTrigger id="s-ssl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SSL_MODES.map((m) => (
                      <SelectItem key={m} value={m}>
                        {m}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            )}
          </FormGrid>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="button"
              variant="outline"
              loading={test.isPending}
              onClick={() =>
                test.mutate({
                  connection: connectionFromForm(values),
                  statement_timeout_ms: optionalInt(values.statement_timeout_ms) ?? 10_000,
                })
              }
              disabled={
                !values.host ||
                !values.user ||
                (values.kind === "trino"
                  ? !values.catalog
                  : !values.dbname || (mode === "create" && !values.password))
              }
            >
              <Plug /> Test connection
            </Button>
            {mode === "edit" && !values.password ? (
              <span className="text-xs text-muted-foreground">
                Enter the password to test from here, or use the “Test” button on the source page.
              </span>
            ) : null}
          </div>
          <ConnectionTestBadge result={test.data} error={test.error} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Key and limits</CardTitle>
          <CardDescription>
            The key column identifies a person; it is normalized, validated and deduplicated in every
            snapshot. Questions count people by it too, unless the catalog names a person column for a
            dataset: then people without a key are counted, and only lists need the key. For order lines and
            other datasets with many rows per person, the catalog can name a row column: rows without a person
            then count too.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <FormGrid className="sm:grid-cols-3">
            <FormField id="s-keycol" label="Key column" required>
              <Input
                id="s-keycol"
                required
                className="font-mono"
                value={values.key_column}
                onChange={(e) => set("key_column", e.target.value)}
              />
            </FormField>
            <FormField id="s-keytype" label="Key type">
              <Select value={values.key_type} onValueChange={(v) => set("key_type", v as KeyType)}>
                <SelectTrigger id="s-keytype">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {KEY_TYPES.map((k) => (
                    <SelectItem key={k} value={k}>
                      {k}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField
              id="s-country"
              label="Default country"
              hint="ISO code for normalizing national phone numbers."
            >
              <Input
                id="s-country"
                maxLength={2}
                className="uppercase"
                value={values.default_country}
                onChange={(e) => set("default_country", e.target.value.toUpperCase())}
                placeholder="NL"
              />
            </FormField>
            <FormField id="s-maxrows" label="Max rows" hint="Empty uses the workspace default.">
              <Input
                id="s-maxrows"
                type="number"
                min={1}
                value={values.max_rows}
                onChange={(e) => set("max_rows", e.target.value)}
              />
            </FormField>
            <FormField id="s-timeout" label="Statement timeout (ms)" hint="Empty uses the server default.">
              <Input
                id="s-timeout"
                type="number"
                min={1000}
                step={1000}
                value={values.statement_timeout_ms}
                onChange={(e) => set("statement_timeout_ms", e.target.value)}
              />
            </FormField>
            <FormField id="s-ttl" label="Default TTL (days)" hint="Empty uses the workspace policy.">
              <Input
                id="s-ttl"
                type="number"
                min={1}
                value={values.default_ttl_days}
                onChange={(e) => set("default_ttl_days", e.target.value)}
              />
            </FormField>
          </FormGrid>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>How agents ask</CardTitle>
          <CardDescription>
            Agents describe questions and lists with the catalog's fields, and Padhoc writes the SQL. Every
            number they get back describes enough people and is slightly perturbed.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex items-start gap-3">
            <Switch
              id="s-agent-sql"
              checked={values.agent_sql}
              onCheckedChange={(checked) => set("agent_sql", checked)}
            />
            <Label htmlFor="s-agent-sql" className="block space-y-1">
              <span className="block text-sm font-medium">Also accept SQL from agents</span>
              <span className="block text-xs font-normal text-muted-foreground">
                For lists only, checked by the validator. Off is safer: when a definition cannot express
                something, an agent proposes a segment for you to publish.
              </span>
            </Label>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
