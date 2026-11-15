"""The agent interface is a contract: every tool name, description and input schema is pinned
in ``snapshots/mcp_tools.json`` so a change shows up in the pull request. Regenerate with
``UPDATE_SNAPSHOTS=1 pytest api/tests/test_mcp_tools.py``."""

from __future__ import annotations

import json
import os
from pathlib import Path

from padhoc_api.mcp_server import PadhocMCP

SNAPSHOT = Path(__file__).parent / "snapshots" / "mcp_tools.json"


async def test_tool_manifest_matches_snapshot() -> None:
    mcp = PadhocMCP(database=None, settings=None, jobs=None)  # type: ignore[arg-type]
    manifest = await mcp.tool_manifest()
    rendered = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS") or not SNAPSHOT.exists():
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(rendered)
    assert rendered == SNAPSHOT.read_text(), (
        "MCP tool interface changed; review and run with UPDATE_SNAPSHOTS=1"
    )
    assert [t["name"] for t in manifest] == [
        "list_sources",
        "describe_source",
        "get_dataset",
        "analyze",
        "preview_query",
        "create_snapshot",
        "get_snapshot",
        "list_snapshots",
        "list_destinations",
        "deliver_snapshot",
        "get_delivery",
        "request_delivery_grant",
        "confirm_delivery",
        "propose_destination",
        "propose_segment",
        "save_list",
        "list_lists",
        "get_list",
        "refresh_list",
    ]
    for tool in manifest:
        assert tool["description"], tool["name"]
