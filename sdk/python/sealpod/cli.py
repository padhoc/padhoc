"""``sealpod`` command line: verify snapshots offline, fetch them through a grant."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from sealpod import __version__
from sealpod.client import Client
from sealpod.errors import SealpodError
from sealpod.verify import verify_snapshot_dir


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
    token = args.token or os.environ.get("SEALPOD_TOKEN")
    if not token:
        print("error: pass --token or set SEALPOD_TOKEN", file=sys.stderr)
        return 2
    with Client(args.base_url, token) as client:
        fetched = client.fetch_snapshot(args.snapshot_id, args.out, public_key=args.public_key)
    print(f"OK  snapshot {fetched.snapshot_id} → {fetched.directory}")
    print(f"    fingerprint {fetched.fingerprint}")
    print(f"    rows        {fetched.manifest['rows']['count']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sealpod", description="Sealpod snapshot tools")
    parser.add_argument("--version", action="version", version=f"sealpod {__version__}")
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
    fetch.add_argument("--base-url", default=os.environ.get("SEALPOD_URL", "http://localhost:8000"))
    fetch.add_argument("--token", help="service token (or SEALPOD_TOKEN)")
    fetch.add_argument("--out", type=Path, required=True)
    fetch.add_argument("--public-key")
    fetch.set_defaults(func=_cmd_fetch)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SealpodError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
