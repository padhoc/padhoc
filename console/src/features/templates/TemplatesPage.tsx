import { EmptyState } from "@/components/EmptyState";
import { Mono } from "@/components/Fingerprint";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useCreateTemplate, useTemplates } from "@/lib/queries-data";
import { slugify } from "@/lib/utils";
import { BookOpen, Plus } from "lucide-react";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

export function TemplatesPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const templates = useTemplates(ws);
  const create = useCreateTemplate(ws);
  const navigate = useNavigate();
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [name, setName] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [viewsSchema, setViewsSchema] = React.useState("sealpod");

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        name,
        slug: slug || slugify(name),
        description: description || null,
        views_schema: viewsSchema || "sealpod",
      },
      {
        onSuccess: (t) => {
          toast({
            title: "Template created",
            description: "Now create a catalog draft.",
            variant: "success",
          });
          setOpen(false);
          navigate(`/w/${ws}/templates/${t.id}`);
        },
        onError: (err) =>
          toast({ title: "Could not create template", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  return (
    <div>
      <PageHeader
        title="Templates & catalogs"
        description="A template describes one database layout; its published catalog is what agents are allowed to query. Many sources can share a template."
        actions={
          canManage ? (
            <Button onClick={() => setOpen(true)}>
              <Plus /> New template
            </Button>
          ) : null
        }
      />
      <QueryState query={templates}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={BookOpen}
              title="No templates"
              description="Create a template, then draft its catalog from a source or from YAML."
            />
          ) : (
            <div className="overflow-hidden rounded-lg border bg-card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Slug</th>
                    <th>Views schema</th>
                    <th>Published catalog</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((t) => (
                    <tr key={t.id}>
                      <td>
                        <Link
                          to={`/w/${ws}/templates/${t.id}`}
                          className="font-medium text-brand-600 hover:underline"
                        >
                          {t.name}
                        </Link>
                        {t.description ? (
                          <div className="text-xs text-muted-foreground">{t.description}</div>
                        ) : null}
                      </td>
                      <td>
                        <Mono>{t.slug}</Mono>
                      </td>
                      <td>
                        <Mono>{t.views_schema}</Mono>
                      </td>
                      <td>
                        {t.published_version ? (
                          <Badge variant="green">v{t.published_version}</Badge>
                        ) : (
                          <Badge variant="amber">none</Badge>
                        )}
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={t.created_at} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryState>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>New template</DialogTitle>
              <DialogDescription>
                The views schema is the Postgres schema that holds the views Sealpod may read (default
                `sealpod`).
              </DialogDescription>
            </DialogHeader>
            <FormField id="t-name" label="Name" required>
              <Input
                id="t-name"
                required
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setSlug(slugify(e.target.value));
                }}
              />
            </FormField>
            <FormField id="t-slug" label="Slug">
              <Input
                id="t-slug"
                className="font-mono"
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
              />
            </FormField>
            <FormField id="t-desc" label="Description">
              <Input id="t-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
            </FormField>
            <FormField id="t-schema" label="Views schema">
              <Input
                id="t-schema"
                className="font-mono"
                value={viewsSchema}
                onChange={(e) => setViewsSchema(e.target.value)}
              />
            </FormField>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={create.isPending}>
                Create
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
