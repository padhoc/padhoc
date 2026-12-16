# Approving in your own app

Your people can approve deliveries where they already work: your product, an agent platform, an
internal tool. Your server reads what waits, shows it, and passes the decision to Padhoc with an
**approval key** ([ADR 0017](decisions/0017-approval-keys.md)). They need no account in Padhoc.

No app of your own, or an agent such as Claude Code or a chat assistant? Nothing to build: a
delivery that waits has a `review_url`, and the agent gives that link to the person.

## 1. Create the key

In the console: Settings, Tokens, Create token, *Approval key (your app)*. Give it the name people
know your app by (it stands in the audit log) and limit it to the destinations your app delivers
to, with a number of rows. Only a logged-in owner or admin can create one.

Treat it like the secret key of a payment provider: on your server, never in a browser, and never
where an agent can read it. Your agent keeps its own agent token.

## 2. Show what waits

After `deliver_snapshot` your app knows the delivery's id. Rendering may take a few seconds, so ask
until the request is there. `GET /api/v1/auth/me` with the key answers with the workspace's id.

```bash
curl -H "Authorization: Bearer $PADHOC_APPROVAL_KEY" \
  "$PADHOC_URL/api/v1/workspaces/$WORKSPACE/approvals?delivery_id=$DELIVERY"
```

What a person needs to decide:

| Show | Field in `items[0]` |
| --- | --- |
| Where it goes, and as what | `destination.name`, `delivery.list_name` |
| How many | `rendition.rows`, or `snapshot.rows.count` when `rendition` is null |
| What leaves | `rendition.header`, or `snapshot.columns` |
| Who is in it, in words | `snapshot.description` |
| Why, in the agent's words | `delivery.rationale` (show it as a quote: an agent wrote it) |
| What changed since the last one | `snapshot.report.diff` |
| The whole request in Padhoc | `review_url` |

These numbers are exact, for the person. Keep them out of your agent's context: not in a card title
or a message it reads back. The agent has its own, protected numbers.

When `over_row_cap` is true the file is larger than the key may approve: link to `review_url`.

## 3. Pass the decision on

```bash
curl -X POST -H "Authorization: Bearer $PADHOC_APPROVAL_KEY" -H "Content-Type: application/json" \
  "$PADHOC_URL/api/v1/workspaces/$WORKSPACE/approvals/$APPROVAL/approve" \
  -d '{"fingerprint": "sha256:…", "decided_by": {"id": "user-7", "name": "Jesse"}, "comment": "Looks right"}'
```

Use `/reject` to turn it down; the agent reads the `comment`. `fingerprint` is `approval.fingerprint`
of the request you showed, kept with the card, not read again at the click. Take `decided_by` from
your own session, never from what an agent or a browser sends.

| Answer | Meaning |
| --- | --- |
| `409 approval_not_pending` | Already decided, here or in Padhoc, or expired. Read it again and show how it ended |
| `409 fingerprint_mismatch` | The file changed since you showed it. Show the new one |
| `403 row_cap_exceeded` | Larger than the key may approve. Link to `review_url` |
| `404 not_found` | Outside the key's destinations, sources or purposes |

If you got no answer, read the request before you try again: the decision may have landed.

## 4. Let the agent go on

Wake your agent when the decision is made. For decisions made in Padhoc, add a webhook channel with
the event `approval_decided`, or have `get_delivery` read now and then.
