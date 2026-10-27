import { SealLogo } from "@/components/SealLogo";
import { useAuth } from "@/lib/auth";
import type * as React from "react";

/** Centered card used by the public pages (login, setup, magic link). */
export function AuthLayout({
  title,
  description,
  children,
}: { title: string; description?: React.ReactNode; children: React.ReactNode }) {
  const { status } = useAuth();
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-background px-4 py-10">
      <div className="mb-6 flex items-center gap-3">
        <SealLogo size={36} />
        <div>
          <div className="text-lg font-semibold tracking-tight">Sealpod</div>
          <div className="text-xs text-muted-foreground">sealed snapshots for agents</div>
        </div>
      </div>
      <div className="w-full max-w-sm rounded-lg border bg-card p-6 shadow-sm">
        <h1 className="text-base font-semibold">{title}</h1>
        {description ? <p className="mt-1 text-sm text-muted-foreground">{description}</p> : null}
        <div className="mt-5">{children}</div>
      </div>
      {status?.version ? (
        <p className="mt-6 text-xs text-muted-foreground">Sealpod {status.version}</p>
      ) : null}
    </div>
  );
}
