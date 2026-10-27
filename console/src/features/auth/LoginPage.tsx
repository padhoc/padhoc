import { FormField } from "@/components/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { AuthLayout } from "@/features/auth/AuthLayout";
import { api, errorMessage, takeIntendedUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";
import * as React from "react";
import { Navigate, useNavigate } from "react-router-dom";

export function LoginPage() {
  const { me, status, loading, refresh } = useAuth();
  const navigate = useNavigate();
  const { toast } = useToast();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [magicBusy, setMagicBusy] = React.useState(false);
  const [magicSent, setMagicSent] = React.useState(false);

  if (!loading && status?.needs_setup) return <Navigate to="/setup" replace />;
  if (!loading && me) {
    const first = me.workspaces[0];
    return <Navigate to={takeIntendedUrl() ?? (first ? `/w/${first.id}/inbox` : "/")} replace />;
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/login", { email, password }, { noRedirect: true });
      const fresh = await api.get<Me>("/auth/me", undefined, { noRedirect: true });
      await refresh();
      const intended = takeIntendedUrl();
      const first = fresh.workspaces[0];
      navigate(intended ?? (first ? `/w/${first.id}/inbox` : "/"), { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const requestMagicLink = async () => {
    if (!email) {
      setError("Enter your e-mail address first.");
      return;
    }
    setMagicBusy(true);
    setError(null);
    try {
      await api.post("/auth/magic-link", { email }, { noRedirect: true });
      setMagicSent(true);
      toast({
        title: "Magic link sent",
        description: "Check your inbox for a sign-in link.",
        variant: "success",
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setMagicBusy(false);
    }
  };

  return (
    <AuthLayout title="Sign in" description="Use your Sealpod account to open the console.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormField id="email" label="E-mail" required>
          <Input
            id="email"
            type="email"
            autoComplete="username"
            autoFocus
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </FormField>
        <FormField id="password" label="Password" required>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </FormField>
        {error ? (
          <p
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
          >
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" loading={busy}>
          Sign in
        </Button>
        {status?.email_enabled ? (
          <div className="border-t pt-4 text-center">
            <p className="mb-2 text-xs text-muted-foreground">
              Or receive a one-time sign-in link by e-mail.
            </p>
            <Button
              type="button"
              variant="outline"
              className="w-full"
              loading={magicBusy}
              onClick={requestMagicLink}
              disabled={magicSent}
            >
              {magicSent ? "Link sent" : "E-mail me a magic link"}
            </Button>
          </div>
        ) : null}
      </form>
    </AuthLayout>
  );
}
