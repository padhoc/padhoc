import { LoadingRows } from "@/components/QueryState";
import { AppShell } from "@/components/layout/AppShell";
import { ApprovalDetailPage } from "@/features/approvals/ApprovalDetailPage";
import { ApprovalsPage } from "@/features/approvals/ApprovalsPage";
import { AuditPage } from "@/features/audit/AuditPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { MagicLinkPage } from "@/features/auth/MagicLinkPage";
import { SetupPage } from "@/features/auth/SetupPage";
import { DeletionRequestDetailPage } from "@/features/deletion/DeletionRequestDetailPage";
import { DeletionRequestsPage } from "@/features/deletion/DeletionRequestsPage";
import { DeliveriesPage } from "@/features/deliveries/DeliveriesPage";
import { DeliveryDetailPage } from "@/features/deliveries/DeliveryDetailPage";
import { DestinationDetailPage } from "@/features/destinations/DestinationDetailPage";
import { DestinationNewPage } from "@/features/destinations/DestinationNewPage";
import { DestinationsPage } from "@/features/destinations/DestinationsPage";
import { InboxPage } from "@/features/inbox/InboxPage";
import { MembersPage } from "@/features/members/MembersPage";
import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import { PurposesPage } from "@/features/purposes/PurposesPage";
import { SettingsPage } from "@/features/settings/SettingsPage";
import { SnapshotDetailPage } from "@/features/snapshots/SnapshotDetailPage";
import { SnapshotsPage } from "@/features/snapshots/SnapshotsPage";
import { SourceDetailPage } from "@/features/sources/SourceDetailPage";
import { SourceNewPage } from "@/features/sources/SourceNewPage";
import { SourcesPage } from "@/features/sources/SourcesPage";
import { TemplateDetailPage } from "@/features/templates/TemplateDetailPage";
import { TemplatesPage } from "@/features/templates/TemplatesPage";
import { TokensPage } from "@/features/tokens/TokensPage";
import { RETURN_TO_KEY } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Navigate, Outlet, Route, Routes, useLocation, useParams } from "react-router-dom";

function FullPageLoading() {
  return (
    <div className="mx-auto max-w-md p-8">
      <LoadingRows rows={3} />
    </div>
  );
}

/** Routes under here need a session; otherwise go to /login remembering where we were. */
function RequireAuth() {
  const { me, status, loading } = useAuth();
  const location = useLocation();
  if (loading) return <FullPageLoading />;
  if (status?.needs_setup) return <Navigate to="/setup" replace />;
  if (!me) {
    try {
      sessionStorage.setItem(RETURN_TO_KEY, location.pathname + location.search);
    } catch {
      /* ignore */
    }
    return <Navigate to="/login" replace />;
  }
  return <Outlet />;
}

/** `/` goes to setup, login, or the first workspace's inbox. */
function RootRedirect() {
  const { me, status, loading } = useAuth();
  if (loading) return <FullPageLoading />;
  if (status?.needs_setup) return <Navigate to="/setup" replace />;
  const first = me?.workspaces[0];
  if (me && first) return <Navigate to={`/w/${first.id}/inbox`} replace />;
  return <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path="/setup" element={<SetupPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/login/magic" element={<MagicLinkPage />} />

      <Route element={<RequireAuth />}>
        <Route path="/w/:workspaceId" element={<AppShell />}>
          <Route index element={<Navigate to="inbox" replace />} />
          <Route path="inbox" element={<InboxPage />} />
          <Route path="approvals" element={<ApprovalsPage />} />
          <Route path="approvals/:approvalId" element={<ApprovalDetailPage />} />
          <Route path="snapshots" element={<SnapshotsPage />} />
          <Route path="snapshots/:snapshotId" element={<SnapshotDetailPage />} />
          <Route path="deliveries" element={<DeliveriesPage />} />
          <Route path="deliveries/:deliveryId" element={<DeliveryDetailPage />} />
          <Route path="sources" element={<SourcesPage />} />
          <Route path="sources/new" element={<SourceNewPage />} />
          <Route path="sources/:sourceId" element={<SourceDetailPage />} />
          <Route path="templates" element={<TemplatesPage />} />
          <Route path="templates/:templateId" element={<TemplateDetailPage />} />
          <Route path="destinations" element={<DestinationsPage />} />
          <Route path="destinations/new" element={<DestinationNewPage />} />
          <Route path="destinations/:destinationId" element={<DestinationDetailPage />} />
          <Route path="purposes" element={<PurposesPage />} />
          <Route path="tokens" element={<TokensPage />} />
          <Route path="members" element={<MembersPage />} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route path="deletion-requests" element={<DeletionRequestsPage />} />
          <Route path="deletion-requests/:requestId" element={<DeletionRequestDetailPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<WorkspaceInboxRedirect />} />
        </Route>
      </Route>

      {/* Links in notifications point at bare paths (/approvals/:id); resolve them to the first workspace. */}
      <Route path="*" element={<LegacyPathRedirect />} />
    </Routes>
  );
}

/** Unknown path inside a workspace. Absolute: a relative "inbox" under a splat route appends. */
function WorkspaceInboxRedirect() {
  const { workspaceId } = useParams();
  return <Navigate to={`/w/${workspaceId}/inbox`} replace />;
}

function LegacyPathRedirect() {
  const { me, loading } = useAuth();
  const location = useLocation();
  if (loading) return <FullPageLoading />;
  const first = me?.workspaces[0];
  if (!first) return <Navigate to="/login" replace />;
  return <Navigate to={`/w/${first.id}${location.pathname}${location.search}`} replace />;
}
