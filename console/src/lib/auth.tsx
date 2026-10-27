import { ApiError, api } from "@/lib/api";
import type { AuthStatus, Me, Role, WorkspaceSummary } from "@/lib/types";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as React from "react";
import { useParams } from "react-router-dom";

interface AuthContextValue {
  status: AuthStatus | null;
  me: Me | null;
  loading: boolean;
  error: unknown;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export const authKeys = {
  status: ["auth", "status"] as const,
  me: ["auth", "me"] as const,
};

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();

  const statusQuery = useQuery({
    queryKey: authKeys.status,
    queryFn: () => api.get<AuthStatus>("/auth/status", undefined, { noRedirect: true }),
    staleTime: 60_000,
    retry: 1,
  });

  const meQuery = useQuery({
    queryKey: authKeys.me,
    queryFn: async () => {
      try {
        return await api.get<Me>("/auth/me", undefined, { noRedirect: true });
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    staleTime: 60_000,
    retry: false,
  });

  const refresh = React.useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: authKeys.me }),
      queryClient.invalidateQueries({ queryKey: authKeys.status }),
    ]);
  }, [queryClient]);

  const logout = React.useCallback(async () => {
    try {
      await api.post("/auth/logout", {});
    } finally {
      queryClient.clear();
      window.location.assign("/login");
    }
  }, [queryClient]);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      status: statusQuery.data ?? null,
      me: meQuery.data ?? null,
      loading: statusQuery.isPending || meQuery.isPending,
      error: statusQuery.error ?? meQuery.error,
      refresh,
      logout,
    }),
    [
      statusQuery.data,
      statusQuery.isPending,
      statusQuery.error,
      meQuery.data,
      meQuery.isPending,
      meQuery.error,
      refresh,
      logout,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/** The workspace id from the `/w/:workspaceId/*` route. */
export function useWorkspaceId(): string {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  if (!workspaceId) throw new Error("useWorkspaceId used outside a workspace route");
  return workspaceId;
}

export function useCurrentWorkspace(): WorkspaceSummary | null {
  const { me } = useAuth();
  const { workspaceId } = useParams<{ workspaceId: string }>();
  return me?.workspaces.find((w) => w.id === workspaceId) ?? null;
}

export interface Permissions {
  role: Role | null;
  canManage: boolean;
  canApprove: boolean;
}

export function usePermissions(): Permissions {
  const workspace = useCurrentWorkspace();
  const role = workspace?.role ?? null;
  return {
    role,
    canManage: role === "owner" || role === "admin",
    canApprove: role === "owner" || role === "admin" || role === "approver",
  };
}
