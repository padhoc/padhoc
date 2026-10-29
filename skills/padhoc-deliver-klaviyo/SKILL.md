---
name: padhoc-deliver-klaviyo
description: Import a redeemed Padhoc rendition (recipe plain_csv) into a Klaviyo list without changing anyone's consent. Use after padhoc-deliver step 5 for destinations with platform "klaviyo".
---

# Klaviyo

The rendition is a CSV whose first column is the key (`email` or `phone`) followed by the
attributes the destination maps, already named as Klaviyo properties.

## Credentials

A private API key in the sandbox environment as `KLAVIYO_API_KEY`, created with `lists:write`
and `profiles:write` only. Do **not** give it `subscriptions:write`: Klaviyo's subscribe
endpoint removes unsubscribe and spam-complaint suppressions, which would silently re-subscribe
people who opted out. Send the header `revision` with the API revision you code against.

## Upload

1. The destination's `account` is the Klaviyo list id. Use it, or create a list per delivery
   named `padhoc-<snapshot number>-<list name>` if the admin asked for that (Klaviyo allows 150
   list creations a day).
2. `POST /api/profile-bulk-import-jobs` with at most 10,000 profiles and 5 MB per job, the list
   in `relationships.lists`. Store each job id before the next call; jobs are not idempotent.
3. Poll each job until it completes; sum `completed_count` and `failed_count`.
4. `confirm_delivery(outcome="delivered", platform_ref=<list id>,
   counts={"received": total, "accepted": completed, "rejected": failed})`.

The import never changes consent. Klaviyo can e-mail "never subscribed" profiles on a list, so
the approval in Padhoc is the consent gate; do not add consent columns yourself.
