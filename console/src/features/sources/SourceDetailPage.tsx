import { ConfirmDialog } from "@/components/ConfirmDialog";
import { IdChip, Mono } from "@/components/Fingerprint";
import { KeyValue } from "@/components/KeyValue";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, QueryState } from "@/components/QueryState";
import { DateTime } from "@/components/RelativeTime";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { DescribePanel } from "@/features/sources/DescribePanel";
import {
  ConnectionTestBadge,
  SourceFormFields,
  connectionFromForm,
  optionalInt,
  sourceToForm,
} from "@/features/sources/SourceForm";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { formatDuration, formatNumber } from "@/lib/format";
import { useSource, useTestSource, useUpdateSource } from "@/lib/queries-data";
import type { Source } from "@/lib/types";
import { Pencil, Plug, Power } from "lucide-react";
import * as React from "react";
import { Link, useParams } from "react-router-dom";

export function SourceDetailPage() {
  const ws = useWorkspaceId();
  const { sourceId = "" } = useParams();
  const query = useSource(ws, sourceId);
  return <QueryState query={query}>{(source) => <SourceDetail source={source} />}</QueryState>;
}

function SourceDetail({ source }: { source: Source }) {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const { toast } = useToast();
  const test = useTestSource(ws, source.id);
  const update = useUpdateSource(ws, source.id);
  const [editing, setEditing] = React.useState(false);
  const [values, setValues] = React.useState(() => sourceToForm(source));
  const [confirmToggle, setConfirmToggle] = React.useState(false);

  React.useEffect(() => {
    if (!editing) setValues(sourceToForm(source));
  }, [source, editing]);

  const save = (event: React.FormEvent) => {
    event.preventDefault();
    // PATCH replaces the whole connection (including the password), so it is only sent when a
    // password was entered; changing host/user/etc. without one would wipe the stored password.
    const connection = connectionFromForm(values);
    const meta = source.connection;
    const connectionChanged =
      connection.host !== meta.host ||
      connection.port !== meta.port ||
      connection.dbname !== meta.dbname ||
      connection.user !== meta.user ||
      connection.sslmode !== meta.sslmode ||
      connection.catalog !== meta.catalog ||
      connection.http_scheme !== meta.http_scheme;
    // A Trino user over http has no password, so its connection is sent whenever it changed.
    const passwordless = values.kind === "trino" && connectionChanged;
    if (connectionChanged && !values.password && !passwordless) {
      toast({ title: "Enter the password to change connection details", variant: "error" });
      return;
    }
    update.mutate(
      {
        name: values.name.trim(),
        connection: values.password || passwordless ? connection : undefined,
        key_column: values.key_column.trim(),
        key_type: values.key_type,
        default_country: values.default_country.trim() || null,
        max_rows: optionalInt(values.max_rows),
        statement_timeout_ms: optionalInt(values.statement_timeout_ms),
        default_ttl_days: optionalInt(values.default_ttl_days),
        agent_sql: values.agent_sql,
      },
      {
        onSuccess: () => {
          toast({ title: "Source saved", variant: "success" });
          setEditing(false);
        },
        onError: (err) =>
          toast({ title: "Could not save", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  const toggle = () =>
    update.mutate(
      { enabled: !source.enabled },
      {
        onSuccess: (s) => {
          toast({ title: s.enabled ? "Source enabled" : "Source disabled", variant: "success" });
          setConfirmToggle(false);
        },
        onError: (err) =>
          toast({ title: "Could not update", description: errorMessage(err), variant: "error" }),
      },
    );

  return (
    <div className="space-y-6">
      <PageHeader
        crumbs={[{ label: "Sources", to: `/w/${ws}/sources` }, { label: source.name }]}
        title={
          <span className="inline-flex items-center gap-3">
            {source.name} <StatusBadge status={source.enabled ? "enabled" : "disabled"} />
          </span>
        }
        description={
          <>
            <Mono>{source.slug}</Mono> · {source.type} · template{" "}
            <Link to={`/w/${ws}/templates/${source.template_id}`} className="link">
              {source.template_slug ?? source.template_id.slice(0, 8)}
            </Link>
          </>
        }
        actions={
          <>
            <Button variant="outline" size="sm" loading={test.isPending} onClick={() => test.mutate()}>
              <Plug /> Test
            </Button>
            {canManage ? (
              <>
                <Button variant="outline" size="sm" onClick={() => setEditing((e) => !e)}>
                  <Pencil /> {editing ? "Stop editing" : "Edit"}
                </Button>
                <Button
                  variant={source.enabled ? "outline" : "default"}
                  size="sm"
                  onClick={() => setConfirmToggle(true)}
                >
                  <Power /> {source.enabled ? "Disable" : "Enable"}
                </Button>
              </>
            ) : null}
          </>
        }
      />

      {test.data || test.error ? <ConnectionTestBadge result={test.data} error={test.error} /> : null}

      {editing ? (
        <form onSubmit={save} className="max-w-4xl space-y-4">
          <SourceFormFields values={values} onChange={setValues} mode="edit" />
          {update.error ? <ErrorState error={update.error} title="Could not save" /> : null}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={update.isPending}>
              Save changes
            </Button>
          </div>
        </form>
      ) : (
        <div className="rounded-xl border bg-card p-5">
          <KeyValue
            columns={3}
            items={[
              { label: "Id", value: <IdChip value={source.id} chars={36} /> },
              {
                label: "Connection",
                value: (
                  <span className="font-mono text-xs">
                    {source.connection.user}@{source.connection.host}:{source.connection.port}/
                    {source.type === "trino"
                      ? `${source.connection.catalog} (Trino, ${source.connection.http_scheme})`
                      : `${source.connection.dbname} (sslmode=${source.connection.sslmode})`}
                  </span>
                ),
              },
              {
                label: "Key",
                value: (
                  <span>
                    <Mono>{source.key_column}</Mono>{" "}
                    <Badge variant="neutral" className="ml-1 font-normal">
                      {source.key_type}
                    </Badge>
                  </span>
                ),
              },
              { label: "Default country", value: source.default_country ?? "–" },
              { label: "Max rows", value: formatNumber(source.max_rows) },
              { label: "Statement timeout", value: formatDuration(source.statement_timeout_ms) },
              { label: "Default TTL", value: `${source.default_ttl_days} days` },
              {
                label: "Agents send",
                value: source.agent_sql ? "Definitions or SQL" : "Definitions only (no SQL)",
              },
              { label: "Created", value: <DateTime value={source.created_at} /> },
            ]}
          />
        </div>
      )}

      <DescribePanel sourceId={source.id} />

      <ConfirmDialog
        open={confirmToggle}
        onOpenChange={setConfirmToggle}
        title={source.enabled ? "Disable this source?" : "Enable this source?"}
        description={
          source.enabled
            ? "Agents can no longer preview or snapshot from it. Existing snapshots are unaffected."
            : "Agents with access can query it again."
        }
        confirmLabel={source.enabled ? "Disable" : "Enable"}
        variant={source.enabled ? "destructive" : "default"}
        loading={update.isPending}
        onConfirm={toggle}
      />
    </div>
  );
}
