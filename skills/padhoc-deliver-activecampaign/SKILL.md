---
name: padhoc-deliver-activecampaign
description: Import a redeemed Padhoc rendition (recipe plain_csv) into ActiveCampaign as tagged contacts without re-subscribing anyone. Use after padhoc-deliver step 5 for destinations with platform "activecampaign".
---

# ActiveCampaign

The rendition is a CSV with `email` first and the mapped fields after it.

## Credentials

The account's API URL and an API key of a dedicated ActiveCampaign user **without** the
"resubscribe contacts" permission, in the sandbox environment as `AC_API_URL` and
`AC_API_TOKEN`. That user's permissions are ActiveCampaign's own guard against re-subscribing
people who unsubscribed.

## Upload

Tag rather than subscribe: a contact who unsubscribed from one list could otherwise end up
active on a new one.

1. Tag every contact `padhoc-<snapshot number>-<list name>` (no commas). Only subscribe to a
   list when the destination's `account` names one an admin chose, and never send status 2
   (unsubscribed).
2. `POST /api/3/import/bulk_import` with 1-250 contacts and under 400,000 bytes per request,
   at most 5 requests per second for the whole account. Set `exclude_automations: true` unless
   the user asked for automations to run. An identical body within 24 hours is refused as a
   duplicate, which makes retries safe when batches are built the same way.
3. Poll `GET /api/3/import/info?batchId=...`; add up successes and failures.
4. `confirm_delivery(outcome="delivered", platform_ref=<tag>,
   counts={"received": total, "accepted": ok, "rejected": failed})`.
