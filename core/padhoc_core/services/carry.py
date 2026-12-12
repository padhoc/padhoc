"""Agent-carried deliveries (ADR 0009). After a human approved a rendition, the agent asks for
a single-use delivery grant; the Padhoc SDK in the agent's sandbox redeems it over REST (never
over MCP, so no URL reaches the model), checks hashes and signature, and the agent's code calls
the platform's API. The agent then reports the platform's answer with ``confirm_delivery``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.config import Settings
from padhoc_core.crypto import generate_opaque_token, hash_token
from padhoc_core.db.models import (
    Delivery,
    Destination,
    Grant,
    Rendition,
    Snapshot,
    Workspace,
    WorkspaceKeys,
)
from padhoc_core.enums import (
    ApprovalStatus,
    DeliveryStatus,
    DestinationType,
    GrantKind,
    RenditionStatus,
)
from padhoc_core.errors import Forbidden, InvalidState, NotFound, ValidationFailed
from padhoc_core.renditions import rendition_prefix
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import Principal
from padhoc_core.storage import Storage
from padhoc_core.urls import withhold_urls

GRANT_PREFIX = "ph_grant_"
COUNT_KEYS = frozenset({"received", "matched", "accepted", "invalid", "rejected", "skipped"})


def _now() -> datetime:
    return datetime.now(UTC)


def _require_carrier(principal: Principal) -> None:
    principal.require_agent()
    if not principal.may_carry:
        raise Forbidden(
            "this token may not carry deliveries; an admin can allow it on the token",
            code="carry_not_allowed",
        )


async def _carried(
    session: AsyncSession, principal: Principal, delivery: Delivery
) -> tuple[Destination, Snapshot, Rendition]:
    """Everything that must still hold before data leaves: an agent destination this token may
    use, the token that asked for the delivery (when a token did), the scopes request_delivery
    checks for that token, a delivery approved for exactly this sealed rendition, and data that
    has not expired."""
    destination = await session.get(Destination, delivery.destination_id)
    snapshot = await session.get(Snapshot, delivery.snapshot_id)
    assert destination is not None and snapshot is not None
    if destination.type != DestinationType.AGENT:
        raise InvalidState(
            "Padhoc delivers to this destination itself; there is nothing to carry",
            code="not_agent_carried",
        )
    if not principal.allowed_destination(destination.id):
        raise Forbidden(
            f"this token may not deliver to {destination.slug!r}", code="destination_not_allowed"
        )
    if not destinations_service.usable(destination):
        raise InvalidState("destination is disabled", code="destination_disabled")
    requester = delivery.requested_by_token_id
    if requester is not None and principal.token is not None and principal.token.id != requester:
        raise Forbidden(
            "another token asked for this delivery; only it may carry it", code="not_requester"
        )
    if not principal.allowed_purpose(snapshot.purpose):
        raise Forbidden(
            f"this token may not deliver purpose {snapshot.purpose!r}", code="purpose_not_allowed"
        )
    if delivery.status not in (DeliveryStatus.APPROVED, DeliveryStatus.DELIVERING):
        raise InvalidState(f"delivery is {delivery.status}", code="delivery_not_approved")
    approval = await deliveries_service.approval_for_delivery(session, delivery.id)
    rendition = await renditions_service.current_rendition(session, delivery.id)
    if (
        approval is None
        or approval.status != ApprovalStatus.APPROVED
        or rendition is None
        or rendition.status != RenditionStatus.SEALED
        or approval.rendition_id != rendition.id
        or approval.fingerprint != rendition.fingerprint
    ):
        raise InvalidState(
            "no approval for the rendition that would leave", code="fingerprint_mismatch"
        )
    if not snapshots_service.is_active(snapshot) or rendition.data_deleted_at is not None:
        raise InvalidState("the approved data has expired", code="snapshot_expired")
    cap = principal.max_delivery_rows
    if cap is not None and (rendition.row_count or 0) > cap:
        raise Forbidden(
            f"this token may deliver at most {cap:,} rows; the approved file has more",
            code="row_cap_exceeded",
        )
    return destination, snapshot, rendition


async def request_delivery_grant(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    delivery: Delivery,
) -> dict[str, Any]:
    _require_carrier(principal)
    assert principal.token is not None
    destination, snapshot, rendition = await _carried(session, principal, delivery)
    issued = await session.execute(
        select(func.count(Grant.id)).where(
            Grant.delivery_id == delivery.id, Grant.kind == GrantKind.CARRY
        )
    )
    if issued.scalar_one() >= settings.carry_grants_per_delivery:
        raise Forbidden(
            f"at most {settings.carry_grants_per_delivery} grants per delivery",
            code="grant_limit",
        )
    # A newer grant replaces this token's own open ones, never another token's.
    open_grants = await session.execute(
        select(Grant).where(
            Grant.delivery_id == delivery.id,
            Grant.kind == GrantKind.CARRY,
            Grant.token_id == principal.token.id,
            Grant.redeemed_at.is_(None),
            Grant.revoked_at.is_(None),
        )
    )
    for earlier in open_grants.scalars():
        earlier.revoked_at = _now()

    raw, _ = generate_opaque_token(32)
    secret = GRANT_PREFIX + raw
    expires_at = _now() + timedelta(seconds=settings.carry_grant_ttl_seconds)
    grant = Grant(
        workspace_id=workspace.id,
        kind=GrantKind.CARRY,
        secret_hash=hash_token(secret),
        snapshot_id=delivery.snapshot_id,
        delivery_id=delivery.id,
        destination_id=destination.id,
        rendition_id=rendition.id,
        token_id=principal.token.id,
        fingerprint=rendition.fingerprint or "",
        files=[entry["path"] for entry in rendition.files or []],
        expires_at=expires_at,
    )
    session.add(grant)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="grant.issued",
        object_type="grant",
        object_id=grant.id,
        details={
            "kind": GrantKind.CARRY,
            "delivery_id": str(delivery.id),
            "destination": destination.slug,
            "fingerprint": rendition.fingerprint,
            "expires_at": expires_at.isoformat(),
        },
    )
    answer: dict[str, Any] = {
        "grant": secret,
        "expires_at": expires_at.isoformat(),
        "delivery_id": str(delivery.id),
        "destination": {
            "slug": destination.slug,
            "platform": (destination.config or {}).get("platform"),
            "account": (destination.config or {}).get("account"),
        },
        # Only tokens carry: the grant's answer reaches the model, so its counts are perturbed.
        "rendition": renditions_service.rendition_view(
            rendition,
            for_agent=True,
            agent_rows=snapshots_service.agent_rows(snapshot)["count"],
        ),
        "redeem": (
            "Redeem once, in your sandbox, never in this conversation: "
            "`padhoc redeem <grant> --out ./delivery` (Python SDK) or redeemDeliveryGrant() "
            "(TypeScript SDK). Upload the files with the platform's API, then call "
            "confirm_delivery with the counts the platform returned."
        ),
    }
    # The grant's answer reaches the model: no URL in it, whatever an admin typed as account.
    withheld: dict[str, Any] = withhold_urls(answer)
    return withheld


async def redeem_delivery_grant(
    session: AsyncSession,
    settings: Settings,
    storage: Storage,
    workspace: Workspace,
    principal: Principal,
    *,
    secret: str,
    ip: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    """REST only. Returns short-lived URLs plus the signed rendition manifest to the SDK."""
    _require_carrier(principal)
    assert principal.token is not None
    found = await session.execute(
        select(Grant).where(
            Grant.workspace_id == workspace.id, Grant.secret_hash == hash_token(secret.strip())
        )
    )
    grant = found.scalar_one_or_none()
    if grant is None or grant.kind != GrantKind.CARRY:
        raise NotFound("unknown delivery grant", code="unknown_grant")
    if grant.token_id != principal.token.id:
        raise Forbidden("this grant was issued to another token", code="grant_not_yours")
    if grant.revoked_at is not None:
        raise InvalidState("this grant was replaced by a newer one", code="grant_revoked")
    if grant.redeemed_at is not None:
        raise InvalidState("this grant was already redeemed", code="grant_used")
    if grant.expires_at <= _now():
        raise InvalidState("this grant has expired; ask for a new one", code="grant_expired")
    delivery = await session.get(Delivery, grant.delivery_id)
    assert delivery is not None
    destination, snapshot, rendition = await _carried(session, principal, delivery)
    if rendition.id != grant.rendition_id:
        raise InvalidState("the approved rendition changed", code="fingerprint_mismatch")

    now = _now()
    grant.redeemed_at = now
    grant.redeemed_ip = (ip or "")[:64] or None
    grant.redeemed_user_agent = (user_agent or "")[:300] or None
    if delivery.status == DeliveryStatus.APPROVED:
        await deliveries_service.mark_delivering(
            session, delivery, result={"redeemed_at": now.isoformat(), "grant_id": str(grant.id)}
        )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="grant.redeemed",
        object_type="grant",
        object_id=grant.id,
        details={
            "delivery_id": str(delivery.id),
            "destination": destination.slug,
            "fingerprint": rendition.fingerprint,
            "rows": rendition.row_count,
            "user_agent": grant.redeemed_user_agent,
        },
    )
    prefix = rendition_prefix(str(workspace.id), str(snapshot.id), str(rendition.id))
    ttl = settings.presign_ttl_seconds
    keys = await session.get(WorkspaceKeys, workspace.id)
    return {
        "grant_id": str(grant.id),
        "delivery_id": str(delivery.id),
        "destination": {
            "slug": destination.slug,
            "platform": (destination.config or {}).get("platform"),
            "account": (destination.config or {}).get("account"),
        },
        "fingerprint": rendition.fingerprint,
        "snapshot_fingerprint": snapshot.fingerprint,
        "manifest": rendition.manifest,
        "signature": rendition.signature,
        "public_key": keys.signing_public_key if keys else None,
        "files": [
            {"path": entry["path"], "url": storage.presign_get(prefix + entry["path"], ttl)}
            for entry in rendition.files or []
        ],
        "expires_at": (now + timedelta(seconds=ttl)).isoformat(),
    }


async def confirm_delivery(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    delivery: Delivery,
    outcome: str,
    platform_ref: str | None,
    counts: dict[str, Any] | None,
    note: str | None,
) -> Delivery:
    """Record what the platform answered. Counts only; Padhoc keeps the agent's word for it."""
    _require_carrier(principal)
    assert principal.token is not None
    if outcome not in ("delivered", "failed"):
        raise ValidationFailed("outcome must be 'delivered' or 'failed'")
    clean: dict[str, int] = {}
    for key, value in (counts or {}).items():
        if (
            key not in COUNT_KEYS
            or not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise ValidationFailed(
                f"counts take non-negative integers for {sorted(COUNT_KEYS)}; got {key!r}"
            )
        clean[key] = value
    redeemed = await session.execute(
        select(Grant.id).where(
            Grant.delivery_id == delivery.id,
            Grant.kind == GrantKind.CARRY,
            Grant.token_id == principal.token.id,
            Grant.redeemed_at.is_not(None),
        )
    )
    if redeemed.first() is None:
        raise InvalidState(
            "redeem a delivery grant before confirming the delivery", code="not_redeemed"
        )
    if delivery.status != DeliveryStatus.DELIVERING:
        raise InvalidState(f"delivery is {delivery.status}", code="delivery_not_delivering")
    rendition = await renditions_service.current_rendition(session, delivery.id)
    confirmation = {
        "outcome": outcome,
        "platform_ref": (platform_ref or "").strip()[:200] or None,
        "counts": clean,
        "rows_sent": rendition.row_count if rendition else None,
        "note": (note or "").strip()[:500] or None,
        "confirmed_at": _now().isoformat(),
    }
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="delivery.confirmed",
        object_type="delivery",
        object_id=delivery.id,
        details=confirmation,
    )
    if outcome == "delivered":
        await deliveries_service.mark_delivered(
            session,
            settings,
            workspace,
            delivery,
            result={"confirmation": confirmation},
            actor=principal.actor(),
        )
    else:
        delivery.result = {**(delivery.result or {}), "confirmation": confirmation}
        await deliveries_service.mark_failed(
            session,
            settings,
            workspace,
            delivery,
            error=f"the agent reported a failed upload: {confirmation['note'] or 'no details'}",
            actor=principal.actor(),
        )
    return delivery
