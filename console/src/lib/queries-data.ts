import { api, wsPath } from "@/lib/api";
import type {
  Approval,
  ApprovalDetail,
  ApprovalStatus,
  AutoApproveRule,
  Catalog,
  CatalogVersion,
  CatalogVersionDetail,
  ConnectionBody,
  ConnectionTestResult,
  Delivery,
  DeliveryStatus,
  Destination,
  DestinationType,
  KeyType,
  ListResponse,
  SegmentProposal,
  Snapshot,
  SnapshotSummary,
  Source,
  SourceDescription,
  Template,
  TemplateDetail,
} from "@/lib/types";
/**
 * Query and mutation hooks for data resources: templates & catalogs, sources, destinations,
 * snapshots, deliveries and approvals.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export const dataKeys = {
  templates: (ws: string) => ["ws", ws, "templates"] as const,
  template: (ws: string, id: string) => ["ws", ws, "templates", id] as const,
  catalog: (ws: string, id: string) => ["ws", ws, "catalogs", id] as const,
  sources: (ws: string) => ["ws", ws, "sources"] as const,
  source: (ws: string, id: string) => ["ws", ws, "sources", id] as const,
  describe: (ws: string, id: string) => ["ws", ws, "sources", id, "describe"] as const,
  destinations: (ws: string) => ["ws", ws, "destinations"] as const,
  destination: (ws: string, id: string) => ["ws", ws, "destinations", id] as const,
  snapshots: (ws: string, filters: object) => ["ws", ws, "snapshots", filters] as const,
  snapshot: (ws: string, id: string, manifest: boolean) => ["ws", ws, "snapshots", id, { manifest }] as const,
  deliveries: (ws: string, filters: Record<string, string | undefined>) =>
    ["ws", ws, "deliveries", filters] as const,
  delivery: (ws: string, id: string) => ["ws", ws, "deliveries", id] as const,
  approvals: (ws: string, status: string) => ["ws", ws, "approvals", status] as const,
  approval: (ws: string, id: string) => ["ws", ws, "approvals", id] as const,
  segmentProposals: (ws: string, templateId: string) =>
    ["ws", ws, "templates", templateId, "segment-proposals"] as const,
};

// --- segments agents proposed (ADR 0013) ---------------------------------------------------------

export function useSegmentProposals(ws: string, templateId: string) {
  return useQuery({
    queryKey: dataKeys.segmentProposals(ws, templateId),
    queryFn: async () =>
      (
        await api.get<ListResponse<SegmentProposal>>(wsPath(ws, "/segments/proposals"), {
          template_id: templateId,
        })
      ).items,
  });
}

export function useDecideSegmentProposal(ws: string, templateId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, accept, comment }: { id: string; accept: boolean; comment?: string }) =>
      api.post<SegmentProposal>(wsPath(ws, `/segments/proposals/${id}/${accept ? "accept" : "decline"}`), {
        comment: comment || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: dataKeys.segmentProposals(ws, templateId) });
      qc.invalidateQueries({ queryKey: dataKeys.template(ws, templateId) });
    },
  });
}

// --- templates & catalogs ----------------------------------------------------------------------

export function useTemplates(ws: string) {
  return useQuery({
    queryKey: dataKeys.templates(ws),
    queryFn: () => api.get<ListResponse<Template>>(wsPath(ws, "/templates")),
    select: (d) => d.items,
  });
}

export function useTemplate(ws: string, id: string) {
  return useQuery({
    queryKey: dataKeys.template(ws, id),
    queryFn: () => api.get<TemplateDetail>(wsPath(ws, `/templates/${id}`)),
  });
}

export function useCreateTemplate(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      name: string;
      slug?: string | null;
      description?: string | null;
      views_schema?: string;
    }) => api.post<Template>(wsPath(ws, "/templates"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: dataKeys.templates(ws) }),
  });
}

export function useUpdateTemplate(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name?: string; description?: string | null; views_sql?: string | null }) =>
      api.patch<Template>(wsPath(ws, `/templates/${id}`), body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: dataKeys.template(ws, id) });
      qc.invalidateQueries({ queryKey: dataKeys.templates(ws) });
    },
  });
}

export function useCatalogVersion(ws: string, versionId: string | null | undefined) {
  return useQuery({
    queryKey: dataKeys.catalog(ws, versionId ?? ""),
    queryFn: () => api.get<CatalogVersionDetail>(wsPath(ws, `/catalogs/${versionId}`)),
    enabled: Boolean(versionId),
  });
}

export function useCreateCatalogDraft(ws: string, templateId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      yaml?: string;
      catalog?: Catalog;
      from_source_id?: string;
      notes?: string | null;
    }) => api.post<CatalogVersionDetail>(wsPath(ws, `/templates/${templateId}/catalogs`), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: dataKeys.template(ws, templateId) }),
  });
}

export function useUpdateCatalogDraft(ws: string, templateId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ versionId, ...body }: { versionId: string; yaml?: string; notes?: string | null }) =>
      api.put<CatalogVersionDetail>(wsPath(ws, `/catalogs/${versionId}`), body),
    onSuccess: (data) => {
      qc.setQueryData(dataKeys.catalog(ws, data.id), data);
      qc.invalidateQueries({ queryKey: dataKeys.template(ws, templateId) });
    },
  });
}

export function usePublishCatalog(ws: string, templateId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (versionId: string) =>
      api.post<CatalogVersion>(wsPath(ws, `/catalogs/${versionId}/publish`), {}),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: dataKeys.catalog(ws, data.id) });
      qc.invalidateQueries({ queryKey: dataKeys.template(ws, templateId) });
      qc.invalidateQueries({ queryKey: dataKeys.templates(ws) });
    },
  });
}

// --- sources -----------------------------------------------------------------------------------

export function useSources(ws: string) {
  return useQuery({
    queryKey: dataKeys.sources(ws),
    queryFn: () => api.get<ListResponse<Source>>(wsPath(ws, "/sources")),
    select: (d) => d.items,
    staleTime: 30_000,
  });
}

export function useSource(ws: string, id: string) {
  return useQuery({
    queryKey: dataKeys.source(ws, id),
    queryFn: () => api.get<Source>(wsPath(ws, `/sources/${id}`)),
  });
}

export function useSourceDescription(ws: string, id: string, enabled = true) {
  return useQuery({
    queryKey: dataKeys.describe(ws, id),
    // as_agent: what a token gets. Without it, a person is also shown the SQL instructions.
    queryFn: () => api.get<SourceDescription>(wsPath(ws, `/sources/${id}/describe`), { as_agent: true }),
    enabled,
    retry: false,
  });
}

export interface SourceCreateBody {
  template_id: string;
  name: string;
  slug?: string | null;
  connection: ConnectionBody;
  key_column: string;
  key_type: KeyType;
  default_country?: string | null;
  max_rows?: number | null;
  statement_timeout_ms?: number | null;
  default_ttl_days?: number | null;
  agent_sql?: boolean;
}

export type SourceUpdateBody = Partial<Omit<SourceCreateBody, "template_id" | "slug">> & {
  enabled?: boolean;
};

export function useCreateSource(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SourceCreateBody) => api.post<Source>(wsPath(ws, "/sources"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: dataKeys.sources(ws) }),
  });
}

export function useUpdateSource(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SourceUpdateBody) => api.patch<Source>(wsPath(ws, `/sources/${id}`), body),
    onSuccess: (data) => {
      qc.setQueryData(dataKeys.source(ws, id), data);
      qc.invalidateQueries({ queryKey: dataKeys.sources(ws) });
      qc.invalidateQueries({ queryKey: dataKeys.describe(ws, id) });
    },
  });
}

export function useTestConnection(ws: string) {
  return useMutation({
    mutationFn: (body: { connection: ConnectionBody; statement_timeout_ms?: number }) =>
      api.post<ConnectionTestResult>(wsPath(ws, "/sources/test-connection"), body),
  });
}

export function useTestSource(ws: string, id: string) {
  return useMutation({
    mutationFn: () => api.post<ConnectionTestResult>(wsPath(ws, `/sources/${id}/test`), {}),
  });
}

// --- destinations ------------------------------------------------------------------------------

export function useDestinations(ws: string) {
  return useQuery({
    queryKey: dataKeys.destinations(ws),
    queryFn: () => api.get<ListResponse<Destination>>(wsPath(ws, "/destinations")),
    select: (d) => d.items,
    staleTime: 30_000,
  });
}

export function useDestination(ws: string, id: string) {
  return useQuery({
    queryKey: dataKeys.destination(ws, id),
    queryFn: () => api.get<Destination>(wsPath(ws, `/destinations/${id}`)),
  });
}

export interface DestinationBody {
  name?: string;
  slug?: string | null;
  type?: DestinationType;
  config?: Record<string, unknown> | null;
  credentials?: Record<string, unknown> | null;
  accepted_key_types?: KeyType[] | null;
  attribute_mapping?: Record<string, string> | null;
  auto_approve?: AutoApproveRule[] | null;
  enabled?: boolean | null;
}

export function useCreateDestination(ws: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: DestinationBody & { name: string; type: DestinationType }) =>
      api.post<Destination>(wsPath(ws, "/destinations"), body),
    onSuccess: () => qc.invalidateQueries({ queryKey: dataKeys.destinations(ws) }),
  });
}

export function useUpdateDestination(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: DestinationBody) => api.patch<Destination>(wsPath(ws, `/destinations/${id}`), body),
    onSuccess: (data) => {
      qc.setQueryData(dataKeys.destination(ws, id), data);
      qc.invalidateQueries({ queryKey: dataKeys.destinations(ws) });
    },
  });
}

/** Activate or decline a destination an agent proposed: only owners and admins decide where data may go. */
export function useDecideDestination(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (activate: boolean) =>
      api.post<Destination>(wsPath(ws, `/destinations/${id}/${activate ? "activate" : "decline"}`), {}),
    onSuccess: (data) => {
      qc.setQueryData(dataKeys.destination(ws, id), data);
      qc.invalidateQueries({ queryKey: dataKeys.destinations(ws) });
    },
  });
}

export function useRotateFeedSecret(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<Destination>(wsPath(ws, `/destinations/${id}/feed-secret`), {}),
    onSuccess: (data) => {
      qc.setQueryData(dataKeys.destination(ws, id), data);
    },
  });
}

// --- snapshots ---------------------------------------------------------------------------------

export interface SnapshotFilters {
  status?: string;
  purpose?: string;
  source_id?: string;
}

export function useSnapshots(ws: string, filters: SnapshotFilters) {
  return useQuery({
    queryKey: dataKeys.snapshots(ws, filters),
    queryFn: () =>
      api.get<ListResponse<SnapshotSummary>>(wsPath(ws, "/snapshots"), { limit: 200, ...filters }),
    select: (d) => d.items,
    refetchInterval: (query) =>
      query.state.data?.items.some((s) => s.status === "queued" || s.status === "running") ? 5_000 : false,
  });
}

export function useSnapshot(ws: string, id: string, includeManifest = false) {
  return useQuery({
    queryKey: dataKeys.snapshot(ws, id, includeManifest),
    queryFn: () =>
      api.get<Snapshot>(
        wsPath(ws, `/snapshots/${id}`),
        includeManifest ? { include_manifest: true } : undefined,
      ),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s === "queued" || s === "running" ? 3_000 : false;
    },
  });
}

// --- deliveries --------------------------------------------------------------------------------

export function useDeliveries(
  ws: string,
  filters: { status?: DeliveryStatus | string; snapshot_id?: string },
) {
  return useQuery({
    queryKey: dataKeys.deliveries(ws, filters),
    queryFn: () => api.get<ListResponse<Delivery>>(wsPath(ws, "/deliveries"), { limit: 200, ...filters }),
    select: (d) => d.items,
  });
}

export function useDelivery(ws: string, id: string) {
  return useQuery({
    queryKey: dataKeys.delivery(ws, id),
    queryFn: () => api.get<Delivery>(wsPath(ws, `/deliveries/${id}`)),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s === "approved" || s === "queued" || s === "delivering" ? 3_000 : false;
    },
  });
}

// --- approvals ---------------------------------------------------------------------------------

export function useApprovals(ws: string, status: ApprovalStatus | string) {
  return useQuery({
    queryKey: dataKeys.approvals(ws, status),
    queryFn: () => api.get<ListResponse<ApprovalDetail>>(wsPath(ws, "/approvals"), { status, limit: 200 }),
    select: (d) => d.items,
  });
}

export function useApproval(ws: string, id: string) {
  return useQuery({
    queryKey: dataKeys.approval(ws, id),
    queryFn: () => api.get<ApprovalDetail>(wsPath(ws, `/approvals/${id}`)),
  });
}

export function useDecideApproval(ws: string, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ approve, comment }: { approve: boolean; comment?: string }) =>
      api.post<{ approval: Approval; delivery_status: DeliveryStatus }>(
        wsPath(ws, `/approvals/${id}/${approve ? "approve" : "reject"}`),
        comment ? { comment } : {},
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: dataKeys.approval(ws, id) });
      qc.invalidateQueries({ queryKey: ["ws", ws, "approvals"] });
      qc.invalidateQueries({ queryKey: ["ws", ws, "deliveries"] });
      qc.invalidateQueries({ queryKey: ["ws", ws, "snapshots"] });
      qc.invalidateQueries({ queryKey: ["ws", ws, "inbox"] });
    },
  });
}
