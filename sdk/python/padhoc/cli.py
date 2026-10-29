"""``padhoc`` command line: verify snapshots offline, fetch them through a grant."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from padhoc import __version__
from padhoc.client import Client
from padhoc.errors import PadhocError
from padhoc.verify import verify_snapshot_dir


def _cmd_verify(args: argparse.Namespace) -> int:
    result = verify_snapshot_dir(
        args.directory, public_key=args.public_key, require_data=not args.allow_expired
    )
    if args.json:
        print(
            json.dumps(
                {
                    "ok": result.ok,
                    "snapshot_id": result.snapshot_id,
                    "fingerprint": result.fingerprint,
                    "rows": result.rows,
                    "files_checked": result.files_checked,
                    "membership_checked": result.membership_checked,
                },
                indent=2,
            )
        )
    else:
        print(f"OK  snapshot {result.snapshot_id}")
        print(f"    fingerprint   {result.fingerprint}")
        print(f"    rows          {result.rows}")
        print(
            f"    files checked {len(result.files_checked)} (+ membership index: {'yes' if result.membership_checked else 'no'})"
        )
        if args.public_key is None:
            print("    note: no --public-key given; integrity verified, origin not pinned")
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    token = args.token or os.environ.get("PADHOC_TOKEN")
    if not token:
        print("error: pass --token or set PADHOC_TOKEN", file=sys.stderr)
        return 2
    with Client(args.base_url, token) as client:
        fetched = client.fetch_snapshot(args.snapshot_id, args.out, public_key=args.public_key)
    print(f"OK  snapshot {fetched.snapshot_id} → {fetched.directory}")
    print(f"    fingerprint {fetched.fingerprint}")
    print(f"    rows        {fetched.manifest['rows']['count']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="padhoc", description="Padhoc snapshot tools")
    parser.add_argument("--version", action="version", version=f"padhoc {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    verify = sub.add_parser("verify", help="verify a downloaded snapshot directory offline")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--public-key", help="base64 Ed25519 public key of the workspace to pin")
    verify.add_argument(
        "--allow-expired",
        action="store_true",
        help="accept missing Parquet files (expired snapshot)",
    )
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=_cmd_verify)

    fetch = sub.add_parser("fetch", help="fetch a snapshot through a grant and verify it")
    fetch.add_argument("snapshot_id")
    fetch.add_argument("--base-url", default=os.environ.get("PADHOC_URL", "http://localhost:8000"))
    fetch.add_argument("--token", help="service token (or PADHOC_TOKEN)")
    fetch.add_argument("--out", type=Path, required=True)
    fetch.add_argument("--public-key")
    fetch.set_defaults(func=_cmd_fetch)

    redeem = sub.add_parser(
        "redeem",
        help="redeem a delivery grant in an agent's sandbox; prints counts, never rows",
    )
    redeem.add_argument("grant")
    redeem.add_argument("--base-url", default=os.environ.get("PADHOC_URL", "http://localhost:8000"))
    redeem.add_argument("--token", help="agent token allowed to carry deliveries (or PADHOC_TOKEN)")
    redeem.add_argument("--out", type=Path, required=True)
    redeem.add_argument("--public-key")
    redeem.add_argument("--json", action="store_true")
    redeem.set_defaults(func=_cmd_redeem)
    return parser


def _cmd_redeem(args: argparse.Namespace) -> int:
    token = args.token or os.environ.get("PADHOC_TOKEN")
    if not token:
        print("error: pass --token or set PADHOC_TOKEN", file=sys.stderr)
        return 2
    with Client(args.base_url, token) as client:
        delivery = client.redeem_delivery_grant(args.grant, args.out, public_key=args.public_key)
    summary = {
        "ok": True,
        "delivery_id": delivery.delivery_id,
        "destination": delivery.destination,
        "fingerprint": delivery.fingerprint,
        "header": delivery.header,
        "rows": delivery.row_count,
        "hashed": bool(delivery.manifest.get("hashed")),
        "files": [str(path) for path in delivery.files],
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"OK  delivery {delivery.delivery_id} → {delivery.directory}")
        print(
            f"    destination {delivery.destination.get('platform')} {delivery.destination.get('account')}"
        )
        print(f"    fingerprint {delivery.fingerprint}")
        print(
            f"    rows        {delivery.row_count} in {len(delivery.files)} file(s), columns {delivery.header}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except PadhocError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
