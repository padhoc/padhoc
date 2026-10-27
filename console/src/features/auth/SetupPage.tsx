import { FormField } from "@/components/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AuthLayout } from "@/features/auth/AuthLayout";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";
import * as React from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

export function SetupPage() {
  const { status, loading, refresh } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [token, setToken] = React.useState(params.get("token") ?? "");
  const [email, setEmail] = React.useState("");
  const [name, setName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [workspaceName, setWorkspaceName] = React.useState("My workspace");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  if (!loading && status && !status.needs_setup) return <Navigate to="/login" replace />;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(
        "/auth/setup",
        { token, email, name, password, workspace_name: workspaceName },
        { noRedirect: true },
      );
      const me = await api.get<Me>("/auth/me", undefined, { noRedirect: true });
      await refresh();
      const first = me.workspaces[0];
      navigate(first ? `/w/${first.id}/inbox` : "/", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title="Set up Sealpod"
      description="Create the first administrator and workspace. The setup token is printed in the server logs."
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormField
          id="token"
          label="Setup token"
          required
          hint="From the server log line that mentions /setup?token=…"
        >
          <Input
            id="token"
            required
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="font-mono"
          />
        </FormField>
        <FormField id="email" label="E-mail" required>
          <Input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </FormField>
        <FormField id="name" label="Your name">
          <Input id="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </FormField>
        <FormField id="password" label="Password" required>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </FormField>
        <FormField id="workspace" label="Workspace name" required>
          <Input
            id="workspace"
            required
            value={workspaceName}
            onChange={(e) => setWorkspaceName(e.target.value)}
          />
        </FormField>
        {error ? (
          <p
            role="alert"
            className="animate-in rounded-lg border border-foreground/20 bg-muted/60 px-3 py-2 text-sm font-medium fade-in-0 slide-in-from-top-1 duration-200"
          >
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" loading={busy}>
          Create administrator
        </Button>
      </form>
    </AuthLayout>
  );
}
