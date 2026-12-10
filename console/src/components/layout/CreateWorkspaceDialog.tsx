import { FormField } from "@/components/FormField";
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
import { useCreateWorkspace } from "@/lib/queries";
import * as React from "react";
import { useNavigate } from "react-router-dom";

/** Asks for a name, creates the workspace and opens it. The caller becomes its owner. */
export function CreateWorkspaceDialog({
  open,
  onOpenChange,
}: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const create = useCreateWorkspace();
  const navigate = useNavigate();
  const { toast } = useToast();
  const [name, setName] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);

  const close = (next: boolean) => {
    if (!next) {
      setName("");
      setError(null);
      create.reset();
    }
    onOpenChange(next);
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Give the workspace a name.");
      return;
    }
    setError(null);
    create.mutate(
      { name: trimmed },
      {
        onSuccess: (workspace) => {
          close(false);
          toast({
            title: `${workspace.name} created`,
            description: "You are its owner. Connect a source to get started.",
            variant: "success",
          });
          navigate(`/w/${workspace.id}/sources`);
        },
        onError: (err) => setError(errorMessage(err)),
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-w-md">
        <form onSubmit={submit} className="space-y-5" noValidate>
          <DialogHeader>
            <DialogTitle>New workspace</DialogTitle>
            <DialogDescription>
              A workspace has its own sources, destinations, members, tokens and keys. Nothing is shared with
              your other workspaces.
            </DialogDescription>
          </DialogHeader>
          <FormField id="new-workspace-name" label="Name" required error={error}>
            <Input
              id="new-workspace-name"
              autoFocus
              required
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Marketing"
              autoComplete="off"
            />
          </FormField>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => close(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={create.isPending}>
              Create workspace
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
