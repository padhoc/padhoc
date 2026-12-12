"""Where a source may point. Anyone who owns a workspace can enter a host, and the API and the
worker connect to it from inside the deployment, so the address is checked first:

- never Padhoc's own metadata database (same server and database name as
  ``PADHOC_DATABASE_URL``), whose credentials are often the quickstart's;
- never a link-local address (cloud metadata services such as 169.254.169.254), an unspecified
  or a multicast one, or a Unix socket on the Padhoc host.

Private and loopback addresses stay allowed: self-hosted sources live there, the quickstart's
demo source included. The connection is then made to the address that was checked
(``hostaddr``), so a second DNS answer cannot swap it.
"""

from __future__ import annotations

import ipaddress
import socket

import psycopg

from padhoc_core.errors import ValidationFailed

# libpq keywords a source's extra options may not set: they would move the connection away
# from the host that was checked, or read files on the Padhoc host.
TARGET_KEYWORDS = frozenset(
    {
        "host",
        "hostaddr",
        "port",
        "dbname",
        "user",
        "password",
        "service",
        "servicefile",
        "passfile",
        "sslkeylogfile",
    }
)


def refuse(message: str) -> ValidationFailed:
    return ValidationFailed(message, code="source_target_not_allowed")


def resolve(host: str, port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """The addresses a host name stands for, or the address itself."""
    if not host or host.startswith(("/", "@")):
        raise refuse("a source is reached over the network, not a socket on the Padhoc host")
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise refuse(f"host {host!r} does not resolve") from exc
    addresses = []
    for *_rest, sockaddr in found:
        address = ipaddress.ip_address(str(sockaddr[0]).split("%", 1)[0])
        if address not in addresses:
            addresses.append(address)
    return addresses


def _same_machine(
    one: ipaddress.IPv4Address | ipaddress.IPv6Address,
    other: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    return one == other or (one.is_loopback and other.is_loopback)


def check_host(host: str, port: int) -> list[str]:
    """The checked addresses to connect to: refuses link-local, unspecified and multicast."""
    addresses = resolve(host, port)
    for address in addresses:
        if address.is_link_local or address.is_unspecified or address.is_multicast:
            raise refuse(f"{host!r} resolves to {address}, which is not a source address")
    return [str(address) for address in addresses]


def check_postgres(
    host: str, port: int, dbname: str, options: dict[str, str], metadata_url: str | None
) -> list[str]:
    """``check_host``, plus: not Padhoc's own database, and no option that moves the target."""
    moved = sorted(TARGET_KEYWORDS & {key.lower() for key in options})
    if moved:
        raise refuse(f"connection options may not set {', '.join(moved)}")
    pinned = check_host(host, port)
    if metadata_url:
        own = psycopg.conninfo.conninfo_to_dict(metadata_url)
        own_port = int(own.get("port") or 5432)
        if str(own.get("dbname") or "") == dbname and own_port == port:
            own_addresses = resolve(str(own.get("host") or "localhost"), own_port)
            if any(_same_machine(a, b) for a in resolve(host, port) for b in own_addresses):
                raise refuse("this is Padhoc's own database, not a source")
    return pinned
