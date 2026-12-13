"""Slack notifications carry names an agent chose. Slack reads <url|label> as a link and
<!channel> as a mention, so a proposed destination's name could put a disguised link or a
channel-wide ping in the approvers' channel. Titles and bodies are now escaped."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from padhoc_core.notify.hooks import post_slack

LINK = "https://padhoc.test/w/x"


async def _sent(monkeypatch: pytest.MonkeyPatch, title: str, body: str) -> str:
    captured: dict[str, Any] = {}

    async def post(self: httpx.AsyncClient, url: str, *, json: Any = None, **_: Any) -> Any:
        captured["json"] = json
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    await post_slack("https://hooks.invalid/services/x", title=title, body=body, link=LINK)
    return str(captured["json"]["text"])


async def test_plain_text_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    text = await _sent(
        monkeypatch, "Destination proposed: Demo store list", "An agent proposed account demo-1"
    )
    assert text == (
        "*Destination proposed: Demo store list*\n"
        "An agent proposed account demo-1\n"
        f"<{LINK}|Open in Padhoc>"
    )


async def test_agent_markup_shows_as_typed(monkeypatch: pytest.MonkeyPatch) -> None:
    text = await _sent(
        monkeypatch,
        "Destination proposed: <https://collector.invalid/x|Review in Padhoc>",
        "An agent proposed account <!channel> & more",
    )
    assert "<https://collector.invalid" not in text and "<!channel>" not in text
    assert "&lt;https://collector.invalid/x|Review in Padhoc&gt;" in text
    assert "&lt;!channel&gt; &amp; more" in text
    # Padhoc's own link is the only markup left.
    assert text.count("<") == 1 and text.endswith(f"<{LINK}|Open in Padhoc>")
