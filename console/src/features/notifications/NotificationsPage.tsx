import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { QueryState } from "@/components/QueryState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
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
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { useAuth, usePermissions, useWorkspaceId } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import {
  useChannels,
  useCreateChannel,
  useDeleteChannel,
  usePreferences,
  useSetPreferences,
} from "@/lib/queries";
import { type Channel, type ChannelType, NOTIFICATION_TYPES } from "@/lib/types";
import { BellRing, Plus, Trash2 } from "lucide-react";
import * as React from "react";

const TYPE_HELP: Record<string, string> = {
  approval_requested: "A delivery is waiting for a human decision",
  approval_decided: "A person approved or rejected a delivery",
  delivery_delivered: "A list left Padhoc for a destination",
  delivery_failed: "A delivery could not be completed",
  snapshot_failed: "A snapshot query failed or was rejected while running",
  snapshot_expiring: "A snapshot's data is about to be deleted",
  deletion_request_completed: "A deletion request was processed",
  destination_proposed: "An agent proposed a destination for an admin to activate",
  segment_proposed: "An agent proposed a segment for an admin to publish",
  rule_approvals_digest: "Once a day: the deliveries approval rules approved",
};

export function NotificationsPage() {
  const ws = useWorkspaceId();
  const { canManage } = usePermissions();
  return (
    <div className="space-y-6">
      <PageHeader
        title="Notifications"
        description="Where Padhoc sends what. The inbox always works; e-mail, Slack and webhooks are extra."
      />
      <PreferencesCard ws={ws} />
      {canManage ? <ChannelsCard ws={ws} /> : null}
    </div>
  );
}

function PreferencesCard({ ws }: { ws: string }) {
  const { status } = useAuth();
  const prefs = usePreferences(ws);
  const save = useSetPreferences(ws);
  const { toast } = useToast();
  const emailEnabled = prefs.data?.email_enabled ?? status?.email_enabled ?? false;

  const toggle = (type: string, on: boolean) => {
    const current = prefs.data?.preferences ?? {};
    const next: Record<string, string[]> = { ...current };
    const channels = new Set(next[type] ?? []);
    if (on) channels.add("email");
    else channels.delete("email");
    next[type] = [...channels];
    save.mutate(next, {
      onError: (err) =>
        toast({ title: "Could not save preferences", description: errorMessage(err), variant: "error" }),
    });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>My e-mail preferences</CardTitle>
        <CardDescription>
          Per event type, whether you also want an e-mail. Inbox notifications are always kept.
          {!emailEnabled ? (
            <span className="mt-2 block rounded-lg border border-dashed border-foreground/30 px-3 py-2 text-foreground">
              E-mail is not configured on this server; these settings take effect once SMTP is set up.
            </span>
          ) : null}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <QueryState query={prefs} rows={6}>
          {(data) => (
            <ul className="divide-y">
              {/* Some events only go to channels; the server leaves those out of a person's preferences. */}
              {NOTIFICATION_TYPES.filter((type) => type in data.preferences).map((type) => {
                const on = (data.preferences[type] ?? []).includes("email");
                return (
                  <li key={type} className="flex items-center justify-between gap-4 py-2.5">
                    <div>
                      <div className="text-sm font-medium">{titleCase(type)}</div>
                      <div className="text-xs text-muted-foreground">{TYPE_HELP[type]}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">E-mail</span>
                      <Switch
                        checked={on}
                        onCheckedChange={(v) => toggle(type, v)}
                        aria-label={`E-mail for ${titleCase(type)}`}
                        disabled={save.isPending}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </QueryState>
      </CardContent>
    </Card>
  );
}

function ChannelsCard({ ws }: { ws: string }) {
  const channels = useChannels(ws);
  const create = useCreateChannel(ws);
  const remove = useDeleteChannel(ws);
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [type, setType] = React.useState<ChannelType>("slack");
  const [name, setName] = React.useState("");
  const [url, setUrl] = React.useState("");
  const [secret, setSecret] = React.useState("");
  const [types, setTypes] = React.useState<string[]>([]);
  const [toDelete, setToDelete] = React.useState<Channel | null>(null);

  const reset = () => {
    setType("slack");
    setName("");
    setUrl("");
    setSecret("");
    setTypes([]);
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        type,
        name,
        url,
        secret: type === "webhook" && secret ? secret : null,
        types: types.length ? types : null,
      },
      {
        onSuccess: () => {
          toast({ title: "Channel added", variant: "success" });
          setOpen(false);
          reset();
        },
        onError: (err) =>
          toast({ title: "Could not add channel", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div className="space-y-1">
          <CardTitle>Workspace channels</CardTitle>
          <CardDescription>
            Slack incoming webhooks and signed webhooks receive every event, or only the types you pick.
          </CardDescription>
        </div>
        <Button size="sm" onClick={() => setOpen(true)}>
          <Plus /> Add channel
        </Button>
      </CardHeader>
      <CardContent>
        <QueryState query={channels} rows={2}>
          {(items) =>
            items.length === 0 ? (
              <EmptyState
                icon={BellRing}
                title="No channels"
                description="Add a Slack webhook to get approval requests in a channel."
              />
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Name</th>
                    <th>URL</th>
                    <th>Events</th>
                    <th className="w-12" />
                  </tr>
                </thead>
                <tbody>
                  {items.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <Badge variant="outline">{c.type}</Badge>
                      </td>
                      <td className="font-medium">{c.name || "–"}</td>
                      <td className="max-w-xs truncate font-mono text-xs text-muted-foreground">
                        {typeof c.config.url === "string" ? c.config.url : "(hidden)"}
                      </td>
                      <td className="text-xs text-muted-foreground">
                        {c.types?.length ? c.types.map(titleCase).join(", ") : "All"}
                      </td>
                      <td className="text-right">
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label="Delete channel"
                          onClick={() => setToDelete(c)}
                        >
                          <Trash2 />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          }
        </QueryState>
      </CardContent>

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
              <DialogTitle>Add channel</DialogTitle>
              <DialogDescription>
                Slack uses an incoming-webhook URL. A signed webhook receives JSON with an HMAC signature.
              </DialogDescription>
            </DialogHeader>
            <FormField id="c-type" label="Type">
              <Select value={type} onValueChange={(v) => setType(v as ChannelType)}>
                <SelectTrigger id="c-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="slack">Slack webhook</SelectItem>
                  <SelectItem value="webhook">Signed webhook</SelectItem>
                </SelectContent>
              </Select>
            </FormField>
            <FormField id="c-name" label="Name">
              <Input
                id="c-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="#padhoc-approvals"
              />
            </FormField>
            <FormField id="c-url" label="URL" required>
              <Input
                id="c-url"
                type="url"
                required
                className="font-mono text-xs"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://hooks.slack.com/services/…"
              />
            </FormField>
            {type === "webhook" ? (
              <FormField
                id="c-secret"
                label="Signing secret"
                hint="Used to compute the HMAC signature header; stored encrypted."
              >
                <Input
                  id="c-secret"
                  type="password"
                  autoComplete="off"
                  className="font-mono text-xs"
                  value={secret}
                  onChange={(e) => setSecret(e.target.value)}
                />
              </FormField>
            ) : null}
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Only these events</legend>
              <p className="text-xs text-muted-foreground">Leave all unchecked to receive every event.</p>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {NOTIFICATION_TYPES.map((t) => (
                  <label key={t} className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={types.includes(t)}
                      onCheckedChange={(v) =>
                        setTypes((prev) => (v ? [...prev, t] : prev.filter((x) => x !== t)))
                      }
                    />
                    {titleCase(t)}
                  </label>
                ))}
              </div>
            </fieldset>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={create.isPending}>
                Add channel
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={toDelete !== null}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete this channel?"
        description="It stops receiving notifications immediately."
        confirmLabel="Delete"
        variant="destructive"
        loading={remove.isPending}
        onConfirm={() =>
          toDelete &&
          remove.mutate(toDelete.id, {
            onSuccess: () => {
              toast({ title: "Channel deleted", variant: "success" });
              setToDelete(null);
            },
            onError: (err) =>
              toast({ title: "Could not delete", description: errorMessage(err), variant: "error" }),
          })
        }
      />
    </Card>
  );
}
