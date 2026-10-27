import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormField } from "@/components/FormField";
import { ErrorState } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { errorMessage, isApiError } from "@/lib/api";
import { useWorkspaceId } from "@/lib/auth";
import { usePublishCatalog, useUpdateCatalogDraft } from "@/lib/queries-data";
import type { CatalogVersionDetail } from "@/lib/types";
import { Save, Upload } from "lucide-react";
import * as React from "react";

/** Edit a draft's YAML in a textarea, save it, and publish. */
export function CatalogDraftEditor({
  templateId,
  version,
  onPublished,
}: { templateId: string; version: CatalogVersionDetail; onPublished?: () => void }) {
  const ws = useWorkspaceId();
  const update = useUpdateCatalogDraft(ws, templateId);
  const publish = usePublishCatalog(ws, templateId);
  const { toast } = useToast();
  const [yaml, setYaml] = React.useState(version.yaml);
  const [notes, setNotes] = React.useState(version.notes ?? "");
  const [confirmPublish, setConfirmPublish] = React.useState(false);
  const dirty = yaml !== version.yaml || notes !== (version.notes ?? "");

  React.useEffect(() => {
    setYaml(version.yaml);
    setNotes(version.notes ?? "");
  }, [version]);

  const save = () =>
    update.mutate(
      { versionId: version.id, yaml, notes: notes || null },
      {
        onSuccess: () => toast({ title: "Draft saved", variant: "success" }),
        onError: (err) =>
          toast({ title: "Could not save draft", description: errorMessage(err), variant: "error" }),
      },
    );

  const doPublish = () =>
    publish.mutate(version.id, {
      onSuccess: () => {
        toast({
          title: `Catalog v${version.version} published`,
          description: "Agents now see this catalog.",
          variant: "success",
        });
        setConfirmPublish(false);
        onPublished?.();
      },
      onError: (err) => {
        toast({ title: "Could not publish", description: errorMessage(err), variant: "error" });
        setConfirmPublish(false);
      },
    });

  const problems = isApiError(update.error) ? update.error.problems : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Draft v{version.version}. Edit the YAML, save, then publish. Publishing replaces the current
          published catalog for every source of this template.
        </p>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={save} loading={update.isPending} disabled={!dirty}>
            <Save /> Save draft
          </Button>
          <Button size="sm" onClick={() => setConfirmPublish(true)} disabled={dirty || publish.isPending}>
            <Upload /> Publish
          </Button>
        </div>
      </div>
      {dirty ? (
        <p className="flex animate-in items-center gap-2 text-xs font-medium fade-in-0 duration-200">
          <span className="h-1.5 w-1.5 rounded-full bg-foreground" aria-hidden />
          Unsaved changes. Save before publishing.
        </p>
      ) : null}
      <FormField id="draft-notes" label="Notes">
        <Input
          id="draft-notes"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="What changed in this version"
        />
      </FormField>
      <FormField id="draft-yaml" label="Catalog YAML">
        <Textarea
          id="draft-yaml"
          value={yaml}
          onChange={(e) => setYaml(e.target.value)}
          spellCheck={false}
          className="min-h-[32rem] font-mono text-xs leading-relaxed"
        />
      </FormField>
      {update.error ? (
        <div className="space-y-2">
          <ErrorState error={update.error} title="The catalog was rejected" />
          {problems.length ? (
            <ul className="list-disc space-y-1 pl-6 text-sm marker:text-subtle-foreground">
              {problems.map((p, i) => (
                <li key={i}>
                  {p.loc?.length ? <code className="mr-1 font-mono text-xs">{p.loc.join(".")}</code> : null}
                  {p.message}
                  {p.hint ? <span className="text-muted-foreground"> — {p.hint}</span> : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      <ConfirmDialog
        open={confirmPublish}
        onOpenChange={setConfirmPublish}
        title={`Publish catalog v${version.version}?`}
        description="Agents immediately see the new datasets, columns and segments. Earlier snapshots keep a reference to the version they used."
        confirmLabel="Publish"
        loading={publish.isPending}
        onConfirm={doPublish}
      />
    </div>
  );
}
