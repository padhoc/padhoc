"""Compose smoke test: one snapshot through the whole chain against a running stack.

    uv run python deploy/smoke.py --base-url http://localhost:8000 --agent-token ... --service-token ...

Exit code 0 means: agent SQL refused by the demo source, a question answered with protected
totals, a structured list previewed and sealed, delivery requested citing the question, approved
by the demo admin, grant issued, files downloaded and verified against the signed manifest.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time

import httpx

from padhoc import Client, verify_snapshot_dir
from padhoc.errors import ApiError

WHERE = [{"segment": "active_fan"}, {"field": "country", "in": ["NL", "BE"]}]
DEFINITION = {"where": WHERE, "columns": ["first_name", "country", "tier"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--agent-token", required=True)
    parser.add_argument("--service-token", required=True)
    parser.add_argument("--admin-email", default="admin@example.com")
    parser.add_argument("--admin-password", default="padhoc-demo-password")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    agent = Client(args.base_url, args.agent_token)
    ws = agent.workspace_id
    source = agent.list_sources()[0]["id"]
    try:
        agent.preview_query(source, "SELECT email FROM marketing_contacts", "marketing")
        print("FAIL: the demo source accepted agent SQL")
        return 1
    except ApiError as exc:
        assert exc.code == "agent_sql_disabled", exc
    try:
        agent.preview(source, "marketing", definition={"columns": ["internal_score"]})
        print("FAIL: non-exportable column was accepted")
        return 1
    except ApiError as exc:
        assert exc.code == "query_rejected", exc

    question = agent.analyze(source, "analysis", ["people"], by=["tier"], where=WHERE)
    assert question["cells"] and "@" not in str(question), question
    print(f"question #{question['number']}: {question['description']}")

    preview = agent.preview(source, "marketing", definition=DEFINITION)
    print(f"preview: about {preview['estimated_rows']} rows: {preview['query']['description']}")

    snapshot = agent.create_snapshot(source, None, "marketing", definition=DEFINITION, ttl_days=1)
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        snapshot = agent.get_snapshot(snapshot["id"])
        if snapshot["status"] in ("sealed", "failed"):
            break
        time.sleep(2)
    if snapshot["status"] != "sealed":
        print(f"FAIL: snapshot is {snapshot['status']}: {snapshot.get('error')}")
        return 1
    print(
        f"snapshot #{snapshot['number']} sealed: {snapshot['rows']['count']} rows, {snapshot['fingerprint']}"
    )

    delivery = agent.deliver_snapshot(
        snapshot["id"],
        "rondo",
        "smoke test",
        rationale="Smoke test of the whole chain.",
        questions=[str(question["number"])],
    )
    assert delivery["status"] == "pending_approval", delivery
    assert delivery["questions"] == [question["id"]], delivery
    with httpx.Client(base_url=f"{args.base_url}/api/v1") as human:
        human.post(
            "/auth/login", json={"email": args.admin_email, "password": args.admin_password}
        ).raise_for_status()
        approval_id = delivery["approval"]["id"]
        decided = human.post(
            f"/workspaces/{ws}/approvals/{approval_id}/approve", json={"comment": "smoke"}
        )
        decided.raise_for_status()
        public_key = human.get(f"/workspaces/{ws}/public-key").json()["public_key"]
    print("approved by the demo admin")

    consumer = Client(args.base_url, args.service_token)
    with tempfile.TemporaryDirectory() as tmp:
        fetched = consumer.fetch_snapshot(snapshot["id"], tmp, public_key=public_key)
        verified = verify_snapshot_dir(tmp, public_key=public_key)
    assert verified.fingerprint == fetched.fingerprint == snapshot["fingerprint"]
    print(f"fetched and verified {verified.rows} rows through a grant")
    assert agent.get_delivery(delivery["id"])["status"] == "delivered"
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
