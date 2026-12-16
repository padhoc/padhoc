"""The MCP server: deliberately few tools. No tool returns rows or the URL of a file; nothing can
approve. A delivery that waits carries ``review_url``, the page where a person decides (ADR 0017).
Redeeming a delivery grant is REST-only, for the SDK in the agent's sandbox (ADR 0009). Agents
describe questions and lists as structured definitions and Padhoc writes the SQL (ADR 0013).

Every tool authenticates with the agent token in the ``Authorization`` header of the HTTP
request that carried the call, opens its own database session and calls the same service
functions as the REST API. Results are the same JSON shapes.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.config import Settings
from padhoc_core.db import Database
from padhoc_core.db.models import LivingList, Snapshot, Source
from padhoc_core.definitions import ListDefinition, QuestionDefinition
from padhoc_core.definitions.model import Condition
from padhoc_core.enums import TokenKind
from padhoc_core.errors import PadhocError, Unauthorized
from padhoc_core.services import auth as auth_service
from padhoc_core.services import carry as carry_service
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import delivery_views, outbox
from padhoc_core.services import describe as describe_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import living_lists as lists_service
from padhoc_core.services import proposals as proposals_service
from padhoc_core.services import queries as queries_service
from padhoc_core.services import questions as questions_service
from padhoc_core.services import segment_proposals as segments_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import (
    Principal,
    WorkspacePolicy,
    get_keyring,
    get_workspace,
    workspace_policy,
)
from padhoc_core.storage import Storage

log = logging.getLogger("padhoc.mcp")

INSTRUCTIONS = """Padhoc answers questions about your data with protected totals, and turns the list that follows into a
sealed, signed snapshot that other systems fetch by id. You never see rows. Every number describes at least k
people and is slightly perturbed, the same way each time; masked examples show the shape of a list.

You describe what you want with structured definitions; Padhoc writes the SQL. describe_source lists datasets,
column roles (filter, group_by, measures), segments and example definitions.

Typical flow:
1. list_sources, then describe_source / get_dataset.
2. analyze to explore: measures (people, <dataset>:count, <column>:sum, <column>:avg) by up to three dimensions
   (a column, <column>:month or another grain, segment:<slug>), with 'where' conditions. Draw charts and write
   conclusions from the cells in your own environment. Each answer has an id you can cite later, and says what
   people were counted by: where a dataset has a person column, people without a key (no e-mail address, say)
   are counted too; a list from the same 'where' holds only the people with a valid key. A dataset with
   'counts_rows_by' has many rows per person (order lines): ask about it alone, <dataset>:count counts its
   rows, and a row that names no person counts as one person.
3. preview_query with a list definition: the same 'where' as your analysis, plus 'columns' (the key is added),
   optional 'order_by', 'limit' and a 'holdout' fraction kept off the list to measure the effect. Iterate here.
   For a file with one row per dataset row instead of per person (all order lines of a month, a dataset for a
   partner), send "per": "row" and a 'dataset' with 'counts_rows_by'. Only the 'columns' you list leave; the
   key stays inside Padhoc to record whose rows they are, unless you list it. Rows of people without a key are
   left out. You get the number of people and of rows, perturbed per person, and masked examples. It goes to
   S3, feed and plain agent destinations, as CSV.
4. create_snapshot to seal it. Poll get_snapshot until status is "sealed"; read the report.
5. list_destinations, then deliver_snapshot(snapshot_id, destination, list_name, rationale, questions): say why in a
   sentence or two and cite the question ids behind it; the approver reads both. Destinations with their own
   format render the snapshot first (status "rendering"); then a human approves exactly that file in Padhoc,
   or a rule an admin set does. Rules are listed with each destination: a refresh of a list a person approved
   may pass by rule while it stays close to that list (max_change); a new list name always meets a person.
6. get_delivery to follow the status (rendering, pending_approval, approved, delivering, delivered, rejected, failed).
   While it waits for a person, 'review_url' is the page where they decide: give them that link as it is, unless the
   app you work in shows the request itself. They log in there; you cannot approve, so never open it yourself or say
   you will. When it is rejected, 'approval.comment' may say why.

A condition is {"field": "country", "in": ["NL", "BE"]} (operators: eq, ne, in, not_in, gt, gte, lt, lte, between,
is_null, within with 30d/12w/6m/1y up to :asof), {"segment": "slug"}, {"has": "orders", "where": [...],
"within": "180d"} or {"has_no": ...} for people with or without related rows, {"any": [...]} and {"not": {...}}.
If a definition cannot express what you need, propose_segment with a SQL condition; it does nothing until an admin
publishes it in the catalog. Some sources also accept SQL in 'query' (describe_source says so).

Destinations with transport "agent" are yours to deliver: once approved, call request_delivery_grant, redeem the
grant with the Padhoc SDK inside your sandbox (never paste file contents or URLs into this conversation), upload
with the platform's API using credentials from your environment, then confirm_delivery with the platform's counts.
If a destination you need does not exist, propose_destination; it does nothing until an admin activates it.

To keep a list current, save_list once and call refresh_list on your own schedule: each refresh is a sealed child
snapshot, delivered to the list's destination once sealed. get_list shows the series and how each file was approved.

The server enforces the catalog's column roles: identifiers only join, PII and the key column are only tested with
is_null, only exportable columns leave in a list. Pass snapshot ids to other systems; rows never enter this
conversation."""


@dataclass(slots=True)
class ToolContext:
    session: AsyncSession
    settings: Settings
    workspace: Any
    policy: WorkspacePolicy
    principal: Principal
    storage: Storage | None = None

    async def keyring(self) -> Any:
        return await get_keyring(self.session, self.settings, self.workspace.id)


class PadhocMCP:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        jobs: Any,
        storage: Callable[[], Storage | None] | None = None,
    ) -> None:
        self.database = database
        self.settings = settings
        self.jobs = jobs
        self.storage = storage or (lambda: None)
        self.server = MCPServer(
            name="padhoc",
            title="Padhoc",
            instructions=INSTRUCTIONS,
            version="0.1.0",
            website_url="https://github.com/padhoc/padhoc",
        )
        self._register()

    # -- plumbing ----------------------------------------------------------------------------

    @asynccontextmanager
    async def _tool_context(self, ctx: Context[Any, Any]) -> AsyncIterator[ToolContext]:
        headers = ctx.headers or {}
        authorization = headers.get("authorization") or headers.get("Authorization") or ""
        if not authorization.lower().startswith("bearer "):
            raise ToolError(
                "unauthorized: send an agent token as 'Authorization: Bearer ph_agent_...'"
            )
        async with self.database.session() as session:
            token = await auth_service.resolve_api_token(session, authorization[7:].strip())
            if token is None:
                raise ToolError("unauthorized: invalid or revoked token")
            if token.kind not in (TokenKind.AGENT, TokenKind.ADMIN):
                raise ToolError("forbidden: only agent tokens may use the MCP tools")
            workspace = await get_workspace(session, token.workspace_id)
            principal = Principal(token=token)
            tool_ctx = ToolContext(
                session=session,
                settings=self.settings,
                workspace=workspace,
                policy=workspace_policy(workspace, self.settings),
                principal=principal,
                storage=self.storage(),
            )
            try:
                yield tool_ctx
            except PadhocError as exc:
                await session.rollback()
                raise ToolError(_format_error(exc)) from exc
            except Unauthorized as exc:
                await session.rollback()
                raise ToolError(f"unauthorized: {exc}") from exc
            except ToolError:
                await session.rollback()
                raise
            except Exception as exc:
                await session.rollback()
                log.exception("MCP tool failed")
                # The kind only: the text of an unexpected error may quote a row.
                raise ToolError(f"internal_error: {type(exc).__name__}") from exc
            else:
                await session.commit()
                await outbox.flush(session, self.jobs)

    def _register(self) -> None:
        server = self.server
        tool_context = self._tool_context

        def tool(
            name: str, description: str
        ) -> Callable[[Callable[..., Awaitable[dict[str, Any]]]], Any]:
            return server.tool(name=name, description=description, structured_output=True)

        @tool(
            "list_sources",
            "List the data sources this token may query, with key column, key type and row limit.",
        )
        async def list_sources(ctx: Context[Any, Any]) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                items = []
                for source in await sources_service.list_sources(t.session, t.workspace.id):
                    if source.enabled and t.principal.allowed_source(source.id):
                        items.append(
                            {
                                "id": str(source.id),
                                "slug": source.slug,
                                "name": source.name,
                                "type": source.type,
                                "key_column": source.key_column,
                                "key_type": source.key_type,
                                "max_rows": source.max_rows,
                                "default_ttl_days": source.default_ttl_days,
                                "agent_sql": source.agent_sql,
                            }
                        )
                return {"sources": items}

        @tool(
            "describe_source",
            "Describe a source: datasets, columns with their roles (filter, group_by, measures), relations, segments, glossary and example definitions. Never returns rows.",
        )
        async def describe_source(ctx: Context[Any, Any], source: str) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                src = await _source(t, source)
                return await describe_service.describe_source(
                    t.session, t.workspace.id, t.principal, src
                )

        @tool(
            "get_dataset",
            "Full detail of one dataset of a source: every column with type, description, allowed values and roles, plus the segments that apply.",
        )
        async def get_dataset(ctx: Context[Any, Any], source: str, dataset: str) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                src = await _source(t, source)
                return await describe_service.describe_dataset(
                    t.session, t.workspace.id, src, dataset, principal=t.principal
                )

        @tool(
            "analyze",
            "Ask a question: measures (people, <dataset>:count, <column>:sum, <column>:avg) by up to three dimensions (a column, <column>:<grain> with day/week/month/quarter/year, segment:<slug>), among the people that match 'where'. Returns cells; every number describes at least k people and is slightly perturbed, and groups that are too small are withheld. Use the cells for charts and conclusions; cite the returned id when you deliver the list that follows.",
        )
        async def analyze(
            ctx: Context[Any, Any],
            source: str,
            purpose: str,
            measures: list[str],
            by: list[str] | None = None,
            where: list[Condition] | None = None,
            dataset: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                src = await _source(t, source)
                question = await questions_service.analyze(
                    t.session,
                    t.workspace,
                    t.policy,
                    await t.keyring(),
                    t.principal,
                    source=src,
                    purpose=purpose,
                    question=QuestionDefinition(
                        dataset=dataset, where=where or [], measures=measures, by=by or []
                    ),
                )
                return questions_service.question_view(question, source=src)

        @tool(
            "preview_query",
            'Try a list: send a definition (where, columns, order_by, limit, holdout), or SQL in \'query\' where the source allows it. With "per": "row" the definition is a file with one row per row of a dataset (order lines) that leaves with only the listed columns. Returns an approximate count, distributions (not for a file of rows), masked examples, the SQL Padhoc wrote and a plain-language description. Nothing is stored. Iterate here before creating a snapshot; errors list every problem.',
        )
        async def preview_query(
            ctx: Context[Any, Any],
            source: str,
            purpose: str,
            definition: ListDefinition | None = None,
            query: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                src = await _source(t, source)
                return await queries_service.preview(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.policy,
                    await t.keyring(),
                    t.principal,
                    source=src,
                    purpose=purpose,
                    sql=query,
                    definition=definition,
                )

        @tool(
            "create_snapshot",
            "Seal a list or a file of rows (same definition or SQL as preview_query). Returns status 'queued'; poll get_snapshot. ttl_days defaults to the source's default. Pass parent_id when refining an earlier snapshot so the report shows the difference.",
        )
        async def create_snapshot(
            ctx: Context[Any, Any],
            source: str,
            purpose: str,
            definition: ListDefinition | None = None,
            query: str | None = None,
            ttl_days: int | None = None,
            parent_id: str | None = None,
            idempotency_key: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                src = await _source(t, source)
                snapshot = await snapshots_service.create_snapshot(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.policy,
                    await t.keyring(),
                    t.principal,
                    source=src,
                    purpose=purpose,
                    sql=query,
                    definition=definition,
                    ttl_days=ttl_days,
                    parent_ref=parent_id,
                    idempotency_key=idempotency_key,
                )
                return snapshots_service.public_view(
                    snapshot, source=src, for_agent=t.principal.is_token
                )

        @tool(
            "get_snapshot",
            "Status and report of a snapshot: counts, distributions, five masked examples, warnings and the difference with its parent. No rows, no URLs.",
        )
        async def get_snapshot(ctx: Context[Any, Any], snapshot_id: str) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                snapshot = await snapshots_service.get_snapshot(
                    t.session, t.workspace.id, snapshot_id
                )
                if not t.principal.may_read(snapshot.source_id, snapshot.purpose):
                    raise ToolError("unknown_snapshot: snapshot not found")
                src = await t.session.get(Source, snapshot.source_id)
                for_agent = t.principal.is_token
                data = snapshots_service.public_view(snapshot, source=src, for_agent=for_agent)
                deliveries = await deliveries_service.list_deliveries(
                    t.session, t.workspace.id, snapshot_id=snapshot.id, limit=20
                )
                dests = {
                    d.id: d
                    for d in await destinations_service.list_destinations(t.session, t.workspace.id)
                }
                parent = (
                    await t.session.get(Snapshot, snapshot.parent_id)
                    if snapshot.parent_id
                    else None
                )
                data["parent"] = (
                    snapshots_service.summary_view(parent, for_agent=for_agent) if parent else None
                )
                data["deliveries"] = [
                    await delivery_views.describe_delivery(
                        t.session,
                        t.workspace.id,
                        d,
                        destination=dests.get(d.destination_id),
                        snapshot=snapshot,
                        for_agent=for_agent,
                    )
                    for d in deliveries
                ]
                return data

        @tool(
            "list_snapshots",
            "List recent snapshots (id, number, status, rows, fingerprint). Filter by source, status or purpose.",
        )
        async def list_snapshots(
            ctx: Context[Any, Any],
            source: str | None = None,
            status: str | None = None,
            purpose: str | None = None,
            limit: int = 50,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                source_id = (await _source(t, source)).id if source else None
                items = await snapshots_service.list_snapshots(
                    t.session,
                    t.workspace.id,
                    source_id=source_id,
                    status=status,
                    purpose=purpose,
                    limit=limit,
                )
                return {
                    "snapshots": [
                        snapshots_service.summary_view(s, for_agent=t.principal.is_token)
                        for s in items
                        if t.principal.may_read(s.source_id, s.purpose)
                    ]
                }

        @tool(
            "list_destinations",
            "List the destinations an admin has activated, with accepted key types, whether a human must approve, and the transport: 'padhoc' (Padhoc delivers) or 'agent' (you deliver into the named platform account with request_delivery_grant).",
        )
        async def list_destinations(ctx: Context[Any, Any]) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                items = await destinations_service.list_destinations(
                    t.session, t.workspace.id, enabled_only=True
                )
                return {"destinations": [destinations_service.public_view(d) for d in items]}

        @tool(
            "deliver_snapshot",
            "Ask to deliver a sealed snapshot to an activated destination under a list name. Give a short rationale and the ids of the analyze questions behind the list; the approver reads both. Destinations with their own format render it first; then a human approves that exact file, unless a rule an admin set on the destination holds for it (list_destinations shows the rules). Returns the delivery with its status; poll get_delivery.",
        )
        async def deliver_snapshot(
            ctx: Context[Any, Any],
            snapshot_id: str,
            destination: str,
            list_name: str,
            rationale: str | None = None,
            questions: list[str] | None = None,
            idempotency_key: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                snapshot = await snapshots_service.get_snapshot(
                    t.session, t.workspace.id, snapshot_id
                )
                if not t.principal.allowed_source(snapshot.source_id):
                    raise ToolError("unknown_snapshot: snapshot not found")
                dest = await destinations_service.get_destination(
                    t.session, t.workspace.id, destination
                )
                delivery, _approval = await deliveries_service.request_delivery(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.principal,
                    snapshot=snapshot,
                    destination=dest,
                    list_name=list_name,
                    idempotency_key=idempotency_key,
                    keyring=await t.keyring(),
                    storage=t.storage,
                    rationale=rationale,
                    questions=questions,
                )
                await t.session.flush()
                return await delivery_views.describe_delivery(
                    t.session,
                    t.workspace.id,
                    delivery,
                    destination=dest,
                    snapshot=snapshot,
                    for_agent=t.principal.is_token,
                )

        @tool(
            "get_delivery",
            "Status of a delivery: rendering, pending_approval, approved, queued, delivering, delivered, rejected, failed or expired, with the approval decision and the shape of the rendered file. While it waits for a person, review_url is the page to send them to.",
        )
        async def get_delivery(ctx: Context[Any, Any], delivery_id: str) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                delivery = await _delivery(t, delivery_id)
                return await delivery_views.describe_delivery(
                    t.session, t.workspace.id, delivery, for_agent=t.principal.is_token
                )

        @tool(
            "request_delivery_grant",
            "For an approved delivery to a destination with transport 'agent': a single-use grant, valid for minutes. Redeem it with the Padhoc SDK in your sandbox (padhoc redeem <grant>), never in this conversation; the SDK checks the signature and gives your code the approved file. Needs a token an admin allowed to carry deliveries.",
        )
        async def request_delivery_grant(
            ctx: Context[Any, Any], delivery_id: str
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                delivery = await _delivery(t, delivery_id)
                return await carry_service.request_delivery_grant(
                    t.session, t.settings, t.workspace, t.principal, delivery=delivery
                )

        @tool(
            "confirm_delivery",
            "After uploading a redeemed delivery to the platform, report its answer: outcome 'delivered' or 'failed', the platform's reference (audience or list id), and counts (received, matched, accepted, invalid, rejected, skipped). Never include addresses or other row data.",
        )
        async def confirm_delivery(
            ctx: Context[Any, Any],
            delivery_id: str,
            outcome: str,
            platform_ref: str | None = None,
            counts: dict[str, int] | None = None,
            note: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                delivery = await _delivery(t, delivery_id)
                await carry_service.confirm_delivery(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.principal,
                    delivery=delivery,
                    outcome=outcome,
                    platform_ref=platform_ref,
                    counts=counts,
                    note=note,
                )
                return await delivery_views.describe_delivery(
                    t.session, t.workspace.id, delivery, for_agent=t.principal.is_token
                )

        @tool(
            "propose_destination",
            "Propose a platform account you would deliver into with your own credentials (platform: meta, google, klaviyo, activecampaign, linkedin, tiktok or other). It stays inactive until an admin activates it in Padhoc; explain why in the note.",
        )
        async def propose_destination(
            ctx: Context[Any, Any],
            name: str,
            platform: str,
            account: str,
            note: str | None = None,
            accepted_key_types: list[str] | None = None,
            attribute_mapping: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                destination = await proposals_service.propose_destination(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.principal,
                    name=name,
                    platform=platform,
                    account=account,
                    accepted_key_types=accepted_key_types,
                    attribute_mapping=attribute_mapping,
                    recipe=None,
                    note=note,
                )
                return destinations_service.public_view(destination)

        @tool(
            "propose_segment",
            'Propose a segment when a definition cannot express what you need (a sequence, a ratio): a SQL condition over the named datasets, e.g. "(SELECT count(*) FROM orders o WHERE o.customer_id = customers.customer_id) >= 2". It is checked against the catalog but does nothing until an admin publishes it; then use it as {"segment": slug}. Explain why in the note.',
        )
        async def propose_segment(
            ctx: Context[Any, Any],
            source: str,
            slug: str,
            name: str,
            definition: str,
            datasets: list[str],
            description: str | None = None,
            note: str | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                src = await _source(t, source)
                proposal = await segments_service.propose_segment(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.principal,
                    source=src,
                    slug=slug,
                    name=name,
                    definition=definition,
                    datasets=datasets,
                    description=description,
                    note=note,
                )
                return segments_service.proposal_view(proposal)

        # -- living lists (ADR 0011) ------------------------------------------------------------

        @tool(
            "save_list",
            "Save a living list: a list definition (or SQL where the source allows it), purpose and list name, optionally with a destination. Saving moves no data. Saving again under the same name changes the definition (the version goes up). Refresh it with refresh_list whenever your schedule says so; Padhoc keeps no schedule.",
        )
        async def save_list(
            ctx: Context[Any, Any],
            source: str,
            purpose: str,
            name: str,
            definition: ListDefinition | None = None,
            query: str | None = None,
            destination: str | None = None,
            description: str | None = None,
            ttl_days: int | None = None,
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                src = await _source(t, source)
                living = await lists_service.save_list(
                    t.session,
                    t.workspace,
                    t.policy,
                    t.principal,
                    source=src,
                    purpose=purpose,
                    query=query,
                    definition=definition,
                    name=name,
                    description=description,
                    destination_ref=destination,
                    ttl_days=ttl_days,
                )
                return await lists_service.describe_list(
                    t.session, living, for_agent=t.principal.is_token
                )

        @tool(
            "list_lists",
            "The living lists of this workspace: name, purpose, destination, last refresh.",
        )
        async def list_lists(ctx: Context[Any, Any]) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                items = await lists_service.list_lists(t.session, t.workspace.id)
                return {
                    "lists": [
                        lists_service.list_view(item)
                        for item in items
                        if t.principal.may_read(item.source_id, item.purpose)
                    ]
                }

        @tool(
            "get_list",
            "One living list: its definition, its last refreshes with row counts, who entered and left, and how each delivery was approved (person or rule), the destination's rules, and the person-approved delivery that max_change is measured against.",
        )
        async def get_list(ctx: Context[Any, Any], list: str) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                t.principal.require_agent()
                living = await _list(t, list)
                return await lists_service.describe_list(
                    t.session, living, for_agent=t.principal.is_token
                )

        @tool(
            "refresh_list",
            "Seal the list's query again as a child of its last snapshot (the report shows who entered and left). If the list has a destination, the delivery is requested once it is sealed, and the destination's rules or a person decide on that exact file. Returns the queued snapshot; poll get_snapshot or get_list.",
        )
        async def refresh_list(
            ctx: Context[Any, Any], list: str, idempotency_key: str | None = None
        ) -> dict[str, Any]:
            async with tool_context(ctx) as t:
                living = await _list(t, list)
                snapshot = await lists_service.refresh_list(
                    t.session,
                    t.settings,
                    t.workspace,
                    t.policy,
                    await t.keyring(),
                    t.principal,
                    living=living,
                    idempotency_key=idempotency_key,
                )
                return {
                    **snapshots_service.public_view(snapshot, for_agent=t.principal.is_token),
                    "list_id": str(living.id),
                }

    # -- ASGI --------------------------------------------------------------------------------

    def build_transport(self) -> Any:
        """Stateless streamable-HTTP transport, served at exactly ``/mcp`` (no trailing-slash
        redirect, which MCP clients do not follow). DNS-rebinding protection is left to the
        reverse proxy because MCP clients connect from anywhere."""
        from mcp.server.streamable_http_manager import (
            StreamableHTTPASGIApp,
            StreamableHTTPSessionManager,
        )

        self.session_manager = StreamableHTTPSessionManager(
            app=self.server._lowlevel_server,
            json_response=True,
            stateless=True,
            security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        return StreamableHTTPASGIApp(self.session_manager)

    async def tool_manifest(self) -> list[dict[str, Any]]:
        """Names, descriptions and input schemas; snapshot-tested so interface changes show up in PRs."""
        tools = await self.server.list_tools()
        return [
            {"name": tool.name, "description": tool.description, "inputSchema": tool.input_schema}
            for tool in tools
        ]


async def _delivery(t: ToolContext, ref: str) -> Any:
    delivery = await deliveries_service.get_delivery(t.session, t.workspace.id, ref)
    snapshot = await snapshots_service.get_snapshot(t.session, t.workspace.id, delivery.snapshot_id)
    if not t.principal.may_read(snapshot.source_id, snapshot.purpose):
        raise ToolError("unknown_delivery: delivery not found")
    return delivery


async def _source(t: ToolContext, ref: str) -> Source:
    source = await sources_service.get_source(t.session, t.workspace.id, ref)
    if not t.principal.allowed_source(source.id):
        raise ToolError(f"unknown_source: {ref!r} not found")
    return source


async def _list(t: ToolContext, ref: str) -> LivingList:
    living = await lists_service.get_list(t.session, t.workspace.id, ref)
    if not t.principal.may_read(living.source_id, living.purpose):
        raise ToolError(f"unknown_list: {ref!r} not found")
    return living


def _format_error(exc: PadhocError) -> str:
    text = f"{exc.code}: {exc.message}"
    details = exc.details if isinstance(exc.details, dict) else None
    problems = details.get("problems") if details else None
    if problems:
        text += "\n" + "\n".join(
            f"- {p.get('message')}" + (f" (hint: {p['hint']})" if p.get("hint") else "")
            for p in problems
        )
    elif details:
        import json

        text += " " + json.dumps(details, default=str)[:500]
    return text
