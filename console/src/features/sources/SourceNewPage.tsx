import { PageHeader } from "@/components/PageHeader";
import { ErrorState } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import {
  SourceFormFields,
  connectionFromForm,
  emptySourceForm,
  optionalInt,
} from "@/features/sources/SourceForm";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useCreateSource } from "@/lib/queries-data";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

export function SourceNewPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const navigate = useNavigate();
  const create = useCreateSource(ws);
  const { toast } = useToast();
  const [values, setValues] = React.useState(emptySourceForm);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!values.template_id) {
      toast({ title: "Choose a template", variant: "error" });
      return;
    }
    create.mutate(
      {
        template_id: values.template_id,
        name: values.name.trim(),
        slug: values.slug.trim() || null,
        connection: connectionFromForm(values),
        key_column: values.key_column.trim(),
        key_type: values.key_type,
        default_country: values.default_country.trim() || null,
        max_rows: optionalInt(values.max_rows),
        statement_timeout_ms: optionalInt(values.statement_timeout_ms),
        default_ttl_days: optionalInt(values.default_ttl_days),
        agent_sql: values.agent_sql,
      },
      {
        onSuccess: (source) => {
          toast({ title: "Source added", variant: "success" });
          navigate(`/w/${ws}/sources/${source.id}`);
        },
      },
    );
  };

  if (!canManage) {
    return (
      <div>
        <PageHeader
          crumbs={[{ label: "Sources", to: `/w/${ws}/sources` }, { label: "New" }]}
          title="Add source"
        />
        <p className="text-sm text-muted-foreground">Only owners and admins can add sources.</p>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="max-w-4xl">
      <PageHeader
        crumbs={[{ label: "Sources", to: `/w/${ws}/sources` }, { label: "New" }]}
        title="Add source"
        description="Connect a Postgres database. Padhoc only ever runs read-only SELECTs over the template's views."
      />
      <SourceFormFields values={values} onChange={setValues} mode="create" />
      {create.error ? (
        <ErrorState error={create.error} title="Could not add source" className="mt-4" />
      ) : null}
      <div className="mt-6 flex items-center justify-end gap-2">
        <Button asChild variant="outline">
          <Link to={`/w/${ws}/sources`}>Cancel</Link>
        </Button>
        <Button type="submit" loading={create.isPending}>
          Add source
        </Button>
      </div>
    </form>
  );
}
