"""Procrastinate tasks. Each task loads what it needs in its own session, does the heavy work
in a thread, writes the outcome and flushes the outbox after committing."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from procrastinate import JobContext, RetryStrategy
from sqlalchemy import select

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.catalog.schema import Catalog
from padhoc_core.db.models import (
    Approval,
    AuditEvent,
    CatalogVersion,
    DeletionRequest,
    Delivery,
    Destination,
    MagicLink,
    Notification,
    NotificationChannel,
    Rendition,
    Session,
    SetupToken,
    Snapshot,
    Source,
    SourceTemplate,
    User,
    Workspace,
)
from padhoc_core.definitions import row_file
from padhoc_core.enums import (
    ApprovalStatus,
    DeliveryStatus,
    DestinationType,
    NotificationType,
    RenditionStatus,
    SnapshotStatus,
)
from padhoc_core.errors import PadhocError, SourceUnavailable
from padhoc_core.jobs import (
    CLEANUP,
    DELIVER,
    DERIVE_SNAPSHOT,
    EXPORT_SNAPSHOT,
    FORWARD_NOTIFICATION,
    POLL_DELIVERIES,
    PROCESS_DELETION_REQUEST,
    QUEUE_DELIVERIES,
    QUEUE_EXPORTS,
    QUEUE_MAINTENANCE,
    QUEUE_NOTIFICATIONS,
    RENDER_DELIVERY,
    RULE_APPROVALS_DIGEST,
    SEND_MAGIC_LINK,
    get_app,
)
from padhoc_core.renditions import Recipe, RenderInput, RenderResult, render
from padhoc_core.replay import filter_rows, rows_from_parquet
from padhoc_core.sealing import MEMBERSHIP_FILE, SealInput, SealResult, seal
from padhoc_core.services import approval_rules, outbox
from padhoc_core.services import auth as auth_service
from padhoc_core.services import deletion as deletion_service
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import living_lists as lists_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import get_keyring, next_snapshot_number, workspace_policy
from padhoc_core.storage import snapshot_prefix
from padhoc_worker import delivery as delivery_impl
from padhoc_worker.runtime import runtime

log = logging.getLogger("padhoc.worker")
app = get_app()

SYSTEM = Actor.system("worker")


def _now() -> datetime:
    return datetime.now(UTC)


# --- export ---------------------------------------------------------------------------------------


@app.task(
    name=EXPORT_SNAPSHOT,
    queue=QUEUE_EXPORTS,
    pass_context=True,
    retry=RetryStrategy(max_attempts=4, wait=5, exponential_wait=2),
)
async def export_snapshot(context: JobContext, snapshot_id: str) -> None:
    settings = runtime.settings
    async with runtime.session() as session:
        snapshot = await session.get(Snapshot, uuid.UUID(snapshot_id))
        if snapshot is None:
            # The API commits before deferring, so this only happens on replication lag; retry.
            raise RuntimeError(f"snapshot {snapshot_id} not found yet")
        if snapshot.status not in (SnapshotStatus.QUEUED, SnapshotStatus.RUNNING):
            log.info("snapshot %s is %s; nothing to do", snapshot_id, snapshot.status)
            return
        snapshot.status = SnapshotStatus.RUNNING
        workspace = await session.get(Workspace, snapshot.workspace_id)
        source = await session.get(Source, snapshot.source_id)
        assert workspace is not None and source is not None
        template = await session.get(SourceTemplate, source.template_id)
        version = (
            await session.get(CatalogVersion, snapshot.catalog_version_id)
            if snapshot.catalog_version_id
            else None
        )
        keyring = await get_keyring(session, settings, workspace.id)
        policy = workspace_policy(workspace, settings)
        parent = await session.get(Snapshot, snapshot.parent_id) if snapshot.parent_id else None
        await session.commit()

    parent_membership = _load_membership(parent) if parent else None
    catalog = Catalog.model_validate(version.catalog) if version else None
    spec = SealInput(
        snapshot_id=str(snapshot.id),
        snapshot_number=snapshot.number,
        workspace_id=str(workspace.id),
        parent_id=str(parent.id) if parent else None,
        derivation=None,
        created_at=snapshot.created_at,
        asof=snapshot.asof,
        source={
            "id": str(source.id),
            "slug": source.slug,
            "type": source.type,
            "query_language": "sql",
            "adapter_version": "1",
            "template": template.slug if template else None,
        },
        catalog_ref={
            "template": template.slug if template else None,
            "version": version.version if version else None,
            "id": str(version.id) if version else None,
        },
        catalog=catalog,
        purpose=snapshot.purpose,
        query_text=snapshot.query,
        resolved_query=snapshot.resolved_query or snapshot.query,
        query_sha256=snapshot.query_sha256 or "",
        key_column=snapshot.key_column,
        key_type=snapshot.key_type,
        default_country=source.default_country,
        ttl_days=snapshot.ttl_days,
        expires_at=snapshot.expires_at,
        warnings=list(snapshot.warnings or []),
        sensitive_columns=_sensitive_columns(snapshot),
        k_anonymity=policy.k_anonymity,
        parent_cell_key=snapshots_service.cell_key(parent) if parent else None,
        rows=row_file(snapshot.schema),
        chunk_rows=settings.export_chunk_rows,
        part_rows=settings.export_part_rows,
    )
    adapter = sources_service.adapter_for(keyring, source)

    def run() -> SealResult:
        return seal(
            adapter.stream(spec.resolved_query, spec.chunk_rows),
            spec=spec,
            storage=runtime.storage,
            keyring=keyring,
            parent_membership=parent_membership,
        )

    try:
        result = await asyncio.to_thread(run)
    except SourceUnavailable as exc:
        if context.job.attempts < 3 and exc.code == "source_unavailable":
            log.warning("source unavailable for snapshot %s, retrying: %s", snapshot_id, exc)
            raise
        await _fail_snapshot(snapshot.id, f"{exc.code}: {exc.message}")
        return
    except Exception as exc:
        log.exception("export of snapshot %s failed", snapshot_id)
        await _fail_snapshot(snapshot.id, _unexpected(exc))
        return

    async with runtime.session() as session:
        snapshot = await session.get(Snapshot, uuid.UUID(snapshot_id))
        assert snapshot is not None
        _apply_seal_result(snapshot, result)
        workspace_row = await session.get(Workspace, snapshot.workspace_id)
        audit.record(
            session,
            workspace_id=snapshot.workspace_id,
            actor=SYSTEM,
            action="snapshot.sealed",
            object_type="snapshot",
            object_id=snapshot.id,
            details={
                "number": snapshot.number,
                "fingerprint": result.fingerprint,
                "rows": result.row_count,
                "invalid": result.invalid_rows,
                "duplicates": result.duplicate_rows,
                "files": len(result.files),
            },
        )
        if snapshot.list_id is not None and workspace_row is not None:
            await lists_service.deliver_after_seal(
                session, settings, runtime.storage, keyring, workspace_row, snapshot
            )
        await runtime.commit(session)
    log.info(
        "snapshot #%s (%s) sealed: %s rows, %s",
        snapshot.number,
        snapshot_id,
        result.row_count,
        result.fingerprint,
    )


def _sensitive_columns(snapshot: Snapshot) -> list[str]:
    return [
        str(column["name"])
        for column in (snapshot.schema or {}).get("columns", [])
        if column.get("sensitive")
    ]


def _apply_seal_result(snapshot: Snapshot, result: SealResult) -> None:
    sensitive = set(_sensitive_columns(snapshot))
    snapshot.status = SnapshotStatus.SEALED
    snapshot.executed_at = result.executed_at
    snapshot.sealed_at = result.sealed_at
    snapshot.row_count = result.row_count
    snapshot.source_row_count = result.source_rows
    snapshot.invalid_count = result.invalid_rows
    snapshot.duplicate_count = result.duplicate_rows
    rows = row_file(snapshot.schema)  # a file of rows keeps what it is made of (ADR 0016)
    hidden = set(rows.hidden) if rows else set()
    snapshot.schema = {
        "columns": [
            {
                **column,
                "sensitive": column.get("name") in sensitive,
                **({"kept_inside": True} if column.get("name") in hidden else {}),
            }
            for column in result.columns
        ],
        **({"rows": rows.as_dict()} if rows else {}),
    }
    snapshot.files = result.files
    snapshot.membership = result.membership
    snapshot.manifest = result.manifest
    snapshot.fingerprint = result.fingerprint
    snapshot.signature = result.signature
    snapshot.report = result.report
    snapshot.warnings = result.warnings
    snapshot.error = None


def _load_membership(parent: Snapshot) -> bytes | None:
    path = (parent.membership or {}).get("path")
    if not path:
        return None
    try:
        return runtime.storage.get_bytes(
            snapshot_prefix(str(parent.workspace_id), str(parent.id)) + path
        )
    except Exception:
        log.warning("could not load membership index of parent %s", parent.id)
        return None


def _unexpected(exc: Exception) -> str:
    """What a failure that is not Padhoc's own says where tokens can read it: the kind only.
    Its text may quote a row (a value pyarrow or a driver could not convert) or a link."""
    return f"internal_error: {type(exc).__name__}; the worker log has the details"


async def _fail_snapshot(snapshot_id: uuid.UUID, error: str) -> None:
    async with runtime.session() as session:
        snapshot = await session.get(Snapshot, snapshot_id)
        if snapshot is None:
            return
        workspace = await session.get(Workspace, snapshot.workspace_id)
        await snapshots_service.mark_failed(session, snapshot, error, SYSTEM)
        if workspace is not None:
            await notifications_service.emit(
                session,
                workspace,
                type=NotificationType.SNAPSHOT_FAILED,
                title=f"Snapshot #{snapshot.number} failed",
                body=error[:300],
                link=f"{runtime.settings.base_url.rstrip('/')}/w/{workspace.id}/snapshots/{snapshot.id}",
                snapshot_id=snapshot.id,
            )
        await runtime.commit(session)


# --- derived snapshots ----------------------------------------------------------------------------


@app.task(name=DERIVE_SNAPSHOT, queue=QUEUE_EXPORTS, retry=RetryStrategy(max_attempts=3, wait=5))
async def derive_snapshot(
    parent_id: str, remove_hmacs: list[str], reason: str, request_id: str | None = None
) -> str | None:
    """Create a child of ``parent_id`` without the rows whose key HMAC is in ``remove_hmacs``.

    Derivations of a workspace run one at a time (their lock), and one that finds its parent
    superseded by an earlier derivation follows the chain to the current child: two requests
    that matched the same snapshot both end up removed from it."""
    settings = runtime.settings
    async with runtime.session() as session:
        parent = await session.get(Snapshot, uuid.UUID(parent_id))
        while parent is not None and parent.superseded_by_id is not None:
            parent = await session.get(Snapshot, parent.superseded_by_id)
        if parent is None or not snapshots_service.is_active(parent):
            log.info("parent %s is not active; no derivation", parent_id)
            return None
        parent_id = str(parent.id)
        workspace = await session.get(Workspace, parent.workspace_id)
        source = await session.get(Source, parent.source_id)
        assert workspace is not None and source is not None
        template = await session.get(SourceTemplate, source.template_id)
        version = (
            await session.get(CatalogVersion, parent.catalog_version_id)
            if parent.catalog_version_id
            else None
        )
        keyring = await get_keyring(session, settings, workspace.id)
        policy = workspace_policy(workspace, settings)
        number = await next_snapshot_number(session, workspace.id)
        derivation = {
            "type": "remove_keys",
            "reason": reason,
            "request_id": request_id,
            "requested_keys": len(remove_hmacs),
        }
        child = Snapshot(
            workspace_id=workspace.id,
            number=number,
            source_id=source.id,
            catalog_version_id=parent.catalog_version_id,
            purpose=parent.purpose,
            parent_id=parent.id,
            status=SnapshotStatus.RUNNING,
            query=parent.query,
            resolved_query=parent.resolved_query,
            query_sha256=parent.query_sha256,
            asof=parent.asof,
            key_column=parent.key_column,
            key_type=parent.key_type,
            schema=parent.schema,
            warnings=list(parent.warnings or []),
            derivation=derivation,
            ttl_days=parent.ttl_days,
            expires_at=parent.expires_at,
        )
        session.add(child)
        await session.flush()
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=SYSTEM,
            action="snapshot.derive",
            object_type="snapshot",
            object_id=child.id,
            details={"number": number, "parent_id": str(parent.id), "derivation": derivation},
        )
        await session.commit()

    parent_snapshot: Snapshot = parent
    parent_membership = _load_membership(parent_snapshot)
    catalog = Catalog.model_validate(version.catalog) if version else None
    columns = list((parent_snapshot.schema or {}).get("columns", []))
    names = [c["name"] for c in columns]
    spec = SealInput(
        snapshot_id=str(child.id),
        snapshot_number=child.number,
        workspace_id=str(workspace.id),
        parent_id=str(parent.id),
        derivation=derivation,
        created_at=child.created_at,
        asof=parent.asof,
        source={
            "id": str(source.id),
            "slug": source.slug,
            "type": source.type,
            "query_language": "sql",
            "adapter_version": "1",
            "template": template.slug if template else None,
        },
        catalog_ref={
            "template": template.slug if template else None,
            "version": version.version if version else None,
            "id": str(version.id) if version else None,
        },
        catalog=catalog,
        purpose=parent.purpose,
        query_text=parent.query,
        resolved_query=parent.resolved_query or parent.query,
        query_sha256=parent.query_sha256 or "",
        key_column=parent.key_column,
        key_type=parent.key_type,
        default_country=source.default_country,
        ttl_days=parent.ttl_days,
        expires_at=parent.expires_at,
        warnings=list(parent.warnings or []),
        sensitive_columns=_sensitive_columns(parent_snapshot),
        k_anonymity=policy.k_anonymity,
        parent_cell_key=snapshots_service.cell_key(parent_snapshot),
        rows=row_file(parent_snapshot.schema),
        chunk_rows=settings.export_chunk_rows,
        part_rows=settings.export_part_rows,
    )
    remove = {bytes.fromhex(h) for h in remove_hmacs}
    prefix = snapshot_prefix(str(workspace.id), str(parent.id))

    def run() -> SealResult:
        rows = rows_from_parquet(
            runtime.storage,
            prefix,
            parent_snapshot.files or [],
            columns,
            executed_at=parent_snapshot.executed_at
            or parent_snapshot.sealed_at
            or parent_snapshot.created_at,
            chunk_rows=spec.chunk_rows,
        )
        filtered = filter_rows(
            rows,
            key_index=names.index(parent_snapshot.key_column),
            keyring=keyring,
            key_type=parent_snapshot.key_type,
            default_country=source.default_country,
            remove=remove,
        )
        return seal(
            filtered,
            spec=spec,
            storage=runtime.storage,
            keyring=keyring,
            parent_membership=parent_membership,
        )

    try:
        result = await asyncio.to_thread(run)
    except Exception as exc:
        log.exception("derivation of %s failed", parent_id)
        await _fail_snapshot(child.id, _unexpected(exc))
        await _erasure_failed(request_id, parent_id)
        return None

    async with runtime.session() as session:
        child_row = await session.get(Snapshot, child.id)
        parent_row = await session.get(Snapshot, parent.id)
        assert child_row is not None and parent_row is not None
        child, parent = child_row, parent_row
        _apply_seal_result(child, result)
        parent.superseded_by_id = child.id
        moved = await deletion_service.move_to_child(session, parent, child, SYSTEM)
        audit.record(
            session,
            workspace_id=child.workspace_id,
            actor=SYSTEM,
            action="snapshot.sealed",
            object_type="snapshot",
            object_id=child.id,
            details={
                "number": child.number,
                "fingerprint": result.fingerprint,
                "rows": result.row_count,
                "parent_id": str(parent.id),
                "removed": (result.report.get("diff") or {}).get("removed"),
                "deliveries_moved": len(moved),
            },
        )
        await runtime.commit(session)
    return str(child.id)


async def _erasure_failed(request_id: str | None, parent_id: str) -> None:
    """A request is done only when a child without its key has sealed: say so when it did not."""
    if request_id is None:
        return
    async with runtime.session() as session:
        request = await session.get(DeletionRequest, uuid.UUID(request_id))
        if request is None:
            return
        request.status = "failed"
        audit.record(
            session,
            workspace_id=request.workspace_id,
            actor=SYSTEM,
            action="deletion_request.failed",
            object_type="deletion_request",
            object_id=request.id,
            details={"snapshot_id": parent_id},
        )
        await runtime.commit(session)


# --- renditions -----------------------------------------------------------------------------------


@app.task(name=RENDER_DELIVERY, queue=QUEUE_EXPORTS, retry=RetryStrategy(max_attempts=3, wait=5))
async def render_delivery(rendition_id: str) -> None:
    """Render a snapshot into its destination's format, seal it, then ask for approval."""
    settings = runtime.settings
    async with runtime.session() as session:
        rendition = await session.get(Rendition, uuid.UUID(rendition_id))
        if rendition is None:
            raise RuntimeError(f"rendition {rendition_id} not found yet")
        if rendition.status != RenditionStatus.RENDERING:
            log.info("rendition %s is %s; nothing to do", rendition_id, rendition.status)
            return
        snapshot = await session.get(Snapshot, rendition.snapshot_id)
        destination = await session.get(Destination, rendition.destination_id)
        assert snapshot is not None and destination is not None
        keyring = await get_keyring(session, settings, rendition.workspace_id)
        await session.commit()
    if not snapshots_service.is_active(snapshot):
        await _rendition_failed(rendition.id, "the snapshot is no longer active")
        return

    spec = RenderInput(
        rendition_id=str(rendition.id),
        workspace_id=str(rendition.workspace_id),
        snapshot_id=str(snapshot.id),
        snapshot_number=snapshot.number,
        snapshot_fingerprint=snapshot.fingerprint or "",
        delivery_id=str(rendition.delivery_id),
        destination={
            "id": str(destination.id),
            "slug": destination.slug,
            "type": destination.type,
            "platform": (destination.config or {}).get("platform"),
        },
        recipe=Recipe.from_dict(rendition.recipe),
        key_column=snapshot.key_column,
        key_type=snapshot.key_type,
        created_at=rendition.created_at,
        expires_at=snapshot.expires_at,
        part_rows=settings.export_part_rows,
    )

    def run() -> RenderResult:
        rows = rows_from_parquet(
            runtime.storage,
            snapshot_prefix(str(snapshot.workspace_id), str(snapshot.id)),
            snapshot.files or [],
            list((snapshot.schema or {}).get("columns", [])),
            executed_at=snapshot.executed_at or snapshot.sealed_at or snapshot.created_at,
            chunk_rows=settings.export_chunk_rows,
        )
        return render(rows, spec=spec, storage=runtime.storage, keyring=keyring)

    try:
        result = await asyncio.to_thread(run)
    except Exception as exc:
        log.exception("rendering %s failed", rendition_id)
        await _rendition_failed(rendition.id, _unexpected(exc))
        return

    async with runtime.session() as session:
        rendition_row = await session.get(Rendition, rendition.id)
        assert rendition_row is not None
        delivery = await session.get(Delivery, rendition_row.delivery_id)
        workspace = await session.get(Workspace, rendition_row.workspace_id)
        snapshot_row = await session.get(Snapshot, rendition_row.snapshot_id)
        destination_row = await session.get(Destination, rendition_row.destination_id)
        assert delivery is not None and workspace is not None
        assert snapshot_row is not None and destination_row is not None
        if (
            rendition_row.status != RenditionStatus.RENDERING
            or delivery.status != DeliveryStatus.RENDERING
            or delivery.snapshot_id != rendition_row.snapshot_id
        ):
            # Superseded meanwhile (an erasure re-renders); the files expire with the snapshot.
            if rendition_row.status == RenditionStatus.RENDERING:
                rendition_row.status = RenditionStatus.SUPERSEDED
            await runtime.commit(session)
            return
        rendition_row.status = RenditionStatus.SEALED
        rendition_row.files = result.files
        rendition_row.header = result.header
        rendition_row.row_count = result.row_count
        rendition_row.skipped_count = result.skipped_count
        rendition_row.manifest = result.manifest
        rendition_row.signature = result.signature
        rendition_row.fingerprint = result.fingerprint
        rendition_row.sealed_at = result.sealed_at
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=SYSTEM,
            action="rendition.sealed",
            object_type="rendition",
            object_id=rendition_row.id,
            details={
                "delivery_id": str(delivery.id),
                "recipe": rendition_row.recipe,
                "fingerprint": result.fingerprint,
                "snapshot_fingerprint": snapshot_row.fingerprint,
                "rows": result.row_count,
                "skipped": result.skipped_count,
            },
        )
        inherit_id = (rendition_row.context or {}).get("inherit_approval_id")
        inherited = await session.get(Approval, uuid.UUID(inherit_id)) if inherit_id else None
        await deliveries_service.open_approval(
            session,
            settings,
            workspace,
            delivery=delivery,
            destination=destination_row,
            snapshot=snapshot_row,
            rendition=rendition_row,
            inherited_from=inherited,
            storage=runtime.storage,
        )
        await runtime.commit(session)


async def _rendition_failed(rendition_id: uuid.UUID, error: str) -> None:
    async with runtime.session() as session:
        rendition = await session.get(Rendition, rendition_id)
        if rendition is None:
            return
        rendition.status = RenditionStatus.FAILED
        rendition.error = error[:4000]
        delivery = await session.get(Delivery, rendition.delivery_id)
        workspace = await session.get(Workspace, rendition.workspace_id)
        if delivery is not None and workspace is not None:
            await deliveries_service.mark_failed(
                session,
                runtime.settings,
                workspace,
                delivery,
                error=f"rendering failed: {error}",
                actor=SYSTEM,
            )
        await runtime.commit(session)


# --- deliveries -----------------------------------------------------------------------------------


@app.task(
    name=DELIVER,
    queue=QUEUE_DELIVERIES,
    retry=RetryStrategy(max_attempts=3, wait=10, exponential_wait=2),
)
async def deliver(delivery_id: str) -> None:
    settings = runtime.settings
    async with runtime.session() as session:
        delivery = await session.get(Delivery, uuid.UUID(delivery_id))
        if delivery is None:
            raise RuntimeError(f"delivery {delivery_id} not found yet")
        if delivery.status not in (DeliveryStatus.QUEUED, DeliveryStatus.APPROVED):
            log.info("delivery %s is %s; nothing to do", delivery_id, delivery.status)
            return
        workspace = await session.get(Workspace, delivery.workspace_id)
        snapshot = await session.get(Snapshot, delivery.snapshot_id)
        destination = await session.get(Destination, delivery.destination_id)
        assert workspace is not None and snapshot is not None and destination is not None
        approval = await deliveries_service.approval_for_delivery(session, delivery.id)
        rendition = await renditions_service.current_rendition(session, delivery.id)
        if (
            approval is None
            or approval.status != ApprovalStatus.APPROVED
            or approval.fingerprint
            != await deliveries_service.approved_fingerprint(session, approval, snapshot)
            or (rendition is not None and approval.rendition_id != rendition.id)
        ):
            await deliveries_service.mark_failed(
                session,
                settings,
                workspace,
                delivery,
                error="no valid approval for this fingerprint",
                actor=SYSTEM,
            )
            await runtime.commit(session)
            return
        if not snapshots_service.is_active(snapshot):
            await deliveries_service.mark_failed(
                session,
                settings,
                workspace,
                delivery,
                error="snapshot is no longer active",
                actor=SYSTEM,
            )
            await runtime.commit(session)
            return
        if not destinations_service.usable(destination):
            await deliveries_service.mark_failed(
                session,
                settings,
                workspace,
                delivery,
                error="destination_disabled: the destination was disabled before the push",
                actor=SYSTEM,
            )
            await runtime.commit(session)
            return
        keyring = await get_keyring(session, settings, workspace.id)
        credentials = destinations_service.decrypt_credentials(keyring, destination)
        await deliveries_service.mark_delivering(session, delivery)
        callback_secret: str | None = None
        if destination.type == DestinationType.BREVO:
            from padhoc_core.crypto import generate_opaque_token

            callback_secret, delivery.callback_secret_hash = generate_opaque_token()
        await session.commit()

    try:
        outcome = await asyncio.to_thread(
            delivery_impl.run,
            settings=settings,
            storage=runtime.storage,
            workspace_id=str(workspace.id),
            delivery_id=str(delivery.id),
            snapshot=snapshot,
            destination=destination,
            rendition=rendition,
            credentials=credentials,
            list_name=delivery.list_name,
            callback_secret=callback_secret,
        )
    except PadhocError as exc:
        await _delivery_failed(delivery.id, f"{exc.code}: {exc.message}")
        return
    except Exception as exc:
        log.exception("delivery %s failed", delivery_id)
        await _delivery_failed(delivery.id, _unexpected(exc))
        return

    async with runtime.session() as session:
        delivery = await session.get(Delivery, delivery.id)
        workspace = await session.get(Workspace, workspace.id)
        assert delivery is not None and workspace is not None
        if outcome.completed:
            await deliveries_service.mark_delivered(
                session, settings, workspace, delivery, result=outcome.result, actor=SYSTEM
            )
        else:
            await deliveries_service.mark_delivering(
                session, delivery, external_ref=outcome.external_ref, result=outcome.result
            )
            audit.record(
                session,
                workspace_id=workspace.id,
                actor=SYSTEM,
                action="delivery.handed_off",
                object_type="delivery",
                object_id=delivery.id,
                details={"external_ref": outcome.external_ref, **outcome.result},
            )
        await runtime.commit(session)


async def _delivery_failed(delivery_id: uuid.UUID, error: str) -> None:
    async with runtime.session() as session:
        delivery = await session.get(Delivery, delivery_id)
        if delivery is None:
            return
        workspace = await session.get(Workspace, delivery.workspace_id)
        assert workspace is not None
        await deliveries_service.mark_failed(
            session, runtime.settings, workspace, delivery, error=error, actor=SYSTEM
        )
        await runtime.commit(session)


@app.periodic(cron="*/5 * * * *", periodic_id="poll-deliveries")
@app.task(name=POLL_DELIVERIES, queue=QUEUE_DELIVERIES, queueing_lock="poll-deliveries")
async def poll_deliveries(timestamp: int) -> None:
    """Brevo imports finish asynchronously; the callback is the fast path, this is the safety net."""
    settings = runtime.settings
    async with runtime.session() as session:
        result = await session.execute(
            select(Delivery).where(
                Delivery.status == DeliveryStatus.DELIVERING, Delivery.external_ref.is_not(None)
            )
        )
        for delivery in result.scalars():
            destination = await session.get(Destination, delivery.destination_id)
            workspace = await session.get(Workspace, delivery.workspace_id)
            if (
                destination is None
                or workspace is None
                or destination.type != DestinationType.BREVO
            ):
                continue
            keyring = await get_keyring(session, settings, workspace.id)
            credentials = destinations_service.decrypt_credentials(keyring, destination)
            try:
                status = await asyncio.to_thread(
                    delivery_impl.brevo_status,
                    destination=destination,
                    credentials=credentials,
                    process_id=delivery.external_ref or "",
                )
            except Exception as exc:
                log.warning("could not poll delivery %s: %s", delivery.id, exc)
                continue
            if status.get("status") == "completed":
                await deliveries_service.mark_delivered(
                    session, settings, workspace, delivery, result={"process": status}, actor=SYSTEM
                )
            elif status.get("status") in ("failed", "error") or (
                delivery.updated_at and _now() - delivery.updated_at > timedelta(hours=24)
            ):
                await deliveries_service.mark_failed(
                    session,
                    settings,
                    workspace,
                    delivery,
                    error=f"import did not complete: {status.get('status')}",
                    actor=SYSTEM,
                )
        await runtime.commit(session)


@app.periodic(cron="0 7 * * *", periodic_id="rule-approvals-digest")
@app.task(
    name=RULE_APPROVALS_DIGEST, queue=QUEUE_MAINTENANCE, queueing_lock="rule-approvals-digest"
)
async def rule_approvals_digest(timestamp: int) -> int:
    """Once a day, tell approvers which deliveries rules approved (ADR 0010)."""
    async with runtime.session() as session:
        count = await approval_rules.send_digest(
            session, runtime.settings, until=datetime.fromtimestamp(timestamp, UTC)
        )
        await runtime.commit(session)
    return count


# --- notifications --------------------------------------------------------------------------------


@app.task(
    name=FORWARD_NOTIFICATION,
    queue=QUEUE_NOTIFICATIONS,
    retry=RetryStrategy(max_attempts=4, wait=30, exponential_wait=2),
)
async def forward_notification(notification_id: str) -> None:
    from padhoc_core.notify.email import sender_from_settings
    from padhoc_core.notify.hooks import post_slack, post_webhook

    settings = runtime.settings
    async with runtime.session() as session:
        notification = await session.get(Notification, uuid.UUID(notification_id))
        if notification is None:
            raise RuntimeError("notification not found yet")
        outcomes: dict[str, Any] = dict(notification.forwarded or {})
        if notification.user_id is not None:
            prefs = await notifications_service.preferences(
                session, notification.workspace_id, notification.user_id
            )
            channels = prefs.get(notification.type, [])
            if "email" in channels and "email" not in outcomes:
                sender = sender_from_settings(settings)
                user = await session.get(User, notification.user_id)
                if sender is None or user is None:
                    outcomes["email"] = {"skipped": "e-mail not configured"}
                else:
                    text = f"{notification.body}\n\n{notification.link or ''}\n\nYou receive this because you are an owner, admin or approver of this Padhoc workspace."
                    try:
                        await sender.send(
                            to=user.email, subject=f"[Padhoc] {notification.title}", text=text
                        )
                        outcomes["email"] = {"ok": True, "at": _now().isoformat()}
                    except Exception as exc:
                        outcomes["email"] = {"error": str(exc)[:200], "at": _now().isoformat()}
                        notification.forwarded = outcomes
                        await session.commit()
                        raise
        elif notification.channel_id is not None and "channel" not in outcomes:
            channel = await session.get(NotificationChannel, notification.channel_id)
            if channel is None or not channel.enabled:
                outcomes["channel"] = {"skipped": "channel disabled"}
            else:
                keyring = await get_keyring(session, settings, notification.workspace_id)
                secret = (
                    keyring.decrypt_secret(channel.secret_enc, f"channel:{channel.id}").decode(
                        "utf-8"
                    )
                    if channel.secret_enc
                    else None
                )
                try:
                    if channel.type == "slack":
                        await post_slack(
                            secret or "",
                            title=notification.title,
                            body=notification.body,
                            link=notification.link,
                        )
                    else:
                        await post_webhook(
                            str(channel.config.get("url")),
                            secret,
                            {
                                "event": notification.type,
                                "title": notification.title,
                                "body": notification.body,
                                "link": notification.link,
                                "workspace_id": str(notification.workspace_id),
                                "snapshot_id": str(notification.snapshot_id)
                                if notification.snapshot_id
                                else None,
                                "delivery_id": str(notification.delivery_id)
                                if notification.delivery_id
                                else None,
                                "approval_id": str(notification.approval_id)
                                if notification.approval_id
                                else None,
                                "created_at": notification.created_at.isoformat(),
                            },
                        )
                    outcomes["channel"] = {
                        "ok": True,
                        "type": channel.type,
                        "at": _now().isoformat(),
                    }
                except Exception as exc:
                    outcomes["channel"] = {
                        "error": str(exc)[:200],
                        "type": channel.type,
                        "at": _now().isoformat(),
                    }
                    notification.forwarded = outcomes
                    await session.commit()
                    raise
        notification.forwarded = outcomes
        await session.commit()


# --- sign-in links ---------------------------------------------------------------------------------


@app.task(name=SEND_MAGIC_LINK, queue=QUEUE_NOTIFICATIONS)
async def send_magic_link(
    user_id: str, ip: str | None = None, return_to: str | None = None
) -> None:
    """Make and e-mail a sign-in link (auth_service.request_magic_link queued it)."""
    from padhoc_core.notify.email import sender_from_settings

    settings = runtime.settings
    async with runtime.session() as session:
        user = await session.get(User, uuid.UUID(user_id))
        if user is None or not user.is_active:
            return
        token = await auth_service.issue_magic_link(session, settings, user)
        if token is None:
            log.info("sign-in link for user %s skipped: one was sent recently", user_id)
            return
        audit.record(
            session,
            workspace_id=None,
            actor=Actor.user(user.id, user.email, ip),
            action="login.magic_link_sent",
        )
        email = user.email
        await session.commit()
    sender = sender_from_settings(settings)
    if sender is None:
        return
    link = f"{settings.base_url.rstrip('/')}/login/magic?token={token}"
    if page := auth_service.console_path(return_to):
        link += f"&next={page}"
    await sender.send(
        to=email,
        subject="[Padhoc] Your login link",
        text=f"Open this link to log in (valid {settings.magic_link_ttl_minutes} minutes):"
        f"\n\n{link}\n\nIf you did not request it, ignore this e-mail.",
    )


# --- deletion requests ----------------------------------------------------------------------------


@app.task(
    name=PROCESS_DELETION_REQUEST,
    queue=QUEUE_MAINTENANCE,
    retry=RetryStrategy(max_attempts=3, wait=10),
)
async def process_deletion_request(request_id: str) -> None:
    from padhoc.membership import MembershipIndex

    settings = runtime.settings
    async with runtime.session() as session:
        request = await session.get(DeletionRequest, uuid.UUID(request_id))
        if request is None:
            raise RuntimeError("deletion request not found yet")
        if request.status not in ("queued", "running"):
            return
        request.status = "running"
        workspace = await session.get(Workspace, request.workspace_id)
        assert workspace is not None
        digest = bytes.fromhex(request.key_hmac)
        result = await session.execute(
            select(Snapshot).where(
                Snapshot.workspace_id == workspace.id,
                Snapshot.status.in_([SnapshotStatus.SEALED, SnapshotStatus.EXPIRED]),
                Snapshot.key_type == request.key_type,
            )
        )
        matches: list[dict[str, Any]] = []
        for snapshot in result.scalars():
            path = (snapshot.membership or {}).get("path")
            if not path:
                continue
            key = snapshot_prefix(str(workspace.id), str(snapshot.id)) + path
            try:
                data = await asyncio.to_thread(runtime.storage.get_bytes, key)
            except Exception:
                log.warning("membership index of snapshot %s unreadable", snapshot.id)
                continue
            if digest not in MembershipIndex.from_bytes(data):
                continue
            # DELIVERING counts too: the data has left (a running import, a redeemed grant).
            delivered = await session.execute(
                select(Delivery.id)
                .where(
                    Delivery.snapshot_id == snapshot.id,
                    Delivery.status.in_([DeliveryStatus.DELIVERED, DeliveryStatus.DELIVERING]),
                )
                .limit(1)
            )
            was_delivered = delivered.first() is not None
            # Decided per delivery, not per snapshot: an active snapshot always gets a child
            # without the key, and every delivery that has not left moves to it (a feed, an
            # approved or pending one). Those that left stay, flagged by 'delivered', for the
            # destination's own suppression.
            if snapshots_service.is_active(snapshot):
                action = "derive_child"
                outbox.enqueue(
                    session,
                    DERIVE_SNAPSHOT,
                    queue=QUEUE_EXPORTS,
                    lock=f"derive:{workspace.id}",
                    parent_id=str(snapshot.id),
                    remove_hmacs=[request.key_hmac],
                    reason="deletion_request",
                    request_id=str(request.id),
                )
            elif was_delivered:
                action = "logged_delivered"
            else:
                action = "index_only"
            matches.append(
                {
                    "snapshot_id": str(snapshot.id),
                    "number": snapshot.number,
                    "status": snapshot.status,
                    "delivered": was_delivered,
                    "action": action,
                }
            )
            audit.record(
                session,
                workspace_id=workspace.id,
                actor=SYSTEM,
                action="deletion_request.match",
                object_type="snapshot",
                object_id=snapshot.id,
                details={
                    "request_id": str(request.id),
                    "action": action,
                    "delivered": was_delivered,
                },
            )
        request.matches = matches
        request.status = "done"
        request.completed_at = _now()
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=SYSTEM,
            action="deletion_request.completed",
            object_type="deletion_request",
            object_id=request.id,
            details={"matches": len(matches)},
        )
        await notifications_service.emit(
            session,
            workspace,
            type=NotificationType.DELETION_REQUEST_COMPLETED,
            title=f"Deletion request processed: {len(matches)} snapshot(s) matched",
            body=f"Key {request.masked_key}: "
            + ", ".join(f"#{m['number']} {m['action']}" for m in matches)
            if matches
            else f"Key {request.masked_key} was not found in any snapshot.",
            link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/deletion-requests/{request.id}",
        )
        await runtime.commit(session)


# --- cleanup --------------------------------------------------------------------------------------


@app.periodic(cron="*/15 * * * *", periodic_id="cleanup")
@app.task(name=CLEANUP, queue=QUEUE_MAINTENANCE, queueing_lock="cleanup")
async def cleanup(timestamp: int) -> dict[str, int]:
    """Remove expired data files (never manifests, signatures or membership indexes), expire
    pending approvals, warn about snapshots that expire tomorrow, prune old rows."""
    settings = runtime.settings
    now = _now()
    counts = {
        "expired": 0,
        "approvals_expired": 0,
        "expiring_notified": 0,
        "sessions_pruned": 0,
        "audit_pruned": 0,
    }
    async with runtime.session() as session:
        result = await session.execute(
            select(Snapshot).where(
                Snapshot.expires_at <= now,
                Snapshot.data_deleted_at.is_(None),
                Snapshot.status.in_(
                    [
                        SnapshotStatus.SEALED,
                        SnapshotStatus.FAILED,
                        SnapshotStatus.RUNNING,
                        SnapshotStatus.QUEUED,
                    ]
                ),
            )
        )
        for snapshot in result.scalars():
            prefix = snapshot_prefix(str(snapshot.workspace_id), str(snapshot.id))
            data_keys = list(await asyncio.to_thread(runtime.storage.list_keys, prefix + "data/"))
            rendition_keys = await asyncio.to_thread(
                runtime.storage.list_keys, prefix + "renditions/"
            )
            data_keys += [key for key in rendition_keys if "/data/" in key]
            for key in data_keys:
                await asyncio.to_thread(runtime.storage.delete, key)
            renditions = await session.execute(
                select(Rendition).where(
                    Rendition.snapshot_id == snapshot.id, Rendition.data_deleted_at.is_(None)
                )
            )
            for rendition in renditions.scalars():
                rendition.data_deleted_at = now
            snapshot.data_deleted_at = now
            snapshot.status = SnapshotStatus.EXPIRED
            audit.record(
                session,
                workspace_id=snapshot.workspace_id,
                actor=SYSTEM,
                action="snapshot.expired",
                object_type="snapshot",
                object_id=snapshot.id,
                details={
                    "number": snapshot.number,
                    "files_deleted": len(data_keys),
                    "kept": ["manifest.json", "signature.json", MEMBERSHIP_FILE],
                },
            )
            counts["expired"] += 1
            pending = await session.execute(
                select(Approval).where(
                    Approval.snapshot_id == snapshot.id, Approval.status == ApprovalStatus.PENDING
                )
            )
            for approval in pending.scalars():
                approval.status = ApprovalStatus.EXPIRED
                delivery = await session.get(Delivery, approval.delivery_id)
                if delivery is not None and delivery.status == DeliveryStatus.PENDING_APPROVAL:
                    delivery.status = DeliveryStatus.EXPIRED
                counts["approvals_expired"] += 1

        soon = now + timedelta(hours=24)
        result = await session.execute(
            select(Snapshot).where(
                Snapshot.status == SnapshotStatus.SEALED,
                Snapshot.expires_at > now,
                Snapshot.expires_at <= soon,
                Snapshot.data_deleted_at.is_(None),
            )
        )
        for snapshot in result.scalars():
            already = await session.execute(
                select(AuditEvent.id)
                .where(
                    AuditEvent.object_id == str(snapshot.id),
                    AuditEvent.action == "snapshot.expiring_notified",
                )
                .limit(1)
            )
            if already.first() is not None:
                continue
            pending = await session.execute(
                select(Approval.id)
                .where(
                    Approval.snapshot_id == snapshot.id, Approval.status == ApprovalStatus.PENDING
                )
                .limit(1)
            )
            if pending.first() is None:
                continue
            workspace = await session.get(Workspace, snapshot.workspace_id)
            if workspace is None:
                continue
            await notifications_service.emit(
                session,
                workspace,
                type=NotificationType.SNAPSHOT_EXPIRING,
                title=f"Snapshot #{snapshot.number} expires tomorrow with an approval still pending",
                body=f"Snapshot #{snapshot.number} ({snapshot.row_count or 0:,} rows, purpose {snapshot.purpose}) expires at {snapshot.expires_at.isoformat()}.",
                link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/snapshots/{snapshot.id}",
                snapshot_id=snapshot.id,
            )
            audit.record(
                session,
                workspace_id=snapshot.workspace_id,
                actor=SYSTEM,
                action="snapshot.expiring_notified",
                object_type="snapshot",
                object_id=snapshot.id,
            )
            counts["expiring_notified"] += 1

        for model in (Session, MagicLink, SetupToken):
            rows = await session.execute(
                select(model).where(model.expires_at < now - timedelta(days=1))
            )
            for row in rows.scalars():
                await session.delete(row)
                counts["sessions_pruned"] += 1

        workspaces = await session.execute(select(Workspace))
        for workspace in workspaces.scalars():
            policy = workspace_policy(workspace, settings)
            cutoff = now - timedelta(days=policy.audit_retention_days)
            old = await session.execute(
                select(AuditEvent)
                .where(AuditEvent.workspace_id == workspace.id, AuditEvent.at < cutoff)
                .limit(5000)
            )
            for event in old.scalars():
                await session.delete(event)
                counts["audit_pruned"] += 1

        await runtime.commit(session)
    if any(counts.values()):
        log.info("cleanup: %s", counts)
    return counts
