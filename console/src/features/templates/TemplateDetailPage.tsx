import { Mono } from "@/components/Fingerprint";
import { FormField } from "@/components/FormField";
import { PageHeader, SectionTitle } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
import { SqlBlock } from "@/components/SqlBlock";
import { StatusBadge } from "@/components/StatusBadge";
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { CatalogDraftEditor } from "@/features/templates/CatalogDraftEditor";
import { CatalogView } from "@/features/templates/CatalogView";
import { SegmentProposals } from "@/features/templates/SegmentProposals";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useCatalogVersion, useCreateCatalogDraft, useSources, useTemplate } from "@/lib/queries-data";
import type { CatalogVersion, TemplateDetail } from "@/lib/types";
import { cn } from "@/lib/utils";
import { FileCode, Plus } from "lucide-react";
import * as React from "react";
import { useParams } from "react-router-dom";

export function TemplateDetailPage() {
  const ws = useWorkspaceId();
  const { templateId = "" } = useParams();
  const query = useTemplate(ws, templateId);
  return <QueryState query={query}>{(template) => <TemplateDetailView template={template} />}</QueryState>;
}

function TemplateDetailView({ template }: { template: TemplateDetail }) {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  // Versions are immutable, so every published one stays "published"; agents read the newest.
  const published = template.versions
    .filter((v) => v.status === "published")
    .reduce<CatalogVersion | undefined>((a, v) => (!a || v.version > a.version ? v : a), undefined);
  const shownStatus = (v: CatalogVersion) =>
    v.status === "published" && v.id !== published?.id ? "superseded" : v.status;
  const [selectedId, setSelectedId] = React.useState<string | null>(
    published?.id ?? template.versions[0]?.id ?? null,
  );
  const [tab, setTab] = React.useState<"catalog" | "yaml" | "sql">("catalog");
  const [draftOpen, setDraftOpen] = React.useState(false);
  const selected = template.versions.find((v) => v.id === selectedId) ?? null;
  const version = useCatalogVersion(ws, selectedId);

  React.useEffect(() => {
    if (!selectedId && template.versions[0]) setSelectedId(template.versions[0].id);
  }, [selectedId, template.versions]);

  return (
    <div>
      <PageHeader
        crumbs={[{ label: "Templates", to: `/w/${ws}/templates` }, { label: template.name }]}
        title={template.name}
        description={
          <>
            <Mono>{template.slug}</Mono> · views schema <Mono>{template.views_schema}</Mono>
            {template.description ? ` · ${template.description}` : ""}
          </>
        }
        actions={
          canManage ? (
            <Button onClick={() => setDraftOpen(true)}>
              <Plus /> New draft
            </Button>
          ) : null
        }
      />

      <SegmentProposals
        ws={ws}
        templateId={template.id}
        canManage={canManage}
        onAccepted={(versionId) => {
          setSelectedId(versionId);
          setTab("catalog");
        }}
      />

      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside>
          <SectionTitle>Versions</SectionTitle>
          {template.versions.length === 0 ? (
            <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
              No catalog yet. Create a draft from a source or YAML.
            </p>
          ) : (
            <ul className="space-y-1">
              {template.versions.map((v) => (
                <li key={v.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(v.id)}
                    className={cn(
                      "flex w-full flex-col items-start gap-1 rounded-lg border px-3.5 py-2.5 text-left text-sm transition-[background-color,border-color,box-shadow] duration-150",
                      v.id === selectedId
                        ? "border-foreground/40 bg-card shadow-sm ring-1 ring-foreground/10"
                        : "bg-card hover:border-border-strong hover:bg-accent/50",
                    )}
                    aria-pressed={v.id === selectedId}
                  >
                    <span className="flex w-full items-center justify-between gap-2">
                      <span className="font-medium">v{v.version}</span>
                      <StatusBadge status={shownStatus(v)} />
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {v.datasets.length} dataset{v.datasets.length === 1 ? "" : "s"} ·{" "}
                      <RelativeTime value={v.published_at ?? v.created_at} />
                    </span>
                    {v.notes ? (
                      <span className="line-clamp-2 text-xs text-muted-foreground">{v.notes}</span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {template.views_sql ? (
            <div className="mt-4">
              <Button variant="outline" size="sm" className="w-full" onClick={() => setTab("sql")}>
                <FileCode /> Views SQL
              </Button>
            </div>
          ) : null}
        </aside>

        <div className="min-w-0">
          {tab === "sql" ? (
            <div>
              <div className="mb-3 flex items-center justify-between">
                <SectionTitle className="mb-0">Views SQL (reference for the DBA)</SectionTitle>
                <Button variant="ghost" size="sm" onClick={() => setTab("catalog")}>
                  Back to catalog
                </Button>
              </div>
              <SqlBlock sql={template.views_sql} />
            </div>
          ) : selected ? (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-semibold">Catalog v{selected.version}</h2>
                  <StatusBadge status={shownStatus(selected)} />
                  {selected.id === published?.id ? (
                    <Badge variant="neutral" className="font-normal">
                      what agents see now
                    </Badge>
                  ) : null}
                </div>
                <Tabs value={tab} onValueChange={(v) => setTab(v as "catalog" | "yaml")}>
                  <TabsList>
                    <TabsTrigger value="catalog">Rendered</TabsTrigger>
                    <TabsTrigger value="yaml">
                      {selected.status === "draft" && canManage ? "Edit YAML" : "YAML"}
                    </TabsTrigger>
                  </TabsList>
                </Tabs>
              </div>
              {selected.status === "draft" && canManage && tab === "catalog" ? (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed px-4 py-3 text-sm">
                  <span className="text-muted-foreground">
                    Agents do not see this draft until it is published.
                  </span>
                  <Button size="sm" variant="outline" onClick={() => setTab("yaml")}>
                    Review YAML and publish
                  </Button>
                </div>
              ) : null}
              <QueryState query={version} rows={6}>
                {(detail) =>
                  tab === "yaml" ? (
                    detail.status === "draft" && canManage ? (
                      <CatalogDraftEditor
                        templateId={template.id}
                        version={detail}
                        onPublished={() => setTab("catalog")}
                      />
                    ) : (
                      <Textarea
                        readOnly
                        value={detail.yaml}
                        spellCheck={false}
                        className="min-h-[32rem] font-mono text-xs leading-relaxed"
                      />
                    )
                  ) : (
                    <CatalogView catalog={detail.catalog} />
                  )
                }
              </QueryState>
            </>
          ) : null}
        </div>
      </div>

      <NewDraftDialog
        open={draftOpen}
        onOpenChange={setDraftOpen}
        templateId={template.id}
        onCreated={(id) => {
          setSelectedId(id);
          setTab("yaml");
        }}
      />
    </div>
  );
}

function NewDraftDialog({
  open,
  onOpenChange,
  templateId,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  templateId: string;
  onCreated: (versionId: string) => void;
}) {
  const ws = useWorkspaceId();
  const sources = useSources(ws);
  const create = useCreateCatalogDraft(ws, templateId);
  const { toast } = useToast();
  const [mode, setMode] = React.useState<"source" | "yaml">("source");
  const [sourceId, setSourceId] = React.useState("");
  const [yaml, setYaml] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const candidates = (sources.data ?? []).filter((s) => s.template_id === templateId);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const body =
      mode === "source" ? { from_source_id: sourceId, notes: notes || null } : { yaml, notes: notes || null };
    create.mutate(body, {
      onSuccess: (v) => {
        toast({ title: `Draft v${v.version} created`, variant: "success" });
        onOpenChange(false);
        onCreated(v.id);
      },
      onError: (err) =>
        toast({ title: "Could not create draft", description: errorMessage(err), variant: "error" }),
    });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>New catalog draft</DialogTitle>
            <DialogDescription>
              Introspect a source's views to generate a starting point, or paste YAML. You can edit the draft
              before publishing.
            </DialogDescription>
          </DialogHeader>
          <Tabs value={mode} onValueChange={(v) => setMode(v as "source" | "yaml")}>
            <TabsList>
              <TabsTrigger value="source">From a source</TabsTrigger>
              <TabsTrigger value="yaml">From YAML</TabsTrigger>
            </TabsList>
          </Tabs>
          {mode === "source" ? (
            <FormField
              id="draft-source"
              label="Source"
              required
              hint={
                candidates.length
                  ? "Only sources using this template are listed."
                  : "No source uses this template yet; add one first or paste YAML."
              }
            >
              <Select value={sourceId} onValueChange={setSourceId}>
                <SelectTrigger id="draft-source">
                  <SelectValue placeholder="Choose a source" />
                </SelectTrigger>
                <SelectContent>
                  {candidates.map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
          ) : (
            <FormField id="draft-yaml-new" label="Catalog YAML" required>
              <Textarea
                id="draft-yaml-new"
                required
                value={yaml}
                onChange={(e) => setYaml(e.target.value)}
                spellCheck={false}
                className="min-h-[18rem] font-mono text-xs"
                placeholder={
                  "name: My catalog\ndatasets:\n  - name: contacts\n    columns:\n      - name: email\n        type: text\n        pii: true\n        exportable: true"
                }
              />
            </FormField>
          )}
          <FormField id="draft-notes-new" label="Notes">
            <Input id="draft-notes-new" value={notes} onChange={(e) => setNotes(e.target.value)} />
          </FormField>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={create.isPending}
              disabled={mode === "source" ? !sourceId : !yaml.trim()}
            >
              Create draft
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
