"""The client's address behind a platform's edge (``PADHOC_CLIENT_IP_HEADER``).

On App Platform ``X-Forwarded-For`` carries DigitalOcean's ingress address and the client is in
``do-connecting-ip``; behind Cloudflare it is ``cf-connecting-ip``. The audit log records the
address a grant or a feed was fetched from, so it should be the client's. Only name a header the
edge sets itself: a client can send any header it likes to a server that is reachable directly.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send


class ClientIPFromHeader:
    def __init__(self, app: ASGIApp, header: str) -> None:
        self.app = app
        self.header = header.strip().lower().encode("latin-1")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            for name, value in scope["headers"]:
                if name == self.header:
                    address = value.decode("latin-1").split(",")[0].strip()
                    if address:
                        port = scope["client"][1] if scope.get("client") else 0
                        scope = {**scope, "client": (address, port)}
                    break
        await self.app(scope, receive, send)
