import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { Mono } from "@/components/Fingerprint";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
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
import { useCreatePurpose, useDeletePurpose, usePurposes } from "@/lib/queries";
import type { Purpose } from "@/lib/types";
import { slugify } from "@/lib/utils";
import { Plus, Tag, Trash2 } from "lucide-react";
import * as React from "react";

export function PurposesPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const purposes = usePurposes(ws);
  const create = useCreatePurpose(ws);
  const remove = useDeletePurpose(ws);
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [name, setName] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [slugTouched, setSlugTouched] = React.useState(false);
  const [description, setDescription] = React.useState("");
  const [toDelete, setToDelete] = React.useState<Purpose | null>(null);

  const reset = () => {
    setName("");
    setSlug("");
    setSlugTouched(false);
    setDescription("");
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      { slug: slug || slugify(name), name, description: description || null },
      {
        onSuccess: () => {
          toast({ title: "Purpose added", variant: "success" });
          setOpen(false);
          reset();
        },
        onError: (err) =>
          toast({ title: "Could not add purpose", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  return (
    <div>
      <PageHeader
        title="Purposes"
        description="Every snapshot is taken for a purpose. Catalog datasets and destinations are allowed per purpose."
        actions={
          canManage ? (
            <Button onClick={() => setOpen(true)}>
              <Plus /> Add purpose
            </Button>
          ) : null
        }
      />
      <QueryState query={purposes}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Tag}
              title="No purposes"
              description="Add a purpose such as marketing, service or analysis."
            />
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Slug</th>
                    <th>Description</th>
                    {canManage ? <th className="w-16" /> : null}
                  </tr>
                </thead>
                <tbody>
                  {items.map((p) => (
                    <tr key={p.id}>
                      <td className="font-medium">{p.name}</td>
                      <td>
                        <Mono>{p.slug}</Mono>
                      </td>
                      <td className="text-muted-foreground">{p.description || "–"}</td>
                      {canManage ? (
                        <td className="text-right">
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label={`Delete ${p.name}`}
                            onClick={() => setToDelete(p)}
                          >
                            <Trash2 />
                          </Button>
                        </td>
                      ) : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryState>

      <Dialog
        open={open}
        onOpenChange={(o) => {
          setOpen(o);
          if (!o) reset();
        }}
      >
        <DialogContent>
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Add purpose</DialogTitle>
              <DialogDescription>
                The slug is what agents pass as `purpose`; keep it short and stable.
              </DialogDescription>
            </DialogHeader>
            <FormField id="p-name" label="Name" required>
              <Input
                id="p-name"
                required
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!slugTouched) setSlug(slugify(e.target.value));
                }}
              />
            </FormField>
            <FormField id="p-slug" label="Slug" required>
              <Input
                id="p-slug"
                required
                className="font-mono"
                value={slug}
                onChange={(e) => {
                  setSlugTouched(true);
                  setSlug(e.target.value);
                }}
              />
            </FormField>
            <FormField id="p-desc" label="Description">
              <Input id="p-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
            </FormField>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={create.isPending}>
                Add
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={toDelete !== null}
        onOpenChange={(o) => !o && setToDelete(null)}
        title={`Delete purpose “${toDelete?.name}”?`}
        description="Agents can no longer request snapshots for this purpose. Existing snapshots keep their purpose."
        confirmLabel="Delete"
        variant="destructive"
        loading={remove.isPending}
        onConfirm={() =>
          toDelete &&
          remove.mutate(toDelete.slug, {
            onSuccess: () => {
              toast({ title: "Purpose deleted", variant: "success" });
              setToDelete(null);
            },
            onError: (err) =>
              toast({ title: "Could not delete", description: errorMessage(err), variant: "error" }),
          })
        }
      />
    </div>
  );
}
