import { CopyButton } from "@/components/CopyButton";
import { FormField } from "@/components/FormField";
import { Button } from "@/components/ui/button";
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
import { useToast } from "@/components/ui/toast";
import { McpSetupPanel } from "@/features/tokens/McpSetupPanel";
import { errorMessage } from "@/lib/api";
import { useWorkspaceId } from "@/lib/auth";
import { useCreateToken, usePurposes } from "@/lib/queries";
import { useDestinations, useSources } from "@/lib/queries-data";
import type { CreatedToken, TokenKind } from "@/lib/types";
import { AlertTriangle } from "lucide-react";
import * as React from "react";

const KIND_HELP: Record<TokenKind, string> = {
  agent:
    "For an AI agent over MCP: describe, preview, snapshot, deliver. Can be limited to sources and purposes.",
  service: "For a consumer that pulls approved snapshots of one pull destination via grants.",
  admin: "For scripts that call the REST API with the rights of an admin.",
  approval:
    "For your own app's server: your people approve deliveries there and it passes their decision on. Padhoc trusts the app to say who decided.",
};

export function CreateTokenDialog({
  open,
  onOpenChange,
}: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const ws = useWorkspaceId();
  const sources = useSources(ws);
  const purposes = usePurposes(ws);
  const destinations = useDestinations(ws);
  const create = useCreateToken(ws);
  const { toast } = useToast();
  const [kind, setKind] = React.useState<TokenKind>("agent");
  const [name, setName] = React.useState("");
  const [sourceIds, setSourceIds] = React.useState<string[]>([]);
  const [purposeSlugs, setPurposeSlugs] = React.useState<string[]>([]);
  const [destinationId, setDestinationId] = React.useState("");
  const [deliverTo, setDeliverTo] = React.useState<string[]>([]);
  const [carry, setCarry] = React.useState(false);
  const [maxRows, setMaxRows] = React.useState("");
  const [expires, setExpires] = React.useState("");
  const [created, setCreated] = React.useState<CreatedToken | null>(null);

  const reset = () => {
    setKind("agent");
    setName("");
    setSourceIds([]);
    setPurposeSlugs([]);
    setDestinationId("");
    setDeliverTo([]);
    setCarry(false);
    setMaxRows("");
    setExpires("");
    setCreated(null);
  };

  const close = (o: boolean) => {
    if (!o) reset();
    onOpenChange(o);
  };

  // An agent token asks and an approval key decides; both can be limited in the same ways.
  const scoped = kind === "agent" || kind === "approval";

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        kind,
        name: name.trim(),
        source_ids: scoped && sourceIds.length ? sourceIds : null,
        purposes: scoped && purposeSlugs.length ? purposeSlugs : null,
        destination_id: kind === "service" ? destinationId || null : null,
        destination_ids: scoped && deliverTo.length ? deliverTo : null,
        carry_deliveries: kind === "agent" && carry,
        max_delivery_rows: scoped && Number(maxRows) > 0 ? Math.trunc(Number(maxRows)) : null,
        expires_at: expires ? new Date(expires).toISOString() : null,
      },
      {
        onSuccess: (t) => setCreated(t),
        onError: (err) =>
          toast({ title: "Could not create token", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  const pullDestinations = (destinations.data ?? []).filter((d) => d.type === "pull");
  const deliverable = (destinations.data ?? []).filter(
    (d) => (kind === "approval" || d.type !== "pull") && d.state !== "declined",
  );

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-w-2xl">
        {created ? (
          <div className="space-y-4">
            <DialogHeader>
              <DialogTitle>Token created</DialogTitle>
              <DialogDescription>
                Copy it now. For security Padhoc only stores a hash and cannot show it again.
              </DialogDescription>
            </DialogHeader>
            <div className="flex animate-fade-up items-center gap-2 rounded-xl border border-foreground/25 bg-muted/60 p-3">
              <code className="min-w-0 flex-1 break-all font-mono text-sm">{created.token}</code>
              <CopyButton value={created.token} label="Copy token" size="sm" />
            </div>
            <p className="flex items-start gap-2 text-xs font-medium">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{" "}
              {created.note ?? "Store this token now; it is not shown again."}
            </p>
            {created.kind === "agent" ? <McpSetupPanel token={created.token} /> : null}
            {created.kind === "approval" ? (
              <p className="text-sm text-muted-foreground">
                Keep it on your app's server, like a payment provider's secret key. Never give it to an agent
                or put it where one can read it: whoever holds it can approve deliveries.
              </p>
            ) : null}
            <DialogFooter>
              <Button onClick={() => close(false)}>Done</Button>
            </DialogFooter>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Create token</DialogTitle>
              <DialogDescription>{KIND_HELP[kind]}</DialogDescription>
            </DialogHeader>
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="tk-kind" label="Kind">
                <Select value={kind} onValueChange={(v) => setKind(v as TokenKind)}>
                  <SelectTrigger id="tk-kind">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="agent">Agent (MCP)</SelectItem>
                    <SelectItem value="approval">Approval key (your app)</SelectItem>
                    <SelectItem value="service">Service (pull)</SelectItem>
                    <SelectItem value="admin">Admin (REST)</SelectItem>
                  </SelectContent>
                </Select>
              </FormField>
              <FormField id="tk-name" label="Name" required>
                <Input
                  id="tk-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={kind === "approval" ? "The name people know your app by" : "marketing-agent"}
                />
              </FormField>
            </div>

            {scoped ? (
              <>
                <fieldset>
                  <legend className="mb-1.5 text-sm font-medium">Limit to sources</legend>
                  <p className="mb-2 text-xs text-muted-foreground">None selected means every source.</p>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {(sources.data ?? []).map((s) => (
                      <label key={s.id} className="flex items-center gap-2 text-sm">
                        <Checkbox
                          checked={sourceIds.includes(s.id)}
                          onCheckedChange={(v) =>
                            setSourceIds((prev) => (v ? [...prev, s.id] : prev.filter((x) => x !== s.id)))
                          }
                        />
                        {s.name}
                      </label>
                    ))}
                  </div>
                </fieldset>
                <fieldset>
                  <legend className="mb-1.5 text-sm font-medium">Limit to purposes</legend>
                  <p className="mb-2 text-xs text-muted-foreground">None selected means every purpose.</p>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {(purposes.data ?? []).map((p) => (
                      <label key={p.slug} className="flex items-center gap-2 text-sm">
                        <Checkbox
                          checked={purposeSlugs.includes(p.slug)}
                          onCheckedChange={(v) =>
                            setPurposeSlugs((prev) =>
                              v ? [...prev, p.slug] : prev.filter((x) => x !== p.slug),
                            )
                          }
                        />
                        {p.name}
                      </label>
                    ))}
                  </div>
                </fieldset>
                <fieldset>
                  <legend className="mb-1.5 text-sm font-medium">Limit to destinations</legend>
                  <p className="mb-2 text-xs text-muted-foreground">
                    {kind === "approval"
                      ? "Whose deliveries it may decide on. None selected means every destination."
                      : "Where it may ask to deliver. None selected means every destination."}
                  </p>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {deliverable.map((d) => (
                      <label key={d.id} className="flex items-center gap-2 text-sm">
                        <Checkbox
                          checked={deliverTo.includes(d.id)}
                          onCheckedChange={(v) =>
                            setDeliverTo((prev) => (v ? [...prev, d.id] : prev.filter((x) => x !== d.id)))
                          }
                        />
                        {d.name}
                        {d.state === "proposed" ? (
                          <span className="text-xs text-muted-foreground">(proposed)</span>
                        ) : null}
                      </label>
                    ))}
                  </div>
                </fieldset>
                <div className="grid gap-4 sm:grid-cols-2">
                  {kind === "agent" ? (
                    <label className="flex items-start gap-2 text-sm">
                      <Checkbox
                        checked={carry}
                        onCheckedChange={(v) => setCarry(v === true)}
                        className="mt-0.5"
                      />
                      <span>
                        <span className="font-medium">May carry approved files itself</span>
                        <span className="block text-xs text-muted-foreground">
                          Needed for destinations carried by an agent: it fetches each approved file once,
                          with a grant that works for minutes. Rows still never reach the model.
                        </span>
                      </span>
                    </label>
                  ) : null}
                  <FormField
                    id="tk-maxrows"
                    label="Rows per delivery"
                    hint={
                      kind === "approval"
                        ? "Optional. A larger file is still shown in your app, and approved in Padhoc."
                        : "Optional. Empty means no limit."
                    }
                  >
                    <Input
                      id="tk-maxrows"
                      type="number"
                      min={1}
                      value={maxRows}
                      onChange={(e) => setMaxRows(e.target.value)}
                      className="max-w-40"
                    />
                  </FormField>
                </div>
              </>
            ) : null}

            {kind === "service" ? (
              <FormField
                id="tk-dest"
                label="Pull destination"
                required
                hint={
                  pullDestinations.length
                    ? "The token can only fetch grants of this destination."
                    : "Create a pull destination first."
                }
              >
                <Select value={destinationId} onValueChange={setDestinationId}>
                  <SelectTrigger id="tk-dest">
                    <SelectValue placeholder="Choose a pull destination" />
                  </SelectTrigger>
                  <SelectContent>
                    {pullDestinations.map((d) => (
                      <SelectItem key={d.id} value={d.id}>
                        {d.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            ) : null}

            <FormField
              id="tk-expires"
              label="Expires"
              hint="Optional. Empty means the token does not expire."
            >
              <Input
                id="tk-expires"
                type="datetime-local"
                value={expires}
                onChange={(e) => setExpires(e.target.value)}
                className="max-w-xs"
              />
            </FormField>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => close(false)}>
                Cancel
              </Button>
              <Button
                type="submit"
                loading={create.isPending}
                disabled={kind === "service" && !destinationId}
              >
                Create token
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
