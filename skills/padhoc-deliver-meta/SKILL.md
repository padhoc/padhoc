---
name: padhoc-deliver-meta
description: Upload a redeemed Padhoc rendition (recipe meta_hashed_csv) into a Meta Custom Audience with the Marketing API. Use after padhoc-deliver step 5 for destinations with platform "meta".
---

# Meta Custom Audiences

The rendition is a CSV with one column, `EMAIL` or `PHONE`, already normalized and SHA-256
hashed the way Meta expects (e-mail trimmed and lowercased; phone as digits with country code,
no `+`). Upload it as-is.

## Before the first delivery (one-time, by a human)

- The ad account belongs to a business portfolio, and someone accepted the Custom Audience
  Terms for it in Ads Manager (otherwise every call fails with error 1870090).
- A Business-type Meta app with `ads_management` (Limited Access is enough for your own ad
  account) and a system user token. Keep the token in the sandbox environment as
  `META_ACCESS_TOKEN`; it is never shared with Padhoc or the conversation.

## Upload

Use one long-lived audience per destination and replace its members with each approved
rendition, so people who dropped out of the list leave the audience.

1. If the audience does not exist: `POST /act_<account>/customaudiences` with
   `subtype=CUSTOM`, `customer_file_source=USER_PROVIDED_ONLY` and a neutral name. Never name
   it after health, money or other sensitive traits; Meta flags those (status 471).
2. `POST /<audience_id>/usersreplace` in batches of at most 10,000, with
   `payload={"schema": "EMAIL_SHA256" or "PHONE_SHA256", "data": [[hash], ...]}` and a session:
   `session_id` (a random positive 64-bit integer), `batch_seq` from 1, `last_batch_flag` on the
   last batch, `estimated_num_total`. Finish within 90 minutes; only one replace per audience
   at a time. If Meta rejects the schema name, use `EMAIL` / `PHONE` (its documentation uses
   both).
3. Sum `num_received` and `num_invalid_entries` from the responses.
4. `confirm_delivery(outcome="delivered", platform_ref=<audience_id>,
   counts={"received": ..., "invalid": ...})`.

Meta processes changes for up to 24 hours and reports only an approximate size; do not wait
for a match rate.
