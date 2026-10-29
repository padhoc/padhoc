# Meta Custom Audiences (customer lists) via the Marketing API: what a self-built Padhoc adapter needs

Research date: 2026-10-27. Primary sources are Meta developer docs, retrieved 2026-10-27. Meta's examples now use `v26.0`, so the docs reflect late-2026 state. Meta is moving docs from `developers.facebook.com/docs/marketing-api/...` to `developers.facebook.com/documentation/ads-commerce/marketing-api/...`, and both paths resolve. Third-party sources are flagged and dated where possible.

## 1. Endpoints and mechanics (create, add, replace, remove, schema, hashing, batching, sessions, responses, timing, size, match rate, retention)

### Takeaway
A customer-list audience is created with `POST /act_<AD_ACCOUNT_ID>/customaudiences` (`subtype=CUSTOM`, `customer_file_source`). It is filled by pushing SHA-256-hashed, normalized identifiers in batches of at most 10,000 rows to `POST /<audience_id>/users`, or to `/usersreplace` for an atomic full swap. Sessions (`session_id`, `batch_seq`, `last_batch_flag`) group the batches. Changes can take up to 24 hours. Meta exposes only approximate size bounds and coarse status codes, never per-row match results.

### Cited Findings

**Creating the audience**
- `POST /act_<AD_ACCOUNT_ID>/customaudiences` takes `subtype=CUSTOM` and `customer_file_source`. The allowed values are `USER_PROVIDED_ONLY`, `PARTNER_PROVIDED_ONLY` and `BOTH_USER_AND_PARTNER_PROVIDED`. The doc says there are "currently no restrictions" on which value you pick. Doc examples use `v26.0`. — [Meta: Customer File Custom Audiences guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Optional `audience_labels` exist in two groups:
  - Engaged: `QUALIFIED_LEADS`, `DISQUALIFIED_LEADS`, `APP_USERS`, `TRIAL_USERS`, `ENGAGED_USERS`.
  - Customers: `HIGH_VALUE_CUSTOMERS`, `LOW_VALUE_CUSTOMERS`, `AT_RISK`, `DISENGAGED`, `GENERAL_CUSTOMERS`.
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Other creation parameters include `name`, `description`, `opt_out_link`, `rule`, `lookalike_spec`, `use_in_campaigns` and `enable_fetch_or_create`. `DELETE /{custom_audience_id}` is permanent: ads using the audience stop and cannot be restarted. Error 2656 means deletion failed because lookalikes depend on the audience. — [Meta: Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Per-ad-account limits:
  - "Standard data file custom audiences": 500
  - Lookalike audiences: 500
  - Website custom audiences: 10,000
  - Mobile app custom audiences: 200
  - Records per audience: unlimited, at 10,000 per request
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

**Adding and removing users**
- `POST /<audience_id>/users` takes `payload` (`schema` + `data`) and an optional `session`. The maximum is 10,000 entries per request ("only a maximum of 10000 at a time"). For example, 1 million users need at least 100 requests. — [Meta: /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- Removal uses `DELETE /<audience_id>/users`, or `POST` with `method=DELETE`. Both accept hashed keys or `EXTERN_ID`.
  - `DELETE act_<AD_ACCOUNT_ID>/usersofanyaudience` removes a person from every customer-file audience in the ad account. Meta frames this for opt-outs.
  - Removal may not process if the ad account isn't owned by a business portfolio, if the Custom Audience Terms aren't accepted, or if no match is found.
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Error codes on `/users`:
  - 100: invalid parameter
  - 105: too many parameters
  - 190: invalid token
  - 194: missing required parameter
  - 200: permissions error
  - 368: abusive or disallowed
  - 2635: deprecated Ads API version
  - 2650: failed to update audience
  - 80003: too many calls to this ad account
  - Flagged audiences (status 471) reject membership updates with subcode 1713230.
  - Source: [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)

**Session parameters**
- `session_id` is a positive 64-bit integer that the advertiser generates. It must be unique per ad account and is required for sessions.
- `batch_seq` is 1-based and sequential.
- `last_batch_flag` is a boolean. If it is never sent, "the session ends 90 minutes after the first batch, and later batches are discarded."
- `estimated_num_total` is optional and helps Meta's processing.
- Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences); [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)

**Response fields**
- `/users` returns `audience_id`, `session_id`, `num_received`, `num_invalid_entries` and `invalid_entry_samples` (up to 100). It also returns `subscription_info` for WhatsApp and Messenger. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- Conflict: the guide calls `num_invalid_entries` on `/users` "a range, not an exact count", while the reference types it as int32. On `/usersreplace` the guide describes it as an exact total. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

**Replace Users API (`/usersreplace`)**
- `POST /<CUSTOM_AUDIENCE_ID>/usersreplace` removes all existing users and adds the uploaded set as one operation. Unlike `/users` add and remove calls, it does not reset the ad set learning phase. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Requirements:
  - The audience has fewer than 100 million users and subtype `CUSTOM`.
  - It cannot switch between value-based and non-value-based.
  - `operation_status` must be Normal before starting.
  - No other replace and no `/users` changes may run during the replace.
  - The session limit is 90 minutes, and later batches are rejected.
  - The schema must stay the same across batches.
  - The first batch must have `batch_seq`=1.
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- All `usersreplace` errors use code 2650, with these subcodes:
  - 1870145: update in progress; retry once Normal
  - 1870158: 90-minute timeout; the audience is replaced with whatever was uploaded
  - 1870147: first `batch_seq` not detected
  - 1870159: session already finished
  - 1870148: incomplete update
  - 1870144: audience has 100M or more users
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Status values during a replace are `operation_status` 414 (replace in progress) and 415 (replace failed). — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)

**Schema and keys**
- The full key list is: `EMAIL`, `PHONE`, `GEN`, `DOBY`, `DOBM`, `DOBD`, `LN`, `FN`, `FI`, `ST`, `CT`, `ZIP`, `COUNTRY`, `MADID`, `EXTERN_ID`, `PAGEUID`. Both single-key and multi-key arrays are allowed (e.g. `["EMAIL","PHONE","FN","LN","COUNTRY"]`), and a record can leave a key blank (`""`). — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences); [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- For single keys, the `/users` reference lists `schema` string values `EMAIL_SHA256`, `PHONE_SHA256` and `MOBILE_ADVERTISER_ID`. The guide's key list uses `EMAIL`/`PHONE` and does not list `EMAIL_SHA256`, so the two docs are inconsistent. The array form with plain key names is the documented multi-key path. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/); [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- `PAGEUID` requires `page_ids` and `is_raw: "true"`. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

**Normalization and hashing**
- Use SHA-256 only, with lowercase hex output. `EXTERN_ID`, App/Page-scoped user IDs and `MADID` are not hashed. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Per-key rules:
  - `EMAIL`: trim leading and trailing whitespace, then lowercase.
  - `PHONE`: remove symbols, letters and leading zeros; add the country code if `COUNTRY` isn't specified.
  - `FN` and `LN`: lowercase a–z, no punctuation. These are the only keys that accept UTF-8 special characters, though Roman transliteration matches better.
  - `CT`: lowercase, no punctuation, special characters or spaces.
  - `ZIP`: lowercase, no spaces.
  - `COUNTRY`: lowercase ISO 3166-1 alpha-2.
  - `GEN`: `m` or `f`.
  - `DOBY`: YYYY. `DOBM`: 01–12. `DOBD`: 01–31.
  - Source: [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- `EXTERN_ID` is the advertiser's own ID. It has lower matching precedence than hashed PII, 90-day retention, and is reusable only within one ad account. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Limited Data Use (`data_processing_options: ["LDU"]`) is a California mechanism. Omitting the field or sending an empty array means LDU is off. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

**Timing and usability**
- Changes "usually take up to 24 hours" to apply. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- `operation_status` 441 means the audience is "being populated. Ads can run now, but the size will grow." — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Hightouch (vendor doc, undated, retrieved 2026-10): after a clear and fill, Meta applies membership "in the background, which can take several hours." During that time "Meta discards any rows uploaded to the audience" without reporting an error. Hightouch therefore holds runs for 24 hours by default, configurable from 5 to 48 hours. — [Hightouch: Facebook Custom Audiences](https://hightouch.com/docs/destinations/facebook)
- Klaviyo (updated 2025-07-31): custom audiences "can take 24-48 hours to update in Meta." — [Klaviyo Help: Getting started with Meta Ads](https://help.klaviyo.com/hc/en-us/articles/115005082127-Integrate-Facebook-Audiences-with-Klaviyo)

**Status codes**
- `delivery_status`:
  - 200: active and ready.
  - 300: "This audience is currently inactive and cannot be used", meaning it is too small. No numeric minimum is given.
  - 400 and above: not usable, including for policy reasons.
  - Source: [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- `operation_status`:
  - 0: not available
  - 100: expiring
  - 200: Normal
  - 400: warning
  - 410: no file uploaded
  - 411: low match rate
  - 412: high rate of invalid entries in the last upload
  - 414/415: replace in progress / replace failed
  - 441: populating
  - 450: out of date
  - 470: creator account inactive
  - 471: flagged for integrity
  - 500: needs advertiser action
  - Source: [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)

**Minimum size**
- Meta's API docs give no numeric minimum. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Klaviyo states that "Meta requires at least 100 profiles to create a custom audience." — [Klaviyo Help](https://help.klaviyo.com/hc/en-us/articles/115005082127-Integrate-Facebook-Audiences-with-Klaviyo)
- Third-party guides put both the delivery minimum and the lookalike-source minimum at 100 matched people, with 1,000 to 5,000 recommended for lookalike seeds. These are secondary sources. — [jetfuel.agency lookalike guide 2026](https://jetfuel.agency/meta-lookalike-audiences-guide/); [flighted.co 2026](https://www.flighted.co/blog/meta-lookalike-audiences-complete-guide)

**Match-rate visibility**
- The API exposes `approximate_count_lower_bound` and `approximate_count_upper_bound`, plus `time_content_updated` (last change to membership). There is no exact matched count. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Hightouch computes match rate as `matched_user_count / rows synced` and notes that "the matched numbers are approximated to maintain privacy thresholds." It adds that platforms generally don't display a matched number below about 1,000, and that Meta returns 1k as a default when the audience is too small or data is missing. — [Hightouch](https://hightouch.com/docs/destinations/facebook)
- Status 411 ("low match rate") and 412 ("high rate of invalid entries") are the only match-quality signals in the API. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)

**Retention and expiry**
- `retention_days` runs from 1 to 180. If unset, users are kept indefinitely. It applies only to customer-file audiences. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Customer-file audiences unused in an active ad set for more than two years are flagged as "Expiring" (`operation_status` 100). Audiences that then stay unused for 90 days are deleted. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience); [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Status 450 ("out of date") means the audience has not been used in an ad for 30 or more days, or was created over 90 days ago and never used. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)

### Inferences
- Padhoc's snapshot model fits `/usersreplace` better than add/remove diffing:
  - Each approved snapshot becomes a full replace of one long-lived audience per destination.
  - That avoids resetting the learning phase and avoids per-snapshot audiences.
  - It also stays clear of the 500 customer-file-audience cap per ad account, which "one audience per snapshot" would eventually hit.
- `/usersreplace` imposes constraints the worker must handle:
  - Run at most one replace per audience at a time; use a per-audience lock in the worker.
  - Poll `operation_status` until it returns 200 before starting.
  - Finish all batches within 90 minutes.
  - Always send `last_batch_flag`.
- Identifier normalization for Padhoc keys:
  - E.164 phone `+31612345678` becomes `31612345678` (strip the `+`), then SHA-256.
  - Email is trimmed and lowercased, then SHA-256.
  - Padhoc's internal `id` key only maps to `EXTERN_ID`. That matches only if Meta has already seen the ID (for example via Pixel/CAPI `external_id`) or alongside PII, it expires after 90 days, and it is scoped to one ad account. It is therefore weak as a standalone key, so email and phone should be primary.
- The worker needs the cleartext normalized identifier at push time to compute plain SHA-256. If Padhoc stores only an HMAC index of keys, that cannot be converted to Meta's unsalted SHA-256. The sealed snapshot must therefore keep the identifiers, encrypted, until delivery.
- `session_id` can be derived deterministically from the snapshot/delivery id as a positive 63-bit integer. Note that `session_id` uniqueness is per ad account.
- `invalid_entry_samples` (up to 100) returns hashed identifiers. Under Padhoc's "agents never get rows" rule, these samples must not reach agent-facing reports. Report only `num_received` and `num_invalid_entries` (both counts), plus the approximate size bounds.
- Because Meta silently discards rows during background processing (per Hightouch) and takes up to 24 hours, the adapter should mark a delivery "accepted by Meta". It should not claim "audience ready". A follow-up job can poll `operation_status`, `delivery_status` and the approximate bounds.

### Gaps
- Meta does not publish an official numeric minimum for delivery or lookalike seeds in the API docs I retrieved. The figure of 100 comes from Klaviyo and blogs.
- I found no official statement of exact match-rate display thresholds. The 1,000 figure is Hightouch's.
- `customer_file_source` value definitions (user-collected vs partner-sourced) were not quoted in the retrieved text. The value names imply that `USER_PROVIDED_ONLY` fits a club's own fan data, but confirm against Meta's field description.
- The single-key schema naming conflict (`EMAIL_SHA256` vs `EMAIL`) is unresolved in the docs. Test against the API.

## 2. Can Meta fetch a file from a URL, or is it push-only?

### Takeaway
The API is push-only. Identifiers go inline in the JSON `payload.data` of `/users` or `/usersreplace`, at most 10,000 per request. Neither documented endpoint has a "fileUrl" or remote-fetch parameter, unlike Brevo's contacts import.

### Cited Findings
- `/users` parameters are `payload` (`schema`, `is_raw`, `data` as a list of arrays, `app_ids`, `page_ids`, `ig_account_ids`, `data_source`, `metadata`) and `session`. None of them takes a URL. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- The `data_source.type` enum includes `FILE_IMPORTED`, `COPY_PASTE`, `THIRD_PARTY_IMPORTED`, `CONTACT_IMPORTER` and others. These label how an audience was created; they are not upload mechanisms. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- Large uploads must be split into batches of up to 10,000 under one session. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

### Inferences
- Padhoc's worker must read the sealed snapshot, normalize and hash it, and stream batches to Meta itself. The S3/fileUrl pattern used for Brevo does not apply, so no presigned URL ever needs to leave Padhoc. That is a plus for the "no links" rule.

### Gaps
- I did not verify whether Ads Manager's UI-only "import from partner" options exist in 2026. They are irrelevant to an API adapter in any case.

## 3. Access requirements (app, permissions, access tier, App Review, Business Verification, tokens, Terms, rate limits, API versions)

### Takeaway
To upload to its own ad account, an advertiser needs:
- a Business-type Meta app with `ads_management` (and in practice `business_management`);
- a system user in its Business portfolio with the app and ad account assigned;
- a non-expiring system user token;
- Custom Audience Terms accepted once per ad account by a human.

Since May 2026 the tiers are called "Limited Access" (default) and "Full Access" (via App Review). Full Access is only needed to manage other businesses' ad accounts at scale. The current Marketing API is v26.0 (2026-07-29).

### Cited Findings

**Permissions and access tier**
- Business apps are "automatically approved for standard access" to permissions available to that app type. Standard access to `ads_read`/`ads_management` is "sufficient" if the app manages only your own ad account. Managing other people's ad accounts needs advanced access to `ads_read` and/or `ads_management`. — [Meta: Marketing API authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- Tier rename: "Standard Access" is now Limited Access and "Advanced Access" is now Full Access, under the "Marketing API Access Tier", which was formerly "Ads Management Standard Access". "No code changes are needed." — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
  - The rename date is reported as May 2026: May 4 per a third-party blog, while search snippets cite an official page dated May 5, 2026. — [singhamandeep.com](https://singhamandeep.com/meta-marketing-api-access-tier/)
- Limited Access (default): "Heavily rate-limited per ad account. For development only." It covers unlimited ad accounts where admins or developers act on behalf of ad account admins, with 1 system user and 1 admin system user. — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- Full Access (after App Review): "Lightly rate limited per ad account." It gives access to all Business Manager APIs and 10 system users plus 1 admin system user. — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- Keeping Full/Advanced access requires "at least 500 Marketing API calls in the last 15 days" (down from 1,500) and an "error rate of less than 15% in the last 500 calls". App Review is "on an individual permission and feature basis". Business Verification is required "if your app will access sensitive data". — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- Error 270 means "Ads API request not allowed for apps at development access level". — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Hightouch's documented scopes are `ads_management` ("to create and update your custom audiences") and `business_management` (to list ad accounts, select existing audiences and test the connection). — [Hightouch](https://hightouch.com/docs/destinations/facebook)

**Tokens**
- A system user token "does not expire, so it can be used in long-running scripts or services". System user tokens are "less likely to be invalidated than long-lived user access tokens". — [Meta: Marketing API authentication](https://developers.facebook.com/docs/marketing-api/get-started/authentication)
- User tokens: short-lived tokens expire "in an hour or two", and long-lived ones show "60 days" or "Never". Persistent tokens can be invalidated by a password change or revoked permissions. — [Meta authentication](https://developers.facebook.com/docs/marketing-api/get-started/authentication)
- Hightouch recommends system user tokens because "the OAuth flow requires you to manually refresh this connection every 60 days." — [Hightouch](https://hightouch.com/docs/destinations/facebook)
- Permissions cannot be edited on an existing system-user token, so adding one means generating a new token (Hightouch, per search summary). The system user also needs the app assigned and full control of the ad account; a non-system user must accept the terms first (secondary guides). — [Hightouch](https://hightouch.com/docs/destinations/facebook); [Segment Facebook Custom Audiences (Actions)](https://static1.twilio.com/docs/segment/connections/destinations/catalog/actions-facebook-custom-audiences)

**Custom Audience Terms and business portfolio**
- Terms must be accepted, otherwise the call fails with error 1870090, code 200. The ad account must be linked to a business portfolio / Meta Business Suite, otherwise error 1870050, code 200. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)
- Business users must accept the Custom Audience Terms of Service, which can be checked via the ad account's `tos_accepted` field. — [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Hightouch: accept the terms "in Ads Manager or through the terms URL for each ad account". — [Hightouch](https://hightouch.com/docs/destinations/facebook)

**Rate limits (custom audience business use case)**
- The quota is per ad account per hour: 190,000 (Full access) or 5,000 (Dev tier), plus 40 × the number of active custom audiences, capped at 700,000. — [Meta: Rate limiting](https://developers.facebook.com/docs/marketing-api/overview/rate-limiting)
- The usage header is `X-Business-Use-Case` (call_count, total_cputime, total_time, estimated_time_to_regain_access). Throttle errors are 80000, 80003, 80004 and 80014 ("too many calls from this ad-account"). Guidance is exponential backoff using the header's reset estimate. — [Meta rate limiting](https://developers.facebook.com/docs/marketing-api/overview/rate-limiting)

**API versions**
- Marketing API versions:
  - v26.0: introduced 2026-07-29, available until TBD.
  - v25.0: introduced 2026-02-18, available until TBD.
  - v24.0: introduced 2025-10-08, available until 2026-10-06, so it has expired.
  - "Marketing API version auto-upgrade will be released on July 29, 2026."
  - Graph API versions have longer windows (e.g. v25.0 until 2028-07-29).
  - Source: [Meta Graph API changelog](https://developers.facebook.com/docs/graph-api/changelog/)
- Error 2635 means "Deprecated Ads API version". — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)

### Inferences
- Rate limits are a non-issue for Padhoc's volumes. A 1M-row replace is about 100 calls, against a Dev/Limited floor of 5,000 calls per hour per ad account.
- Pin the API version in the adapter config (`v26.0` today). Marketing API versions now live roughly 12 months (v24: Oct 2025 to Oct 2026), so plan a yearly bump, or rely on auto-upgrade while handling error 2635.
- Preflight checks the adapter can run before the first delivery:
  - `GET /me?fields=id,name` with the token.
  - `GET /act_<id>?fields=tos_accepted,business`, which checks the Terms state and the business-portfolio link.
  - `GET /act_<id>/customaudiences` to confirm read access.
  - This shows the admin "Custom Audience Terms not accepted for this ad account" before any approval is spent.
- The Terms acceptance cannot be done by Padhoc or a token. It is a one-off human step in Ads Manager per ad account. This fits Padhoc's admin-configures-destination model.

### Gaps
- No official App Review timeline (days or weeks) was found for `ads_management` Full Access.
- Whether Business Verification is strictly mandatory for Full Access to `ads_management` in 2026 is not stated explicitly. The retrieved doc says only "if your app will access sensitive data".
- I did not retrieve the exact field shape of `tos_accepted` (it is a map keyed by terms ID), so test it against the API.
- Exact limits for "Limited Access" beyond "heavily rate-limited" are unknown. The rate-limit page uses "Dev tier" (5,000 base), which may or may not equal Limited Access.

## 4. Restrictions and recent changes 2024–2026 (sensitive categories, terms, lookalikes, EU/DMA)

### Takeaway
The material change is Meta's proactive integrity flagging, which rolled out from 2025-09-02. Custom and lookalike audiences that suggest health conditions or financial status get `operation_status` 471. They cannot be used in new campaigns, and since early 2026 they cannot be updated via the API. The Custom Audience Terms were reissued effective 2025-12-03. They name Meta Platforms Ireland as processor for EU data and prohibit health, financial and consumer-report data. The EU DMA "less personalised ads" option (from January 2026) shrinks addressable reach but does not change the upload mechanics.

### Cited Findings

**Integrity flagging (health and financial status)**
- From 2025-09-02, audiences "suggesting health conditions or financial status" are flagged with `operation_status` 471.
  - They cannot be used in new campaigns, and active campaigns using them should be edited or paused.
  - The ad set `effective_status` becomes `WITH_ISSUES`, and `fields_violating_integrity_policy` lists the flagged name, description or rule.
  - Flagged lookalikes depend on their seed audience.
  - A review can be requested in Ads Manager or Audience Manager.
  - Source: [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- Flagged audiences must have their integrity restrictions resolved before memberships can be updated, otherwise subcode 1713230. — [Meta /users reference](https://developers.facebook.com/docs/marketing-api/reference/custom-audience/users/)
- From 2026-01-06, the Marketing API rejects updates to flagged customer-file audiences, and creating or updating lookalikes on flagged seeds fails. This comes from a release-note aggregator and is consistent with subcode 1713230 above. — [Releasebot: Facebook Marketing API release notes](https://releasebot.io/updates/meta/facebook-marketing-api)
- LiveRamp's notice (2025-07-17): Meta alerts went out the week of 2025-07-15, and restrictions began 2025-09-02. Flagged audiences "will not receive new users" and are "blocked from use in new campaigns", but "Meta will not pause your campaigns". Examples are "arthritis", "diabetes", "credit score" and "high income". — [LiveRamp announcement](https://docs.liveramp.com/connect/en/announcement--upcoming-meta-restrictions-on-certain-custom-audiences-and-custom-conversions--7-17-25-.html)

**Custom Audience Terms (effective 2025-12-03, Dutch version retrieved)**
- Contact data is hashed before upload. Meta "verwijdert de Klantenlijstgegevens nadat het overeenstemmingsproces is voltooid" (deletes the customer-list data after matching), subject to settings the customer chooses (Art. 5).
- Prohibited data includes information about children under 13, national ID and credit card numbers, and "gezondheidsinformatie, financiële informatie, informatie uit consumentenrapporten" (health information, financial information, consumer-report information) and other sensitive categories (Art. 2).
- The advertiser must have "alle noodzakelijke rechten en toestemmingen en een wettelijke basis" (all necessary rights and consents and a legal basis) (Art. 1). People who opted out must be removed (Art. 4).
- Eligible uploaders are advertisers, their agencies, Ads API / Custom Audiences API partners, and data partners uploading on an advertiser's behalf (Art. 9). An uploader acting for an advertiser needs authority "namens adverteerder" (on the advertiser's behalf) (Art. 3).
- Audiences may not be sold or passed on (Art. 10).
- For GDPR data the customer is controller and Meta Platforms Ireland Ltd is "Verwerker" (processor) under Meta's Data Processing Terms (Art. 11.a). For the UK, Meta Platforms, Inc. is processor (Art. 11.b).
- Source: [Meta Custom Audience Terms](https://www.facebook.com/legal/terms/customaudience)

**Other 2025–2026 changes (lower confidence)**
- Lookalike creation now requires a valid `lookalike_spec`. Custom audiences in the ad set `exclusions` field were deprecated in favour of `excluded_custom_audiences`. Both come from aggregator and blog summaries and are not verified on Meta pages. — [Releasebot](https://releasebot.io/updates/meta/facebook-marketing-api); [admanage.ai 2026 updates](https://admanage.ai/blog/meta-ads-update)
- One blog reports that August 2026 introduced "exclusion-only" customer-list audiences, which cannot be used for inclusion or converted, and new Customer/Engaged labels. The labels match `audience_labels` in Meta's guide; the exclusion-only type is unverified. — [admakeai.com, Aug 2026](https://admakeai.com/blog/meta-ads-updates-august-2026); [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences)

**EU and DMA**
- On 2025-12-08 the European Commission announced Meta's commitment to give EU users a choice between fully personalised ads and "more limited personalised advertising", rolling out January 2026. — [EC DMA press item](https://digital-markets-act.ec.europa.eu/meta-commits-give-eu-users-choice-personalised-ads-under-digital-markets-act-2025-12-08_en)
- The context was a €200M DMA fine in April 2025 over Meta's "pay or consent" model. — [PYMNTS 2025](https://www.pymnts.com/meta/2025/meta-agrees-to-give-eu-users-more-personalized-ad-choice/)

### Inferences
- For a football fan-data platform, typical segments (season-ticket holders, lapsed buyers, shop customers) are not health or financial categories.
- Segment names and descriptions are scanned, though. Audience names like "fans with payment arrears", "high-income members" or "fans in wheelchair section / accessibility" could trigger 471. The adapter should let admins set neutral audience names and should not push Padhoc's internal snapshot descriptions verbatim.
- 471 should be a first-class delivery failure with code `meta_audience_flagged`. After 2026-01-06, every subsequent replace on that audience will fail until a human resolves it in Ads Manager.
- Under the Terms, the club (advertiser) is controller and Meta Ireland is processor. Padhoc's operator acts on the advertiser's behalf (Art. 3/9). The club needs a lawful basis covering ad matching on Meta, typically consent or legitimate interest with an opt-out. That decision sits with the customer, not Padhoc. Padhoc should carry the snapshot's consent basis into the approval screen.
- Padhoc's sync must honour removals and opt-outs (Art. 4). With `/usersreplace` on each approved snapshot this happens naturally, provided snapshots exclude opted-out fans. There is also `usersofanyaudience` for opt-out propagation.
- DMA "less personalised ads" users in the EU likely see reduced or no delivery from custom audiences. This lowers effective reach and match-to-delivery ratios, but there is no documented API impact.

### Gaps
- No Meta primary source was found on how DMA "less personalised ads" users are treated in customer-list matching or delivery.
- No primary source was found on whether Meta changed rules for third-party or partner uploads specifically in 2024–2026, beyond Terms Art. 3/9/10 and `customer_file_source`.
- The detection method for 471 (name/description/rule versus data-source analysis) is described only partially. Meta lists name, description or rule in `fields_violating_integrity_policy`, while compliance blogs claim it goes deeper; this is unverified.

## 5. How existing third-party tools do it (Hightouch, Census, Segment, Klaviyo, HubSpot, Mailchimp, Zapier, LiveRamp)

### Takeaway
Reverse-ETL tools (Hightouch, Segment, RudderStack, AI Squared) document a "bring your own Meta app + system user token" path. They run it alongside, or in place of, an OAuth login through the vendor's own approved app. Marketing platforms (Klaviyo, HubSpot, Mailchimp) use OAuth "Log in with Facebook" through their own app, which must hold Full/Advanced access to `ads_management`. Data partners like LiveRamp are formal Meta data partners (`PARTNER_PROVIDED_ONLY`).

### Cited Findings
- **Hightouch** (docs undated, retrieved 2026-10):
  - Two auth options, a system user token or OAuth. It recommends the system user token because OAuth "requires you to manually refresh this connection every 60 days".
  - For the token path, the customer creates their own Meta app, assigns it to a system user, and grants `ads_management` + `business_management`.
  - App Review requirements are "typically none" when "accessing your own ad account".
  - Hightouch hashes and normalizes by default.
  - Sync modes are add/remove plus "clear and fill" via replace. Replace fails for audiences over 100M.
  - Source: [Hightouch](https://hightouch.com/docs/destinations/facebook)
- **Segment, RudderStack and AI Squared**: secondary guides say to use a system user access token with `ads_management`, generated in Business Settings. The app is assigned to the system user, which needs full control of the ad account. A non-system user must accept the Terms first. — [Segment (Twilio) docs](https://static1.twilio.com/docs/segment/connections/destinations/catalog/actions-facebook-custom-audiences); [RudderStack](https://www.rudderstack.com/docs/audiences/syncs/facebook-custom-audience/index.md); [AI Squared](https://docs.squared.ai/guides/data-integration/destinations/adtech/facebook-ads)
- **Klaviyo** (2025-07-31): connects via "Connect to Meta Ads". The user logs in with their personal Facebook account tied to the business, and needs "admin access to the Meta ad account" and to accept Meta's terms "if needed". Klaviyo needs over 100 profiles. Removals sync. Updates take 24 to 48 hours. — [Klaviyo Help](https://help.klaviyo.com/hc/en-us/articles/115005082127-Integrate-Facebook-Audiences-with-Klaviyo)
- **HubSpot, Mailchimp and Zapier**: searches surfaced mainly third-party connectors (LeadsBridge for HubSpot, Tray.ai for Mailchimp, Zapier's how-to). None documents the app tier those vendors use. — [LeadsBridge HubSpot→FB CA](https://leadsbridge.com/integrations/hubspot/facebook-custom-audiences); [Tray.ai](https://tray.ai/connectors/facebook-mailchimp-integrations.md); [Zapier blog](https://www.zapier.com/blog/create-custom-audience-in-facebook-from-customer-list)
- **LiveRamp** acts as a data partner and relays Meta's restriction notices to its customers. — [LiveRamp announcement](https://docs.liveramp.com/connect/en/announcement--upcoming-meta-restrictions-on-certain-custom-audiences-and-custom-conversions--7-17-25-.html)
- The Terms explicitly allow "Ads API- of Custom Audiences API-partners" (Ads API or Custom Audiences API partners) and data partners to upload on an advertiser's behalf (Art. 9). — [Meta Custom Audience Terms](https://www.facebook.com/legal/terms/customaudience)

### Inferences
- The OAuth path used by Klaviyo, HubSpot and Mailchimp works on other businesses' ad accounts, so it requires the vendor's app to have Full (Advanced) Access to `ads_management`. That follows from Meta's rule that managing others' ad accounts needs advanced access ([Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)).
- Meta Business Partner badge status is a marketing designation. Nothing found suggests it is required to upload customer lists.

### Gaps
- No primary documentation was found for Census's current Meta auth model, which did not surface in searches. A Fivetran "Activations > Facebook Ads" doc did surface ([Fivetran](https://fivetran.com/docs/activations/destinations/available-destinations/facebook-ads)), which suggests Census's product now lives there. I did not read it.
- No primary documentation was found for HubSpot's or Mailchimp's native Meta audience sync auth or app tier.
- No evidence was found on whether any of these vendors hold a formal Meta partner designation for the Custom Audiences API, or what it entails.

## 6. Bottom line: self-hosted "admin brings own Meta app + system user token" vs a hosted SaaS path

### Takeaway
For self-hosted Padhoc, "admin creates their own Meta Business app + system user token and pastes it in" is viable and is the industry-standard BYO path. Hightouch documents exactly this, and Meta says Standard/Limited access is sufficient for your own ad account. The token does not expire. The remaining human steps are accepting the Custom Audience Terms per ad account and linking the ad account to a business portfolio.

For a hosted SaaS, Padhoc would register its own Business app and use Facebook Login for Business (OAuth). It must pass App Review for Full Access to `ads_management` (and likely `business_management`), probably after Business Verification. To keep access it must sustain at least 500 successful Marketing API calls per 15 days with under 15% errors. The hosted product can still offer the BYO system-user-token option, as Hightouch does.

### Cited Findings
- Standard (now Limited) access to `ads_management` is sufficient if the app manages only your own ad account. Others' accounts need advanced (Full) access through App Review. — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- System user tokens do not expire and suit server-to-server use. — [Meta authentication](https://developers.facebook.com/docs/marketing-api/get-started/authentication)
- The BYO-app + system user token flow is documented by a major vendor, with no App Review "when you're accessing your own ad account". — [Hightouch](https://hightouch.com/docs/destinations/facebook)
- To retain Full Access, an app needs at least 500 Marketing API calls in 15 days and an error rate under 15% over the last 500 calls. Limited Access allows 1 system user + 1 admin system user; Full Access allows 10 + 1. — [Meta authorization](https://developers.facebook.com/docs/marketing-api/overview/authorization)
- Custom Audience Terms acceptance is required per ad account (error 1870090). Its state is readable via `tos_accepted`. — [Meta guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences); [Meta Custom Audience reference](https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/custom-audience)
- The custom-audience rate quota is 5,000 (Dev) or 190,000 (Full) calls per hour per ad account, plus 40 per active audience. — [Meta rate limiting](https://developers.facebook.com/docs/marketing-api/overview/rate-limiting)

### Inferences

**Self-hosted admin setup checklist** (all done by a human in Meta UIs; Padhoc only stores the result encrypted)
1. Have a Business portfolio that owns, or has access to, the club's ad account.
2. Create a Business-type app in developers.facebook.com and add the Marketing API product.
3. In Business Settings, create a system user (regular is enough) and assign it the app and the ad account with full control (manage campaigns).
4. Generate a token with `ads_management` (+ `business_management` if Padhoc should list accounts or audiences), expiry "Never".
5. A human admin accepts the Custom Audience Terms for that ad account in Ads Manager.
6. Paste the token and `act_<id>` into Padhoc's destination config. This matches AGENTS.md: destinations are admin-configured, and the credentials are encrypted.

**Adapter shape**
- Destination config: `ad_account_id`, `audience_id` (or create-on-first-delivery with an admin-chosen name), `api_version`, `customer_file_source` (default `USER_PROVIDED_ONLY`) and encrypted `access_token`.
- Preflight: check the token, `tos_accepted`, and the ad account's business link.
- Delivery: `/usersreplace` in sessions of ≤10,000 rows, multi-key `["EMAIL","PHONE","COUNTRY"]` hashed per Meta rules, `last_batch_flag` on the final batch.
- Follow-up job: poll `operation_status`, `delivery_status` and the approximate bounds.
- Reports: counts and bounds only. Never `invalid_entry_samples` to agents.

**Risks to communicate to the customer**
- Silent row discards during background processing.
- A delay of up to 24 to 48 hours.
- An approximate size only, with no exact match rate.
- Fewer than about 100 matched people means an unusable audience (status 300).
- 471 flags for sensitive-sounding names.
- The audience expires after 2 years unused.
- The API version must be bumped about yearly.

**Hosted SaaS**
- Padhoc's own app would act on many clubs' ad accounts, which requires Full Access via App Review.
- The 500 calls per 15 days maintenance threshold means low-volume early usage could fail to retain Full Access. That argues for keeping BYO tokens as the default early on, and for applying for Full Access only once there is steady multi-tenant traffic.
- OAuth user tokens would need re-auth about every 60 days per Hightouch, unless the flow yields system-user or business tokens. That is another reason the BYO system-user path is operationally simpler.

### Gaps
- There is no published App Review SLA. Anecdotally it takes days to weeks, and I have no reliable source to cite, so leave the timeline as unknown.
- I did not confirm whether Meta's "Facebook Login for Business" can issue business-integration system user tokens to a third-party app in 2026. That would remove the 60-day re-auth for the hosted path.
- I did not confirm whether a Business app in development mode, with no App Review, can call `/customaudiences` and `/users` on its own ad account without error 270. Hightouch implies it can ("typically none"), but test it before promising it to customers.
