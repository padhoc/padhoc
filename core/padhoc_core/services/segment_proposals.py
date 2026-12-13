"""Segments an agent proposes (ADR 0013).

When a structured definition cannot express what an agent needs (a sequence of orders, a ratio),
the agent proposes a segment: a SQL condition with a name. It is checked against the catalog
but runs nowhere. An admin reads it, adds it to a catalog draft and publishes that draft like
any other catalog change; only then can a definition use it. The same pattern as proposed
destinations: an agent may propose, only an admin activates.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

import sqlglot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlglot import exp
from sqlglot.errors import ParseError

from padhoc_core import audit
from padhoc_core.catalog.schema import Catalog, Segment
from padhoc_core.config import Settings
from padhoc_core.db.models import CatalogVersion, SegmentProposal, Source, Workspace
from padhoc_core.enums import NotificationType
from padhoc_core.errors import Conflict, InvalidState, NotFound, ValidationFailed
from padhoc_core.services import budgets
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import (
    Principal,
    check_length,
    parse_uuid,
    workspace_policy,
)
from padhoc_core.sqlcheck import DIALECTS, sensitive_names
from padhoc_core.sqlfunctions import disallowed_functions
from padhoc_core.sqlsensitive import check_sensitive

_SLUG = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# What an agent may store with a proposal, on every dispatcher (REST and MCP).
MAX_DEFINITION = 8000
MAX_DESCRIPTION = 2000
MAX_NOTE = 1000
MAX_DATASETS = 10


class Status:
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    DECLINED = "declined"


async def propose_segment(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    source: Source,
    slug: str,
    name: str,
    definition: str,
    datasets: list[str],
    description: str | None,
    note: str | None,
) -> SegmentProposal:
    principal.require_agent()
    if not principal.allowed_source(source.id):
        raise NotFound(f"source {source.slug!r} not found", code="unknown_source")
    if not definition.strip():
        raise ValidationFailed("definition must not be empty")
    check_length(definition, "definition", MAX_DEFINITION)
    check_length(description, "description", MAX_DESCRIPTION)
    check_length(note, "note", MAX_NOTE)
    if not 1 <= len(datasets) <= MAX_DATASETS:
        raise ValidationFailed(f"datasets must name 1 to {MAX_DATASETS} datasets")
    template = await sources_service.get_template(session, workspace.id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    if version is None:
        raise InvalidState("the source has no published catalog yet", code="no_catalog")
    catalog = Catalog.model_validate(version.catalog)
    slug = slug.strip()
    if not _SLUG.match(slug):
        raise ValidationFailed("slug must be a lowercase identifier, e.g. repeat_buyer")
    if catalog.segment(slug) is not None:
        raise Conflict(f"segment {slug!r} already exists", code="segment_exists")
    pending = await session.execute(
        select(SegmentProposal).where(
            SegmentProposal.template_id == template.id,
            SegmentProposal.slug == slug,
            SegmentProposal.status == Status.PROPOSED,
        )
    )
    if pending.scalar_one_or_none() is not None:
        raise Conflict(f"segment {slug!r} is already proposed", code="segment_proposed")
    check_condition(
        catalog,
        definition,
        datasets,
        DIALECTS.get(source.type, "postgres"),
        key_column=source.key_column,
        key_type=source.key_type,
    )
    await budgets.claim(
        session,
        principal,
        workspace_id=workspace.id,
        action="proposal.attempt",
        limit=workspace_policy(workspace, settings).rate_limit_proposals_per_hour,
        object_type="source",
        object_id=source.id,
        details={"segment": slug},
    )
    proposal = SegmentProposal(
        workspace_id=workspace.id,
        template_id=template.id,
        source_id=source.id,
        slug=slug,
        name=name.strip()[:200] or slug,
        description=(description or "").strip() or None,
        definition=definition.strip(),
        datasets=list(datasets),
        note=(note or "").strip()[:1000] or None,
        status=Status.PROPOSED,
        proposed_by_token_id=principal.token.id if principal.token else None,
    )
    session.add(proposal)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="segment.proposed",
        object_type="segment_proposal",
        object_id=proposal.id,
        details={"slug": slug, "template": template.slug, "definition": proposal.definition},
    )
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.SEGMENT_PROPOSED,
        title=f"Segment proposed: {proposal.name}",
        body=f"{principal.label} proposes the segment {slug} for {template.name}. Agents can "
        "use it only after an admin adds it to the catalog and publishes.",
        link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/templates/{template.id}",
    )
    return proposal


def check_condition(
    catalog: Catalog,
    definition: str,
    datasets: list[str],
    dialect: str,
    *,
    key_column: str,
    key_type: str | None,
) -> None:
    """A boolean SQL expression over the named datasets' columns; no statements, no tables
    outside the catalog, no functions outside the allow-list, and no PII or key column compared
    with a value: a published segment is trusted, so a proposal must not smuggle in
    ``email = '…'`` for an admin to wave through."""
    if not datasets:
        raise ValidationFailed("name the datasets the segment applies to")
    known = [catalog.dataset(name) for name in datasets]
    missing = [name for name, dataset in zip(datasets, known, strict=True) if dataset is None]
    if missing:
        raise ValidationFailed(f"unknown datasets: {', '.join(missing)}")
    try:
        tree = sqlglot.parse_one(definition, read=dialect)
    except ParseError as exc:
        raise ValidationFailed(f"the condition could not be parsed: {exc}") from exc
    if isinstance(tree, exp.Query | exp.Command) or tree.find(exp.Insert, exp.Update, exp.Delete):
        raise ValidationFailed("a segment is a condition (WHERE …), not a statement")
    for table in tree.find_all(exp.Table):
        if catalog.dataset(table.name) is None:
            raise ValidationFailed(f"{table.name!r} is not a dataset of the catalog")
    columns = {c.name for d in known if d is not None for c in d.columns}
    for table in tree.find_all(exp.Table):
        dataset = catalog.dataset(table.name)
        columns |= {c.name for c in dataset.columns} if dataset else set()
    unknown = sorted({c.name for c in tree.find_all(exp.Column)} - columns - {"asof"})
    if unknown:
        raise ValidationFailed(f"unknown columns: {', '.join(unknown)}")
    blocked = disallowed_functions(tree)
    if blocked:
        raise ValidationFailed(f"functions that are not allowed: {', '.join(blocked).lower()}")
    _check_sensitive_uses(catalog, definition, datasets[0], dialect, key_column, key_type)


def _check_sensitive_uses(
    catalog: Catalog,
    definition: str,
    dataset: str,
    dialect: str,
    key_column: str,
    key_type: str | None,
) -> None:
    """The same rule as agent SQL (``sqlsensitive``), on the condition as a WHERE clause."""
    try:
        wrapped = sqlglot.parse_one(f"SELECT 1 FROM {dataset} WHERE {definition}", read=dialect)
    except ParseError as exc:
        raise ValidationFailed(f"the condition could not be parsed: {exc}") from exc
    if not isinstance(wrapped, exp.Select):
        raise ValidationFailed("a segment is a condition (WHERE …), not a statement")
    check = check_sensitive(wrapped, sensitive_names(catalog, key_column, key_type))
    if check.problems:
        message = check.problems[0][1]
        raise ValidationFailed(
            f"{message}; a segment may test PII and key columns only with IS NULL or joins",
            code="sensitive_filter",
            details={"problems": [{"message": m, "hint": h} for _c, m, h in check.problems]},
        )


async def list_proposals(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    template_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[SegmentProposal]:
    query = select(SegmentProposal).where(SegmentProposal.workspace_id == workspace_id)
    if template_id is not None:
        query = query.where(SegmentProposal.template_id == template_id)
    if status:
        query = query.where(SegmentProposal.status == status)
    result = await session.execute(query.order_by(SegmentProposal.created_at.desc()).limit(200))
    return list(result.scalars())


async def get_proposal(
    session: AsyncSession, workspace_id: uuid.UUID, ref: str | uuid.UUID
) -> SegmentProposal:
    proposal = await session.get(SegmentProposal, parse_uuid(str(ref), "segment proposal"))
    if proposal is None or proposal.workspace_id != workspace_id:
        raise NotFound("segment proposal not found", code="unknown_segment_proposal")
    return proposal


async def decide(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    proposal: SegmentProposal,
    *,
    accept: bool,
    comment: str | None,
) -> SegmentProposal:
    """Accepting adds the segment to the template's open draft (or a new draft copied from the
    published catalog). Nothing changes for agents until an admin publishes that draft."""
    principal.require_manage()
    if proposal.status != Status.PROPOSED:
        raise InvalidState(f"the proposal is {proposal.status}", code="proposal_decided")
    if accept:
        template = await sources_service.get_template(session, workspace.id, proposal.template_id)
        draft = await _open_draft(session, template.id)
        if draft is None:
            published = await sources_service.published_catalog(session, template.id)
            base = Catalog.model_validate(published.catalog) if published else Catalog()
            draft = await sources_service.create_catalog_draft(
                session,
                template,
                catalog=base,
                notes=f"Adds segment {proposal.slug} proposed by an agent",
                created_by=principal.user,
                actor=principal.actor(),
            )
        catalog = Catalog.model_validate(draft.catalog)
        if catalog.segment(proposal.slug) is not None:
            raise Conflict(f"the draft already has a segment {proposal.slug!r}")
        catalog.segments.append(
            Segment(
                slug=proposal.slug,
                name=proposal.name,
                description=proposal.description or "",
                definition=proposal.definition,
                datasets=list(proposal.datasets),
            )
        )
        await sources_service.update_catalog_draft(
            session,
            draft,
            catalog=Catalog.model_validate(catalog.model_dump()),
            notes=None,
            actor=principal.actor(),
        )
        proposal.catalog_version_id = draft.id
    proposal.status = Status.ACCEPTED if accept else Status.DECLINED
    proposal.decided_by_user_id = principal.user.id if principal.user else None
    proposal.decided_at = datetime.now(UTC)
    proposal.decision_comment = (comment or "").strip() or None
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="segment.accepted" if accept else "segment.declined",
        object_type="segment_proposal",
        object_id=proposal.id,
        details={"slug": proposal.slug, "catalog_version_id": str(proposal.catalog_version_id)},
    )
    return proposal


async def _open_draft(session: AsyncSession, template_id: uuid.UUID) -> CatalogVersion | None:
    result = await session.execute(
        select(CatalogVersion)
        .where(CatalogVersion.template_id == template_id, CatalogVersion.status == "draft")
        .order_by(CatalogVersion.version.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def proposal_view(proposal: SegmentProposal) -> dict[str, Any]:
    return {
        "id": str(proposal.id),
        "template_id": str(proposal.template_id),
        "source_id": str(proposal.source_id) if proposal.source_id else None,
        "slug": proposal.slug,
        "name": proposal.name,
        "description": proposal.description,
        "definition": proposal.definition,
        "datasets": list(proposal.datasets or []),
        "note": proposal.note,
        "status": proposal.status,
        "decided_at": proposal.decided_at.isoformat() if proposal.decided_at else None,
        "decision_comment": proposal.decision_comment,
        "catalog_version_id": str(proposal.catalog_version_id)
        if proposal.catalog_version_id
        else None,
        "created_at": proposal.created_at.isoformat(),
    }
