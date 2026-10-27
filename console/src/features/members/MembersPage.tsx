import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { errorMessage } from "@/lib/api";
import { useAuth, usePermissions, useWorkspaceId } from "@/lib/auth";
import { titleCase } from "@/lib/format";
import { useAddMember, useChangeRole, useMembers, useRemoveMember } from "@/lib/queries";
import { type Member, ROLES, type Role } from "@/lib/types";
import { Plus, Trash2, Users } from "lucide-react";
import * as React from "react";

const ROLE_HELP: Record<Role, string> = {
  owner: "Everything, including members and settings",
  admin: "Manage sources, destinations, tokens and approve deliveries",
  approver: "Approve or reject deliveries; read everything",
  viewer: "Read-only",
};

export function MembersPage() {
  const ws = useWorkspaceId();
  const { me } = useAuth();
  const { canManage } = usePermissions();
  const members = useMembers(ws);
  const add = useAddMember(ws);
  const changeRole = useChangeRole(ws);
  const remove = useRemoveMember(ws);
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const [name, setName] = React.useState("");
  const [role, setRole] = React.useState<Role>("viewer");
  const [password, setPassword] = React.useState("");
  const [toRemove, setToRemove] = React.useState<Member | null>(null);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    add.mutate(
      { email, name, role, password: password || undefined },
      {
        onSuccess: (res) => {
          toast({
            title: res.created ? "User created and added" : "Member added",
            description:
              res.created && !password
                ? "No password was set; they can sign in with a magic link once e-mail is configured."
                : undefined,
            variant: "success",
          });
          setOpen(false);
          setEmail("");
          setName("");
          setRole("viewer");
          setPassword("");
        },
        onError: (err) =>
          toast({ title: "Could not add member", description: errorMessage(err), variant: "error" }),
      },
    );
  };

  return (
    <div>
      <PageHeader
        title="Members"
        description="People who can open this workspace. Owners and admins manage; approvers decide; viewers read."
        actions={
          canManage ? (
            <Button onClick={() => setOpen(true)}>
              <Plus /> Add member
            </Button>
          ) : null
        }
      />
      <QueryState query={members}>
        {(items) =>
          items.length === 0 ? (
            <EmptyState icon={Users} title="No members" />
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>E-mail</th>
                    <th>Role</th>
                    <th>Member since</th>
                    {canManage ? <th className="w-16" /> : null}
                  </tr>
                </thead>
                <tbody>
                  {items.map((m) => {
                    const isSelf = m.user_id === me?.user.id;
                    return (
                      <tr key={m.user_id}>
                        <td className="font-medium">
                          {m.name || <span className="text-muted-foreground">–</span>}
                          {isSelf ? (
                            <Badge variant="neutral" className="ml-2 font-normal">
                              you
                            </Badge>
                          ) : null}
                        </td>
                        <td>{m.email}</td>
                        <td>
                          {canManage && !isSelf ? (
                            <Select
                              value={m.role}
                              onValueChange={(value) =>
                                changeRole.mutate(
                                  { userId: m.user_id, role: value as Role },
                                  {
                                    onSuccess: () =>
                                      toast({ title: `Role changed to ${value}`, variant: "success" }),
                                    onError: (err) =>
                                      toast({
                                        title: "Could not change role",
                                        description: errorMessage(err),
                                        variant: "error",
                                      }),
                                  },
                                )
                              }
                            >
                              <SelectTrigger className="h-8 w-32" aria-label={`Role of ${m.email}`}>
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                {ROLES.map((r) => (
                                  <SelectItem key={r} value={r}>
                                    {titleCase(r)}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          ) : (
                            <Badge variant="outline">{titleCase(m.role)}</Badge>
                          )}
                        </td>
                        <td className="text-muted-foreground">
                          <RelativeTime value={m.since} />
                        </td>
                        {canManage ? (
                          <td className="text-right">
                            {!isSelf ? (
                              <Button
                                variant="ghost"
                                size="icon-sm"
                                aria-label={`Remove ${m.email}`}
                                onClick={() => setToRemove(m)}
                              >
                                <Trash2 />
                              </Button>
                            ) : null}
                          </td>
                        ) : null}
                      </tr>
                    );
                  })}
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
              <DialogTitle>Add member</DialogTitle>
              <DialogDescription>
                An existing user is added to this workspace; a new user is created. An initial password is
                only set for new users.
              </DialogDescription>
            </DialogHeader>
            <FormField id="m-email" label="E-mail" required>
              <Input
                id="m-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </FormField>
            <FormField id="m-name" label="Name">
              <Input id="m-name" value={name} onChange={(e) => setName(e.target.value)} />
            </FormField>
            <FormField id="m-role" label="Role" hint={ROLE_HELP[role]}>
              <Select value={role} onValueChange={(v) => setRole(v as Role)}>
                <SelectTrigger id="m-role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ROLES.map((r) => (
                    <SelectItem key={r} value={r}>
                      {titleCase(r)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField
              id="m-password"
              label="Initial password"
              hint="Optional; only used when the user does not exist yet."
            >
              <Input
                id="m-password"
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </FormField>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={add.isPending}>
                Add member
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={toRemove !== null}
        onOpenChange={(o) => !o && setToRemove(null)}
        title={`Remove ${toRemove?.email}?`}
        description="They lose access to this workspace immediately. Their user account is kept."
        confirmLabel="Remove"
        variant="destructive"
        loading={remove.isPending}
        onConfirm={() =>
          toRemove &&
          remove.mutate(toRemove.user_id, {
            onSuccess: () => {
              toast({ title: "Member removed", variant: "success" });
              setToRemove(null);
            },
            onError: (err) =>
              toast({ title: "Could not remove", description: errorMessage(err), variant: "error" }),
          })
        }
      />
    </div>
  );
}
