---
name: padhoc-deliver
description: Deliver a sealed Padhoc snapshot into a platform yourself (Meta, Google, Klaviyo, ActiveCampaign, LinkedIn, TikTok) without ever putting rows in the conversation. Use whenever a Padhoc destination has transport "agent", or when asked to move a Padhoc list into a marketing platform.
---

# Delivering a Padhoc snapshot yourself

Padhoc hands you approved data by reference. Rows never enter this conversation: you see
counts, shapes and identifiers, and the file only exists inside your sandbox.

## Flow

1. Work out who should get it with `analyze`, then build and seal the list with a definition
   using the same conditions (`preview_query`, `create_snapshot`, `get_snapshot`). When you ask
   for the delivery, pass a short `rationale` and the ids of the questions behind it.
2. `list_destinations`. A destination with `"transport": "agent"` is yours to deliver; its
   `agent` block names the platform, the account and the recipe (file format). If what you need
   is missing, `propose_destination` and tell the user an admin must activate it.
3. `deliver_snapshot`. The status goes `rendering` → `pending_approval`. A human approves the
   exact rendered file; you cannot approve. Give them the delivery's `review_url`, unless the app
   you work in shows the request itself. Poll `get_delivery`.
4. When the status is `approved`, call `request_delivery_grant`. The grant works once and for
   minutes.
5. In your sandbox (a shell or code tool, not this conversation), redeem it:

   ```bash
   PADHOC_URL=https://padhoc.example.com PADHOC_TOKEN=$PADHOC_AGENT_TOKEN \
     padhoc redeem "$GRANT" --out ./delivery --json
   ```

   or in Python:

   ```python
   from padhoc import Client

   with Client(base_url, token) as padhoc:
       delivery = padhoc.redeem_delivery_grant(grant, "./delivery")
       for batch in delivery.batches(10_000):
           ...  # call the platform API with this batch
   ```

   The SDK checks the signature and every hash before it returns. Print counts only.
6. Upload with the platform's API (see the platform skill), using credentials from your
   environment. Never ask the user to paste credentials into the conversation.
7. `confirm_delivery` with `outcome`, the platform's reference (audience or list id) and its
   counts (`received`, `matched`, `accepted`, `invalid`, `rejected`, `skipped`).

## Rules

- Never print, summarize or quote rows, hashes or download URLs. Report counts.
- Never use a platform's own MCP tools to upload rows: they take rows as arguments, which puts
  them in the conversation.
- Hashing is done by Padhoc's recipe. Do not re-hash or transform the file.
- If redemption fails with `grant_expired` or `grant_used`, ask for a new grant; do not retry
  the same one.
- If the platform rejects the upload, `confirm_delivery` with `outcome: "failed"` and a short
  note without personal data.
- Ad platforms need a separate consent for advertising. If the snapshot's purpose is not an
  advertising purpose, stop and tell the user.
