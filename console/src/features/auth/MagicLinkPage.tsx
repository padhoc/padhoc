import { ErrorState, LoadingRows } from "@/components/QueryState";
import { Button } from "@/components/ui/button";
import { AuthLayout } from "@/features/auth/AuthLayout";
import { api, takeIntendedUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

/** `/login/magic?token=...` consumes the token and signs the user in. */
export function MagicLinkPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const token = params.get("token");
  // The page the sign-in link was asked from; only ever a page of a workspace here.
  const asked = params.get("next");
  const next = asked && /^\/w\/[\w/-]+$/.test(asked) && !asked.includes("//") ? asked : null;
  const [error, setError] = React.useState<unknown>(null);
  const started = React.useRef(false);

  React.useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (!token) {
      setError(new Error("This link is missing its token."));
      return;
    }
    (async () => {
      try {
        await api.post("/auth/magic-link/consume", { token }, { noRedirect: true });
        const me = await api.get<Me>("/auth/me", undefined, { noRedirect: true });
        await refresh();
        const first = me.workspaces[0];
        const intended = takeIntendedUrl();
        navigate(next ?? intended ?? (first ? `/w/${first.id}/inbox` : "/"), { replace: true });
      } catch (err) {
        setError(err);
      }
    })();
  }, [token, next, navigate, refresh]);

  return (
    <AuthLayout title="Signing you in" description="One moment while we check your magic link.">
      {error ? (
        <div className="space-y-4">
          <ErrorState error={error} title="This link did not work" />
          <Button asChild variant="outline" className="w-full">
            <Link to="/login">Back to sign in</Link>
          </Button>
        </div>
      ) : (
        <LoadingRows rows={2} />
      )}
    </AuthLayout>
  );
}
