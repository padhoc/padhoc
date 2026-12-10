"""Questions (ADR 0013): totals per group that an agent asks before it builds a list.

A question is a structured definition, never SQL. Padhoc compiles it, the validator checks the
SQL in aggregate mode, the read-only role runs it, and ``disclosure`` protects every number:
cells with fewer than k people are withheld, counts and totals are perturbed the same way each
time the same people are counted. The question and its protected answer are stored, so a
delivery request can cite them and an approver can read them.

People are counted by the root dataset's person column, or by the source's key when the
catalog names none (ADR 0015); the answer says which, because the key leaves out everyone
without one unless the catalog lets their rows count on their own (a row column).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.catalog.schema import Catalog
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import Question, Source, Workspace
from padhoc_core.definitions import (
    CompiledQuestion,
    Dialect,
    QuestionDefinition,
    compile_question,
    describe_question,
    dump,
    parse_question,
)
from padhoc_core.disclosure import MAX_CELLS, Perturber, protect_cells
from padhoc_core.errors import NotFound, ValidationFailed
from padhoc_core.services import queries as queries_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import Principal, WorkspacePolicy, parse_uuid
from padhoc_core.sqlcheck import validate_query

# Raw cells fetched to count what is withheld; the agent gets at most ``MAX_CELLS``.
FETCH_CELLS = 5_000


async def analyze(
    session: AsyncSession,
    workspace: Workspace,
    policy: WorkspacePolicy,
    keyring: WorkspaceKeyring,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    question: QuestionDefinition | dict[str, Any],
) -> Question:
    parsed = parse_question(question)
    await queries_service.enforce_rate_limit(
        session, principal, "analyze", policy.rate_limit_previews_per_hour
    )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="analyze",
        object_type="source",
        object_id=source.id,
        details={"purpose": purpose, "definition": dump(parsed)},
    )
    context = await queries_service.catalog_context(
        session, workspace, principal, source=source, purpose=purpose
    )
    perturber = Perturber.for_workspace(keyring)
    compiled = compile_question(
        context.catalog,
        parsed,
        purpose=purpose,
        key_column=source.key_column,
        dialect=Dialect(context.dialect),
        salt=perturber.salt,
    )
    asof = datetime.now(UTC)
    validated = validate_query(
        compiled.sql,
        catalog=context.catalog,
        views_schema=context.template.views_schema,
        purpose=purpose,
        key_column=source.key_column,
        key_type=source.key_type,
        asof=asof,
        dialect=context.dialect,
        aggregate=True,
    )
    adapter = sources_service.adapter_for(keyring, source)
    columns, rows = await asyncio.to_thread(adapter.sample, validated.resolved, FETCH_CELLS)
    answer = protect_cells(
        compiled,
        [column.name for column in columns],
        rows,
        perturber=perturber,
        k=policy.k_anonymity,
    )
    if len(rows) >= FETCH_CELLS:
        answer["truncated"] = True
    answer["counted_by"] = ", else ".join(
        f"{compiled.dataset}.{column}" for column in compiled.counted_by
    )
    answer["warnings"] = _warnings(answer) + _coverage(context.catalog, source, compiled)
    stored = Question(
        workspace_id=workspace.id,
        number=await _next_number(session, workspace.id),
        source_id=source.id,
        catalog_version_id=context.catalog_version.id,
        purpose=purpose,
        definition=dump(parsed),
        description=describe_question(context.catalog, parsed, dataset=compiled.dataset),
        answer=answer,
        asof=asof,
        created_by_token_id=principal.token.id if principal.token else None,
        created_by_user_id=principal.user.id if principal.user else None,
    )
    session.add(stored)
    await session.flush()
    return stored


def _warnings(answer: dict[str, Any]) -> list[str]:
    """Only from what is published: whether a small group exists, or no group at all, must not
    show."""
    warnings: list[str] = []
    if not answer["cells"]:
        warnings.append(
            f"no group has at least {answer['protection']['min_people']} people; use fewer or "
            "coarser dimensions, or fewer conditions"
        )
    if answer["withheld_values"]:
        warnings.append(
            f"{answer['withheld_values']} totals are withheld: too few values, or one or two "
            "people make up most of them"
        )
    if answer["truncated"]:
        warnings.append(
            f"only the first {MAX_CELLS} groups are shown; narrow the question with 'where' or "
            "fewer dimensions"
        )
    return warnings


def _coverage(catalog: Catalog, source: Source, compiled: CompiledQuestion) -> list[str]:
    """Says when the numbers leave people out. It follows from the catalog alone, never from
    the rows, so it tells nothing about who matched."""
    root = catalog.dataset(compiled.dataset)
    if root is None or root.person_column or root.row_column:
        return []
    column = root.column(source.key_column)
    if column is None or not column.nullable:
        return []
    return [
        f"people are counted by {source.key_column}: rows of {root.name} without one are not "
        "in these numbers (an admin can name a person column or a row column for the dataset "
        "in the catalog)"
    ]


async def _next_number(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    # Serialized on the workspace row, like snapshot numbers.
    await session.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
    )
    result = await session.execute(
        select(func.coalesce(func.max(Question.number), 0)).where(
            Question.workspace_id == workspace_id
        )
    )
    return int(result.scalar_one()) + 1


async def get_question(
    session: AsyncSession, workspace_id: uuid.UUID, ref: str | uuid.UUID
) -> Question:
    """By UUID or by per-workspace number."""
    text = str(ref).strip().lstrip("#")
    question: Question | None
    if text.isdigit():
        result = await session.execute(
            select(Question).where(
                Question.workspace_id == workspace_id, Question.number == int(text)
            )
        )
        question = result.scalar_one_or_none()
    else:
        question = await session.get(Question, parse_uuid(text, "question"))
    if question is None or question.workspace_id != workspace_id:
        raise NotFound(f"question {ref!r} not found", code="unknown_question")
    return question


async def list_questions(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    source_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[Question]:
    query = select(Question).where(Question.workspace_id == workspace_id)
    if source_id is not None:
        query = query.where(Question.source_id == source_id)
    result = await session.execute(
        query.order_by(Question.created_at.desc()).limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


def visible(principal: Principal, question: Question) -> bool:
    """A token reads only questions about its sources and purposes."""
    return principal.allowed_source(question.source_id) and principal.allowed_purpose(
        question.purpose
    )


async def cited_questions(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    principal: Principal,
    source_id: uuid.UUID,
    refs: list[str],
) -> list[Question]:
    """The questions a delivery request cites: same workspace and same source as the list, and
    ones the principal may read."""
    if len(refs) > 10:
        raise ValidationFailed("cite at most 10 questions")
    found: list[Question] = []
    for ref in refs:
        question = await get_question(session, workspace_id, ref)
        if not visible(principal, question):
            raise NotFound(f"question {ref!r} not found", code="unknown_question")
        if question.source_id != source_id:
            raise ValidationFailed(
                f"question #{question.number} is about another source", code="question_mismatch"
            )
        if question not in found:
            found.append(question)
    return found


def question_view(question: Question, *, source: Source | None = None) -> dict[str, Any]:
    """What the agent and the approver see: the definition, a sentence, protected cells."""
    return {
        "id": str(question.id),
        "number": question.number,
        "source": {
            "id": str(question.source_id),
            "slug": source.slug if source else None,
        },
        "purpose": question.purpose,
        "definition": question.definition,
        "description": question.description,
        "asof": question.asof.isoformat(),
        **question.answer,
        "created_at": question.created_at.isoformat(),
    }


def summary_view(question: Question) -> dict[str, Any]:
    return {
        "id": str(question.id),
        "number": question.number,
        "description": question.description,
        "cells": len(question.answer.get("cells", [])),
        "created_at": question.created_at.isoformat(),
    }
