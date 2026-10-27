import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { RelativeTime } from "@/components/RelativeTime";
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
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { usePermissions, useWorkspaceId } from "@/lib/auth";
import { useCreateDeletionRequest, useDeletionRequests } from "@/lib/queries";
import { KEY_TYPES, type KeyType } from "@/lib/types";
import { Eraser, Plus } from "lucide-react";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

export function DeletionRequestsPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  const requests = useDeletionRequests(ws, canManage);
  const create = useCreateDeletionRequest(ws);
  const navigate = useNavigate();
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [key, setKey] = React.useState("");
  const [keyType, setKeyType] = React.useState<KeyType>("email");
  const [country, setCountry] = React.useState("");

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      { key, key_type: keyType, default_country: keyType === "phone" && country ? country : null },
      {
        onSuccess: (req) => {
          toast({
            title: "Deletion request accepted",
            description: "Sealpod scans every sealed snapshot in the background.",
            variant: "success",
          });
          setOpen(false);
          setKey("");
          navigate(`/w/${ws}/deletion-requests/${req.id}`);
        },
        onError: (err) =>
          toast({ title: "Could not create request", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  if (!canManage) {
    return (
      <div>
        <PageHeader title="Deletion requests" />
        <EmptyState icon={Eraser} title="Only owners and admins can see deletion requests" />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Deletion requests"
        description="Remove one person's key from every sealed snapshot. Delivered snapshots are logged; undelivered ones get a derived child without the key."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus /> New request
          </Button>
        }
      />
      <QueryState query={requests}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState
              icon={Eraser}
              title="No deletion requests yet"
              description="Create one when a person asks to be forgotten."
            />
          ) : (
            <div className="overflow-hidden rounded-lg border bg-card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Key</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Matches</th>
                    <th>Created</th>
                    <th>Completed</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <Link
                          to={`/w/${ws}/deletion-requests/${r.id}`}
                          className="font-mono text-xs text-brand-600 hover:underline"
                        >
                          {r.masked_key}
                        </Link>
                      </td>
                      <td>
                        <Badge variant="grey">{r.key_type}</Badge>
                      </td>
                      <td>
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="tabular-nums">{r.matches ? r.matches.length : "–"}</td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={r.created_at} />
                      </td>
                      <td className="text-muted-foreground">
                        <RelativeTime value={r.completed_at} />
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
              <DialogTitle>New deletion request</DialogTitle>
              <DialogDescription>
                The key is normalized the same way as snapshot keys and only stored masked; matches are
                recorded in the audit log.
              </DialogDescription>
            </DialogHeader>
            <FormField id="d-type" label="Key type">
              <Select value={keyType} onValueChange={(v) => setKeyType(v as KeyType)}>
                <SelectTrigger id="d-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {KEY_TYPES.map((t) => (
                    <SelectItem key={t} value={t}>
                      {t}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField id="d-key" label="Key" required>
              <Input
                id="d-key"
                required
                className="font-mono"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                placeholder={
                  keyType === "email"
                    ? "person@example.org"
                    : keyType === "phone"
                      ? "+31 6 1234 5678"
                      : "12345"
                }
              />
            </FormField>
            {keyType === "phone" ? (
              <FormField
                id="d-country"
                label="Default country"
                hint="ISO code used to normalize a national number."
              >
                <Input
                  id="d-country"
                  maxLength={2}
                  className="w-24 uppercase"
                  value={country}
                  onChange={(e) => setCountry(e.target.value.toUpperCase())}
                  placeholder="NL"
                />
              </FormField>
            ) : null}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="destructive" loading={create.isPending}>
                Submit request
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
