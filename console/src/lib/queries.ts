import { api, wsPath } from "@/lib/api";
import type {
  ApiToken,
  AuditPage,
  Channel,
  ChannelType,
  CreatedToken,
  DeletionRequest,
  Inbox,
  KeyType,
  ListResponse,
  Me,
  Member,
  NotificationPreferences,
  Policy,
  PublicKey,
  Purpose,
  Role,
  TokenKind,
  Workspace,
  WorkspaceSummary,
  WorkspaceUser,
} from "@/lib/types";
/**
 * Query and mutation hooks for workspace administration resources:
 * workspace, members, tokens, purposes, audit, inbox, notification preferences,
 * channels and deletion requests. Data resources live in `queries-data.ts`.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export const keys = {
  workspace: (ws: string) => ["ws", ws] as const,
  publicKey: (ws: string) => ["ws", ws, "public-key"] as const,
  members: (ws: string) => ["ws", ws, "members"] as const,
  user: (ws: string, id: string) => ["ws", ws, "users", id] as const,
  tokens: (ws: string) => ["ws", ws, "tokens"] as const,
  purposes: (ws: string) => ["ws", ws, "purposes"] as const,
  audit: (ws: string, filters: object) => ["ws", ws, "audit", filters] as const,
  inbox: (ws: string) => ["ws", ws, "inbox"] as const,
  preferences: (ws: string) => ["ws", ws, "notification-preferences"] as const,
  channels: (ws: string) => ["ws", ws, "channels"] as const,
  deletionRequests: (ws: string) => ["ws", ws, "deletion-requests"] as const,
  deletionRequest: (ws: string, id: string) => ["ws", ws, "deletion-requests", id] as const,
};

// --- workspace ---------------------------------------------------------------------------------

export function useWorkspace(ws: string) {
  return useQuery({ queryKey: keys.workspace(ws), queryFn: () => api.get<Workspace>(wsPath(ws)) });
}

export function usePublicKey(ws: string) {
  return useQuery({
    queryKey: keys.publicKey(ws),
    queryFn: () => api.get<PublicKey>(wsPath(ws, "/public-key")),
  });
}

/** Creates a workspace owned by the caller. Puts it in the cached `me` before anyone navigates
 * to it: the shell sends you back to your first workspace when it does not know the id. */
export function useCreateWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string }) => api.post<WorkspaceSummary>("/workspaces", body),
    onSuccess: (created) => {
      qc.setQueryData<Me | null>(["auth", "me"], (me) =>
        me && !me.workspaces.some((w) => w.id === created.id)
          ? { ...me, workspaces: [...me.workspaces, created] }
          : me,
      );
      qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });
}

export function useUpdateWorkspace(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name?: string; settings?: Partial<Record<keyof Policy, number | null>> }) =>
      api.patch<Workspace>(wsPath(ws), body),
    onSuccess: (data) => {
      qc.setQueryData(keys.workspace(ws), data);
      qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });
}

// --- members -----------------------------------------------------------------------------------

export function useMembers(ws: string) {
  return useQuery({
    queryKey: keys.members(ws),
    queryFn: () => api.get<ListResponse<Member>>(wsPath(ws, "/members")),
    select: (d) => d.items,
  });
}

export function useWorkspaceUser(ws: string, userId: string | null | undefined) {
  return useQuery({
    queryKey: keys.user(ws, userId ?? ""),
    queryFn: () => api.get<WorkspaceUser>(wsPath(ws, `/users/${userId}`)),
    enabled: Boolean(userId),
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useAddMember(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; name?: string; role: Role; password?: string }) =>
      api.post<{ user_id: string; email: string; role: Role; created: boolean }>(
        wsPath(ws, "/members"),
        body,
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members(ws) }),
  });
}

export function useChangeRole(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) =>
      api.patch<{ user_id: string; role: Role }>(wsPath(ws, `/members/${userId}`), { role }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.members(ws) });
      qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });
}

export function useRemoveMember(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) => api.delete<{ ok: boolean }>(wsPath(ws, `/members/${userId}`)),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members(ws) }),
  });
}

// --- tokens ------------------------------------------------------------------------------------

export function useTokens(ws: string, enabled = true) {
  return useQuery({
    queryKey: keys.tokens(ws),
    queryFn: () => api.get<ListResponse<ApiToken>>(wsPath(ws, "/tokens")),
    select: (d) => d.items,
    enabled,
  });
}

export interface TokenCreateBody {
  kind: TokenKind;
  name: string;
  source_ids?: string[] | null;
  purposes?: string[] | null;
  destination_id?: string | null;
  expires_at?: string | null;
  destination_ids?: string[] | null;
  carry_deliveries?: boolean;
  max_delivery_rows?: number | null;
}

export function useCreateToken(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TokenCreateBody) => api.post<CreatedToken>(wsPath(ws, "/tokens"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.tokens(ws) }),
  });
}

export function useRevokeToken(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (tokenId: string) => api.delete<ApiToken>(wsPath(ws, `/tokens/${tokenId}`)),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.tokens(ws) }),
  });
}

// --- purposes ----------------------------------------------------------------------------------

export function usePurposes(ws: string) {
  return useQuery({
    queryKey: keys.purposes(ws),
    queryFn: () => api.get<ListResponse<Purpose>>(wsPath(ws, "/purposes")),
    select: (d) => d.items,
    staleTime: 60_000,
  });
}

export function useCreatePurpose(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { slug: string; name: string; description?: string | null }) =>
      api.post<Purpose>(wsPath(ws, "/purposes"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.purposes(ws) }),
  });
}

export function useDeletePurpose(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (slug: string) =>
      api.delete<{ ok: boolean }>(wsPath(ws, `/purposes/${encodeURIComponent(slug)}`)),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.purposes(ws) }),
  });
}

// --- audit -------------------------------------------------------------------------------------

export interface AuditFilters {
  action?: string;
  object_type?: string;
  object_id?: string;
  before_id?: string;
  limit?: string;
}

export function fetchAudit(ws: string, filters: AuditFilters) {
  return api.get<AuditPage>(wsPath(ws, "/audit"), { limit: 50, ...filters });
}

export function useAudit(ws: string, filters: AuditFilters) {
  return useQuery({ queryKey: keys.audit(ws, filters), queryFn: () => fetchAudit(ws, filters) });
}

// --- inbox & notifications -----------------------------------------------------------------------

export function useInbox(ws: string, options?: { pollMs?: number; enabled?: boolean }) {
  return useQuery({
    queryKey: keys.inbox(ws),
    queryFn: () => api.get<Inbox>(wsPath(ws, "/inbox"), { limit: 100 }),
    refetchInterval: options?.pollMs ?? 30_000,
    refetchIntervalInBackground: false,
    enabled: options?.enabled ?? true,
  });
}

export function useMarkRead(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: string[]) =>
      api.post<{ marked: number }>(wsPath(ws, "/inbox/read"), ids ? { ids } : {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.inbox(ws) }),
  });
}

export function usePreferences(ws: string) {
  return useQuery({
    queryKey: keys.preferences(ws),
    queryFn: () => api.get<NotificationPreferences>(wsPath(ws, "/notification-preferences")),
  });
}

export function useSetPreferences(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (preferences: Record<string, string[]>) =>
      api.put<NotificationPreferences>(wsPath(ws, "/notification-preferences"), { preferences }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.preferences(ws) }),
  });
}

// --- channels ----------------------------------------------------------------------------------

export function useChannels(ws: string, enabled = true) {
  return useQuery({
    queryKey: keys.channels(ws),
    queryFn: () => api.get<ListResponse<Channel>>(wsPath(ws, "/channels")),
    select: (d) => d.items,
    enabled,
  });
}

export function useCreateChannel(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      type: ChannelType;
      name?: string;
      url: string;
      secret?: string | null;
      types?: string[] | null;
    }) => api.post<Channel>(wsPath(ws, "/channels"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.channels(ws) }),
  });
}

export function useDeleteChannel(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (channelId: string) => api.delete<{ ok: boolean }>(wsPath(ws, `/channels/${channelId}`)),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.channels(ws) }),
  });
}

// --- deletion requests -------------------------------------------------------------------------

export function useDeletionRequests(ws: string, enabled = true) {
  return useQuery({
    queryKey: keys.deletionRequests(ws),
    queryFn: () => api.get<ListResponse<DeletionRequest>>(wsPath(ws, "/deletion-requests")),
    select: (d) => d.items,
    enabled,
    refetchInterval: (query) =>
      query.state.data?.items.some((r) => r.status !== "done" && r.status !== "failed") ? 5_000 : false,
  });
}

export function useDeletionRequest(ws: string, id: string) {
  return useQuery({
    queryKey: keys.deletionRequest(ws, id),
    queryFn: () => api.get<DeletionRequest>(wsPath(ws, `/deletion-requests/${id}`)),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s && s !== "done" && s !== "failed" ? 3_000 : false;
    },
  });
}

export function useCreateDeletionRequest(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { key: string; key_type: KeyType; default_country?: string | null }) =>
      api.post<DeletionRequest>(wsPath(ws, "/deletion-requests"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.deletionRequests(ws) }),
  });
}
