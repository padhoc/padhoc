"""Where a source may point. Anyone who owns a workspace can enter a host, and the API and the
worker connect to it from inside the deployment, so the address is checked first:

- never Padhoc's own metadata database (same server and database name as
  ``PADHOC_DATABASE_URL``), nor Padhoc's own role in any other database of that server: its
  credentials are often the quickstart's, and in Compose that role is the server's superuser;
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

# The libpq keywords a source's extra options may set: how the connection to the checked host
# behaves, nothing else. Every other keyword is refused, because libpq would act on it on the
# Padhoc host: connect somewhere else (host, hostaddr, service), read or write host files
# (passfile, sslcert, sslkey, sslrootcert, sslcrl, sslkeylogfile) or use the host's own
# Kerberos credentials (gssencmode, gssdelegation, krbsrvname). Padhoc sets the rest itself.
ALLOWED_OPTIONS = frozenset(
    {
        "keepalives",
        "keepalives_idle",
        "keepalives_interval",
        "keepalives_count",
        "tcp_user_timeout",
        "target_session_attrs",
        "channel_binding",
        "require_auth",
        "sslnegotiation",
        "ssl_min_protocol_version",
        "ssl_max_protocol_version",
    }
)


def refuse(message: str) -> ValidationFailed:
    return ValidationFailed(message, code="source_target_not_allowed")


def check_options(options: dict[str, str]) -> None:
    """Refuses any extra libpq keyword outside ``ALLOWED_OPTIONS``."""
    refused = sorted(key for key in options if key not in ALLOWED_OPTIONS)
    if refused:
        raise ValidationFailed(
            f"connection options may not set {', '.join(refused)}; "
            f"allowed: {', '.join(sorted(ALLOWED_OPTIONS))}",
            code="connection_option_not_allowed",
        )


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
    host: str,
    port: int,
    dbname: str,
    options: dict[str, str],
    metadata_url: str | None,
    *,
    user: str | None = None,
) -> list[str]:
    """``check_host``, plus: not Padhoc's own database or role, and only allowed extra
    options."""
    check_options(options)
    pinned = check_host(host, port)
    if metadata_url:
        own = psycopg.conninfo.conninfo_to_dict(metadata_url)
        own_port = int(own.get("port") or 5432)
        own_database = str(own.get("dbname") or "") == dbname
        own_role = user is not None and str(own.get("user") or "") == user
        if own_port == port and (own_database or own_role):
            own_addresses = resolve(str(own.get("host") or "localhost"), own_port)
            if any(_same_machine(a, b) for a in resolve(host, port) for b in own_addresses):
                if own_database:
                    raise refuse("this is Padhoc's own database, not a source")
                raise refuse(
                    f"{user!r} is Padhoc's own role on this server: give the source a read-only "
                    "role of its own"
                )
    return pinned
