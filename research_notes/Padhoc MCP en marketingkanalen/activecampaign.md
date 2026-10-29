# ActiveCampaign as a Padhoc destination: API v3, bulk import, lists/tags, consent, MCP server

Research date: 2026-10-27. All developers.activecampaign.com reference pages were fetched on this date and reflect the live docs at that time. help.activecampaign.com returned HTTP 403 to the fetcher, so claims from the help center rely on search-result snippets and are marked "(snippet)".

## API v3 basics: base URL, API key auth, OAuth, rate limits

### Takeaway
The REST API v3 is per-account (`https://{account}.api-us1.com/api/3`, shown in Settings > Developer) and authenticated with a per-user `Api-Token` header. That user's permissions decide what the key can do. The whole account shares a limit of 5 requests per second. I found no generally available OAuth for the REST API. OAuth2 exists in App Studio, but there it is used for an app's outbound calls to third-party services.

### Cited Findings
- Every request sends the key in an `Api-Token` header. Example: `curl -H "Api-Token: 123abc-def-ghi" https://123456demo.api-us1.com/api/3/users/me`. The API host (`api-us1.com`) is different from the login host (`activehosted.com`). — [AC API: Authentication](https://developers.activecampaign.com/reference/authentication)
- "Your API key can be found in your account on the Settings page under the 'Developer' tab." "Each user in your ActiveCampaign account has their own unique API key." The page also warns against exposing the key in client-side code. — [AC API: Authentication](https://developers.activecampaign.com/reference/authentication)
- The bulk import reference writes the base URL as `https://{youraccountname}.api-us1.com/api/3`. — [AC API: Bulk import contacts](https://developers.activecampaign.com/reference/bulk-import-contacts)
- Key capabilities follow the user's permissions. Bulk import "needs the contact import permission, or the request returns 403". Changing an unsubscribed list membership needs "the permission to resubscribe contacts", and without it the API returns 422. — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts); [Update list status for contact](https://developers.activecampaign.com/reference/update-list-status-for-contact)
- Rate limit: "5 requests per second per account". Going over returns `429 Too Many Requests` with a `Retry-After` header in seconds, plus `RateLimit-Limit` and `RateLimit-Remaining` headers. The page lists no differences by plan or endpoint. — [AC API: Rate limits](https://developers.activecampaign.com/reference/rate-limits)
- Bulk import has its own rate limits on top: 20 single-contact requests per minute and 100 multi-contact requests per minute (429 when exceeded). — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts)
- A secondary review says the per-account limit is "shared by every integration and user on it", and lists "no OAuth 2.0, no token rotation, no scoped delegated access" as a limitation (dated August 2026, no official changelog cited). — [ZoomInfo Pipeline: ActiveCampaign API review](https://pipeline.zoominfo.com/sales/activecampaign-api)
- App Studio supports "OAuth2, Basic Auth, Token Auth, and Session Auth" as auth types for apps that connect to third-party services. This is outbound auth configuration (authorization_base_url, client_id, client_secret, scopes), not OAuth into the AC REST API. — [AC App Studio: auth object](https://developers.activecampaign.com/docs/auth) (snippet)
- An AC community thread titled "Building with ActiveCampaign's API and need OAuth? Let us know" asks for beta testers via devrel@activecampaign.com. It now redirects, so I could not read its date or status. — [AC community thread](https://community.activecampaign.com/t/building-with-activecampaign-s-api-and-need-oauth-let-us-know/15741) (snippet)
- AC runs a free App Partner Program. Approved apps go through technical review, are listed in the AC marketplace, and get a free sandbox. — [Become an ActiveCampaign App Partner](https://www.activecampaign.com/partner/app) (snippet)
- Reverse-ETL tools connect with the same pair, "enter your ActiveCampaign API URL and API Key", copied from Settings > Developer. — [Fivetran Activations (Census): ActiveCampaign](https://fivetran.com/docs/activations/destinations/available-destinations/activecampaign)

### Inferences
- A Padhoc destination config needs two secrets: the account API URL and the API key. Both go in Padhoc's encrypted credential store. The admin-configured base URL should be validated against `https://*.api-us1.com` (or whatever host AC shows under Settings > Developer) so the API key is never sent to an arbitrary host.
- The key inherits the permissions of the AC user who owns it, so the safest pattern is a dedicated AC user for Padhoc in a user group that has "import contacts" but not "resubscribe contacts". AC itself then refuses any re-subscription, a vendor-side safeguard that Brevo has no equivalent for. (Inference from the permission notes above. I have not verified the group-permission UI.)
- 5 requests per second is shared with every other integration on the account. The worker should honour `Retry-After` and keep its own throughput well below the limit.

### Gaps
- Whether AC accounts are ever hosted on hosts other than `api-us1.com` (EU data residency etc.). The docs show only `api-us1.com`. Read the URL from Settings > Developer rather than building it.
- Official status of OAuth for the REST API as of late 2026. I found no changelog announcing it.

## Bulk import: /import/bulk_import, /import/info, /contact/sync, file/URL import

### Takeaway
`POST /api/3/import/bulk_import` takes 1–250 contacts and a body under 400,000 bytes. Each contact carries its own `subscribe: [{listid}]`, `tags: [names]` and `fields: [{id, value}]`. Processing is asynchronous: the call returns a `batchId`, which you poll with `GET /import/info?batchId=`. Per-row failure reasons arrive only through an optional callback with `detailed_results`. An identical body resent within 24 h is rejected as a duplicate. I found no CSV or file-URL import in the API, unlike Brevo's `fileUrl`.

### Cited Findings
**Request shape and limits** (all from [Bulk import contacts](https://developers.activecampaign.com/reference/bulk-import-contacts))
- Endpoint `POST /import/bulk_import`, 1 to 250 contacts per request. More than 250 returns 400 and nothing is queued. The body must be at most 399,999 bytes; 400,000 bytes or more returns 413.
- Per-contact fields: `email` (required unless `email_hash`, or `phone` with `enable_contacts_without_email`), `email_hash` (from `GET /contacts`; updates a contact without supplying its email), `first_name`, `last_name`, `phone`, `customer_acct_name` (organisation is created if missing), `tags` (array of strings; missing tags are created; no commas allowed), `fields` (array of `{id, value}`; `id` must be an integer from `GET /fields`; multi-value fields use `||foo||bar||`), `subscribe` (array of `{listid}`), `unsubscribe` (array of `{listid}`), `ip`, `job_title`, `open_tracking_optout`, `ua`.
- "This is the only way to add imported contacts to lists": `subscribe` is per contact. "There is no request-level list id"; a list id outside a contact is ignored, and "a nonexistent list is skipped silently".
- A non-integer field `id` or a missing `value` fails validation for the whole request (400).
- Request-level options:
  - `exclude_automations` (default false; by default automations run for imported contacts; setting it true also speeds up the import).
  - `send_webhooks` (if omitted, contact, field and tag webhooks fire but list-subscription webhooks do not).
  - `enable_contacts_without_email`.
  - `exclude_new_field_options` (default false; when true, dropdown, list box, radio and checkbox values are not added as new options).
  - `delete_after` (date after which per-contact status records may be removed, e.g. `2026-12-31` or `+30 days`; unparseable values return 422).
- Callback (optional): `url` and `requestType` (GET or POST) are required. `detailed_results` (POST only) adds `success` and `failures` counts, `failure_reasons`, and `failure_results` (email, code and message per row). `params` and `headers` are `{key, value}` arrays. "The callback is the only way to get per-row failure reasons from an API import."
- Response 200: `{"success":1,"queued_contacts":N,"batchId":"...","message":"Contact import queued"}`. "A 200 means it was accepted, not completed."
- Errors: 400 validation ("JSON payload did not pass validation", with `failureReasons` and a 1-based `contact` index); 400 duplicate ("Failed to persist the JSON payload", where `failureReasons[0]` starts "Duplicate request detected"); 403 (no import permission); 413 (payload too large); 422 (wrong option types); 429; 503 ("import could not be created. Retry.").
- Idempotency: the exact same body resent while the first import is running, or for up to 24 hours if it never finishes, returns the duplicate 400. "Don't retry an accepted request unchanged."
- Matching and upsert: contacts are matched by `email` or `email_hash`. "Existing contacts are updated and new ones are created, so re-importing is safe."
- Rows can also fail for an invalid or missing email, exceeding the account contact limit, a bounced address, or an unsubscribed list the import would add the contact to.
- AC's guidance is to batch up to 250 per request rather than send many small requests, and to use `/contact/sync` for fewer than about 10 contacts.

**Status polling** ([Bulk import status info](https://developers.activecampaign.com/reference/bulk-import-status-info))
- `GET /import/info?batchId={batchId}` returns `status`, `success` ("Ids of the contacts created or updated so far, as strings") and `failure` ("Emails of the rows that were not imported. Only the email is given, not the reason.").
- Status values: `waiting`, `claimed`, `active`, `completed`, `failed` ("can no longer be retried"), `interrupted` ("will not be retried"). `status` can be `false` within about a second of submission. An unknown `batchId` returns `false` with empty lists, not an error. Only `completed` means done: "poll again rather than resubmit".
- For imports started from the app or by integrations, use `GET /import/history`. The page does not state how long status is retained.
- AC's own MCP tool catalogue lists `catalog_list-import-failed-rows`, `catalog_list-contact-import-log-rows`, `catalog_list-import-history` and `catalog_retrieve-a-contact-import-log-row`. This suggests the v3 catalogue now has endpoints for import log and failed rows beyond `/import/info`. — [AC MCP available tools](https://developers.activecampaign.com/page/mcp-available-tools)

**Single-contact upsert** ([Sync a contact's data](https://developers.activecampaign.com/reference/sync-a-contacts-data))
- `POST /contact/sync` creates or updates by email (200 = update, 201 = create). It "never fails with a duplicate-email error". "Only the fields included in the request are changed; omitted fields keep their current values."
- Custom fields go in `fieldValues: [{field, value}]` ("Fields you leave out are not changed"). Tags go in `tags` (names; missing tags are created). Lists go in `lists: [{list, sdate, sendInstantAutoresponder, suppressInstantAutoresponder, sendLastCampaign}]`.
- The page mentions "PUT's plain-text refusal to resubscribe a contact who unsubscribed from a list" among its 422 cases, but does not spell out how sync handles an unsubscribed contact.

**Third-party throughput precedent**
- Fivetran Activations (formerly Census) reports "approximately 37,000 contact records per hour" to ActiveCampaign. It upserts Contacts by Email and can add contacts to lists "by providing an array of identifiers" (integer ID or string ID; an unknown list is an error). It skips rows on the exclusion list with "Row skipped - It is on exclusion list". — [Fivetran Activations: ActiveCampaign](https://fivetran.com/docs/activations/destinations/available-destinations/activecampaign)
- An older help-center article (2020 era) on the Bulk Contact Importer API states the same <400,000-byte payload limit and callback option. — [Use the Bulk Contact Importer API](https://help.activecampaign.com/hc/en-us/articles/360017846539-Use-the-Bulk-Contact-Importer-API) (snippet)

### Inferences
- **No "AC fetches the file" model.** Brevo pulls a CSV from a `fileUrl`. With AC, Padhoc's worker must stream the sealed snapshot itself as JSON batches of at most 250 contacts and under 400 KB. That fits Padhoc's rules: no signed URL to mint or expire, and rows go only from Padhoc's worker to AC.
- **Throughput:** at most 100 multi-contact requests per minute, so at most 25,000 contacts per minute in theory. Pacing should stay below that and below the shared 5 requests per second. A 100k-row snapshot is at least 400 requests, about 4+ minutes before AC-side processing.
- **Idempotency design:** the worker should save each chunk's `batchId` the moment it gets it. If a send ends with an unknown outcome (timeout after send), an identical resend returns "Duplicate request detected" without a `batchId`. Treat that as "already queued" and reconcile via `GET /import/history`, or via contact list membership, instead of mutating the body to force a resend. Making the body deterministic per chunk (fixed ordering) makes the duplicate guard a free retry-safety net.
- **Reporting:** `/import/info` returns contact ids and failed emails. Padhoc should reduce these to counts and masked examples before anything reaches an agent. A callback needs a public Padhoc endpoint, so polling is simpler for self-hosted installs. The callback's `headers` could carry a per-batch HMAC secret if callbacks are used.
- **Mapping:** AC custom fields are addressed by integer `id` (from `GET /fields`), not by name. The adapter should resolve admin-mapped attribute names to field ids up front and refuse unmapped or unknown attributes, matching Brevo's "refuse unknown attributes". Set `exclude_new_field_options: true` so the import cannot create dropdown or checkbox options.
- **Side effects:** imports trigger automations and webhooks by default. For a sealed snapshot push, `exclude_automations: true` and `send_webhooks: false` are the conservative defaults, with an admin opt-in to let automations fire. The question is whether a snapshot push should start customer journeys, for example a "tag added" automation.
- **Brevo parity:** AC's import always updates existing contacts. It has no "updateExistingContacts" toggle and no "emptyContactsAttributes" equivalent; omitted fields are left unchanged, which matches Padhoc's Brevo settings. Sending empty-string values would presumably blank fields, so the adapter should omit null attributes rather than send `""`. I have not verified this for bulk import.
- `delete_after` (for example `+30 days`) lets Padhoc limit how long AC keeps per-row import records. This is a small data-minimisation win.

### Gaps
- Retention period of `/import/info` results. Not documented.
- The exact v3 endpoints behind the MCP catalogue's "import failed rows" and "contact import log rows" tools (not fetched).
- Whether an empty string in `fields[].value` clears a field in bulk import.
- I found no official file or URL CSV import in API v3. I believe it does not exist, but I did not confirm this against an explicit statement.

## Lists vs tags vs custom fields: idiomatic way to mark "this snapshot's audience"; limits

### Takeaway
In AC, lists carry email consent and sender identity (each list needs a `sender_url` and a `sender_reminder`), and campaigns are sent to lists. AC's own guidance is to keep few lists and use tags and segments to target. Starter allows only 5 lists. The idiomatic audience marker is therefore a tag (`padhoc-{n}-{name}`) used in a segment on top of an existing consented list, not a fresh list per snapshot.

### Cited Findings
- `POST /lists` requires `name`, `stringid` (URL-safe), `sender_url` ("The website URL this list is for") and `sender_reminder` ("A reminder for your contacts as to why they are on this list and you are messaging them"). Optional fields include `send_last_broadcast`, `subscription_notify`, `unsubscription_notify`, `channel` (`email`/`sms`) and sender address fields. "Adding new lists may be subject to limits based on your account's tier." "A user group needs to be assigned to the list" for it to show in the UI. 403 reads "You do not have permission to create lists." — [AC API: Create a list](https://developers.activecampaign.com/reference/create-new-list)
- On the pricing page, Lists are "Up to 5" on Starter and included on Plus, Pro and Enterprise. — [AC Pricing](https://www.activecampaign.com/pricing)
- "Starter plans are limited to five lists". Plus, Pro and Enterprise have no list limit. The help center advises few lists and segments instead: "Tags are an excellent alternative to list-based organization". — [Create an email marketing list](https://help.activecampaign.com/hc/en-us/articles/360000030559) (snippet); [Lists vs Tags](https://help.activecampaign.com/hc/en-us/articles/115001351404-Lists-vs-Tags) (snippet)
- Tags in bulk import are names; missing tags are created automatically, and names cannot contain commas. — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts)
- Custom fields are referenced by integer id and can be linked to specific lists (`create_contact_field_relationship` in AC's MCP tools). — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts); [AC MCP available tools](https://developers.activecampaign.com/page/mcp-available-tools)
- Fivetran Activations lists "Lists" as an object "coming soon" but supports adding contacts to lists during a contact sync. Tags are not mentioned. — [Fivetran Activations: ActiveCampaign](https://fivetran.com/docs/activations/destinations/available-destinations/activecampaign)

### Inferences
- **Recommended AC adapter model:** tag every snapshot row with `padhoc-{number}-{name}` (comma-free). If the admin configures it, also add the contact to one admin-configured, already-consented list. Do not create a new list per snapshot. The marketer then sends to "List X, segment: has tag padhoc-12-…".
  - This survives the Starter cap of 5 lists.
  - It avoids minting new lists with a `sender_reminder` that would falsely claim why contacts are on them.
  - It sidesteps the per-list consent problem described in the next section.
- **Option B** (closer to Brevo parity): create a fresh list per snapshot. This needs `sender_url` and `sender_reminder` per list, which the admin would have to configure. It hits the Starter 5-list cap and multiplies lists in the account against AC's own guidance.
- Tags are additive and never expire. Over time the account accumulates `padhoc-*` tags. A cleanup or retention policy may be needed; tag deletion via API exists in AC's catalogue, but Padhoc's "nothing is overwritten" rule applies to Padhoc's own storage, not to the destination.

### Gaps
- No official numeric limit on tags or custom fields per plan was found. The pricing page says custom fields are "included" on all plans with no number.
- Whether Starter's "5 segments" limit, reported by third parties, is real. That would constrain the tag-plus-segment model on Starter.

## Consent: list status, importing/syncing unsubscribed contacts, re-subscription safeguards, double opt-in, GDPR fields, account-wide vs per-list unsubscribe, exclusion list

### Takeaway
AC's consent is per list: membership status is 0 unconfirmed, 1 active, 2 unsubscribed, 3 bounced. On top sits an account-wide exclusion list, filled when someone clicks "unsubscribe from all" or an admin adds them. The bulk importer refuses to re-subscribe contacts who are unsubscribed, bounced or unconfirmed on the target list, or who are on the exclusion list. The `/contactLists` API refuses re-subscription (422) unless the API user has the "resubscribe" permission.

The risk: a contact unsubscribed from list A but not from all lists can apparently be subscribed as active to a brand-new list B. Brevo has no such gap because its blacklist is contact-level.

### Cited Findings
- List membership statuses: 0 unconfirmed, 1 active, 2 unsubscribed, 3 bounced. Unsubscribing keeps the membership with status 2; "No unsubscribe reason is recorded; this endpoint cannot set one." — [Update list status for contact (POST /contactLists)](https://developers.activecampaign.com/reference/update-list-status-for-contact)
- Re-subscribe safeguard: changes to an unsubscribed membership need "the permission to resubscribe contacts", "whatever status you send, including another unsubscribe". Without it the request fails with 422: "Unsubscribed contact cannot be re-subscribed through API." — [POST /contactLists](https://developers.activecampaign.com/reference/update-list-status-for-contact)
- With an API key, `sourceid` "is stored as 4 (API) whatever you send, unless you send the number 8 (SMS)". Status 0 (unconfirmed) and 3 (bounced) are "accepted and stored as sent". The page does not describe a double opt-in flow. — [POST /contactLists](https://developers.activecampaign.com/reference/update-list-status-for-contact)
- Bulk import skip rules:
  - "If the contact is already on the list as unconfirmed, bounced, or unsubscribed, or is on the exclusion list, the subscription is skipped."
  - "For bounced, unsubscribed, and excluded contacts, every `subscribe` entry on that contact is skipped."
  - The row is a partial success: the contact is still created or updated, `/import/info` lists it under `success`, and a `detailed_results` callback reports it as a failure with code 104 (bounced), 116 (unsubscribed or unconfirmed) or 130 (exclusion list).
  - "Emails on the 'Email Exclusions' list are skipped."
  - Source: [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts)
- `subscribe` adds contacts "with status active". No double opt-in confirmation is triggered by the importer (the doc describes none). — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts)
- CSV import (UI) with "update existing contacts" and "import as active" adds contacts to the list "unless they previously unsubscribed from all lists or from that specific list". — [Help: CSV import to a list](https://help.activecampaign.com/hc/en-us/articles/360021833819-During-a-CSV-import-to-a-list-will-checking-update-existing-contacts-and-import-as-active-add-contacts-as-active-to-the-list) (snippet)
- Exclusion list: addresses kept out of all direct and automated campaigns. Admins can add addresses for all lists or for specific lists, and import CSVs to exclude many at once. Contacts who click the all-lists unsubscribe link are added to it. Entries from AC's internal account-level exclusion list (e.g. spam complaints) are handled separately. — [Help: Exclusion list overview](https://help.activecampaign.com/hc/en-us/articles/207362110) (snippet); [Help article 4408226970258](https://help.activecampaign.com/hc/en-us/articles/4408226970258) (snippet)
- A contact who later resubscribes through a form can receive campaigns again. — [Help: avoid sending to a contact who no longer wants emails](https://help.activecampaign.com/hc/en-us/articles/115000337910) (snippet)
- Community (unverified): "Import as Excluded" only adds the address to the exclusion list. It does not unsubscribe the contact, and the contact keeps counting toward the contact limit. — [AC community thread](https://community.activecampaign.com/t/importing-existing-contacts-for-exclusion/27534) (snippet)
- GDPR: AC's public GDPR page mentions a consent guide and integrating Shopify/BigCommerce "Accepts Marketing" fields. I found no API-documented, first-class GDPR consent field on the contact object. — [AC GDPR plan](https://www.activecampaign.com/legal/gdpr-updates/our-plan) (snippet)
- Fivetran Activations skips exclusion-list rows ("The record you're attempting to update appears on your ActiveCampaign instance's Exclusion List and can't be updated"). — [Fivetran Activations: ActiveCampaign](https://fivetran.com/docs/activations/destinations/available-destinations/activecampaign)

### Inferences
- **Per-list consent gap.** The skip rule is keyed to "already on the list as unsubscribed" plus the exclusion list. A contact who unsubscribed only from "Newsletter" (not "all lists") probably gets `active` on a fresh `padhoc-12-…` list and could then be mailed. The CSV help snippet ("unless they previously unsubscribed from all lists or from that specific list") supports this reading.
  - The second sentence of the bulk doc ("For bounced, unsubscribed, and excluded contacts, every subscribe entry on that contact is skipped") might mean contact-level suppression. It is ambiguous; test it in a sandbox.
  - Until it is verified, a fresh-list-per-snapshot adapter must not assume Brevo-like global suppression.
- **Mitigations, in order of preference:**
  1. Tag-only import plus segment on an existing consented list (no `subscribe` at all), so AC's own per-list status governs who gets mailed.
  2. If subscribing, only to one admin-chosen list whose consent basis matches the snapshot.
  3. Run the Padhoc AC user without the "resubscribe contacts" permission.
  4. Never send `unsubscribe` arrays or `status: 2`, the analogue of "never touch the blacklist". Padhoc should neither grant nor revoke consent.
- **Reporting to agents:** report skip codes 104, 116 and 130 as counts ("n rows not subscribed: unsubscribed/unconfirmed; m on exclusion list"), never as emails. The 116/130 counts show consent drift between the customer's DB and AC.
- **Double opt-in:** the API import does not send confirmation emails. If the customer needs DOI, the snapshot should only contain already-consented rows, which is Padhoc's approval step. Writing `status 0` (unconfirmed) is possible via `/contactLists` but does not trigger a DOI email per the docs.
- **GDPR:** with no native consent object, a Padhoc adapter could write consent provenance into an admin-mapped custom field (e.g. "padhoc_snapshot", "consent_source"). This is a design option, not an AC feature.

### Gaps
- Sandbox test needed: does bulk import with `subscribe` to a new list succeed for a contact unsubscribed from a different list, but not from all?
- No v3 API endpoint for reading or writing the exclusion list was found in this research. The v1 API historically had one; not verified.
- Whether contacts with no list membership (tag-only) count toward the plan's contact limit.

## ActiveCampaign's MCP server: official? remote/local? auth? tools? bulk import?

### Takeaway
Yes, it is official. AC runs a hosted remote MCP server, announced June 17, 2025, and available on all plans. Each account gets a Remote MCP URL under Settings > Developer and connects through a login-and-approve flow in Claude, ChatGPT or Cursor. As of 2026-10-23 AC's tool page lists 396 tools, including `bulk_import_contacts` (write) and `add_contact_to_list`, which can set Active, Unsubscribed or Unconfirmed. An AI agent can therefore write contacts in bulk directly into AC, which is the opposite of Padhoc's "agents never get rows" stance.

### Cited Findings
- "ActiveCampaign's remote MCP server makes it easy for AI agents to understand, store, and use customer context". Supported clients: Claude, ChatGPT and Cursor. Page last updated 2025-10-09. — [AC Developers: MCP](https://developers.activecampaign.com/page/mcp)
- Setup: "Copy your Remote MCP URL – this is unique to your account" from Settings > Developer. "You'll be guided through providing your ActiveCampaign login credentials and approving this connection." Corporate Claude accounts need an administrator to approve the connection first. — [AC Developers: Connect Claude](https://developers.activecampaign.com/page/connect-claude)
- Help center: the server "enables a connection between ActiveCampaign data and AI tools like ChatGPT and Claude". The Remote MCP URL option only appears when ActiveCampaign branding is turned on. Available on Starter, Plus, Pro and Enterprise. Announced June 17, 2025. — [Help: Get started with the AC MCP Server](https://help.activecampaign.com/hc/en-us/articles/22566179229596-Get-started-with-the-ActiveCampaign-MCP-Server) (snippet); [AC community: Introducing the AC MCP Server (June 17, 2025)](https://community.activecampaign.com/product-updates/introducing-the-activecampaign-mcp-server-june-17-2025-2948) (snippet)
- The pricing page lists MCP as included on all four plans. — [AC Pricing](https://www.activecampaign.com/pricing)
- Tool page (dated October 23, 2026): 396 tools, 90 "core" and 306 "API catalog". Relevant tools:
  - `bulk_import_contacts` (Write): creates or updates 10+ contacts in one request, with tags, field values and list subscriptions.
  - `bulk_import_status_list` (Read).
  - `create_or_update_contact`, `update_contact`, `catalog_create-a-new-contact`.
  - `add_contact_to_list` (Write; manages subscription status: Active, Unsubscribed, Unconfirmed).
  - `get_contact_list_memberships`, `create_list`, `update_list`.
  - `create_contact_tag`, `add_tag_to_contact`.
  - `create_contact_custom_field`, `create_field_options`, `create/update_contact_field_value`.
  - Import-log read tools.
  - No dedicated unsubscribe or resubscribe tool.
  - Source: [AC Developers: MCP available tools](https://developers.activecampaign.com/page/mcp-available-tools)
- AC blog (October 15, 2026): "nearly 300 connected tools". It says the server can "execute bulk operations across multiple contacts" and "create new contacts, or update existing ones from inside the chat". "Over 7,000 customers connected ChatGPT or Claude within the first 60 days." No safeguards, confirmations or scopes are described. — [AC blog: MCP Servers](https://www.activecampaign.com/blog/mcp-server)
- A third-party post (Jul 17, 2026) calls it AC's official remote server and notes "the OAuth connection has had reliability hiccups reported on some clients". — [Carly: ActiveCampaign MCP](https://www.usecarly.com/blog/activecampaign-mcp/)
- Community and third-party servers exist and use API URL plus key env vars: HighLiuk (58 tools), AlexlaGuardia (33 tools), CData (read-only, JDBC), Composio (lists a "Bulk Import Contacts" tool). AC also publishes a separate official Postmark MCP for transactional email. — [GitHub HighLiuk](https://github.com/HighLiuk/mcp-server-activecampaign); [GitHub AlexlaGuardia](https://github.com/AlexlaGuardia/MCP-Activecampaign); [GitHub CData](https://github.com/CDataSoftware/activecampaign-mcp-server-by-cdata); [Composio](https://composio.dev/toolkits/active_campaign); [GitHub Postmark MCP](https://github.com/activecampaign/postmark-mcp)

### Inferences
- AC's MCP acts as the logged-in user, and that user's AC permissions bound what it can do, so the API's resubscribe-permission gate presumably also applies to `add_contact_to_list` (not verified). Nothing in the docs suggests a human approval step between an agent's bulk write and AC.
- This is the contrast Padhoc can position against. AC's MCP puts rows, list-status changes and bulk writes into an agent's hands. Padhoc's model is that the agent proposes, a human approves a sealed snapshot, and Padhoc's server pushes it with admin-held credentials. The agent sees only counts. The two can coexist: an agent could use AC's MCP for read-only campaign analytics while Padhoc owns audience delivery.

### Gaps
- Exact auth mechanism. It looks like an OAuth-style login-and-approve flow, but whether the Remote MCP URL itself embeds a secret is not documented on the pages fetched.
- Tool-count discrepancy: about 300 (blog, Oct 15, 2026) vs 396 (tool page, Oct 23, 2026). The help-center article could not be fetched (403).

## ActiveCampaign's own Meta/Google audience integrations (precedent)

### Takeaway
AC syncs ad audiences per contact through automation actions ("Add to Facebook Custom Audience", "Google Ads – Add Contact to List"), not as bulk list pushes. These actions can create a new Customer List audience, and matching remove actions take contacts out again. Segment conditions can reference Facebook audience membership.

### Cited Findings
- Facebook Custom Audiences: "add an action to your automation that adds the contacts from your prospective customer list in ActiveCampaign to a Facebook Custom Audience". Contacts can be removed with a matching action, paired with tags. "Facebook Custom Audience segments are available within the segment builder." The apps page says it is included with Enterprise, Plus, Professional and Starter. — [AC Apps: Facebook Custom Audiences](https://www.activecampaign.com/apps/facebook-custom-audiences-integration)
- Help center: once a Facebook Ads account is connected, automations can add and remove contacts. The add action can create a new audience using the "Customer List" subtype. If the integration is disconnected, contacts skip these actions. — [Help: Facebook Custom Audiences integration](https://help.activecampaign.com/hc/en-us/articles/115001648370) (snippet)
- Google Ads: two sync options, Lead Sync (inbound) and Customer Match (outbound). Customer Match requires eligibility and compliance with Google's Customer Match policy. The actions "Google Ads - Add Contact to List" / "Remove Contact from List" sit under "CX Apps" in the automation sidebar, and the add action can create a new customer list. — [Help: Connect Google Ads to ActiveCampaign](https://help.activecampaign.com/hc/en-us/articles/10801783829404) (snippet)
- The pricing page lists "Prospecting & retargeting ads" (Google, Facebook, LinkedIn) as included on Plus, Pro and Enterprise and not on Starter. This conflicts with the apps page saying Facebook Custom Audiences is included on Starter. — [AC Pricing](https://www.activecampaign.com/pricing) vs [AC Apps: Facebook Custom Audiences](https://www.activecampaign.com/apps/facebook-custom-audiences-integration)

### Inferences
- Precedent for Padhoc: AC creates one new audience per purpose (a Customer List) and adds or removes members through events, which is the same "fresh container per audience" idea as Padhoc's per-snapshot list in Brevo. But AC drives it per contact from automations rather than as a frozen batch. Padhoc's sealed snapshot is closer to Meta's batch customer-list upload than to AC's trickle.
- If a Padhoc snapshot tags contacts in AC, an AC automation of the form "tag added → Add to Facebook Custom Audience" could fan the snapshot out to ads inside AC. That is only acceptable if the admin enables automations, i.e. `exclude_automations: false`.

### Gaps
- Which identifiers AC sends to Meta/Google (email only or phone too), and whether AC hashes before sending. Not stated on fetched pages.
- Whether there is a bulk "sync segment to audience" mode. None found.

## Pricing and plan limits relevant to API use

### Takeaway
API and webhooks are included on all four plans: Starter, Plus, Pro and Enterprise. Each plan is priced by contact band. Starter caps lists at 5, which matters for a list-per-snapshot design. Going over the contact limit makes import rows fail and prompts an upgrade, with no lock-out.

### Cited Findings
- Plans Starter, Plus, Pro (recommended) and Enterprise are all priced from 1,000 contacts. "API & webhooks" and "MCP" are included on all. Lists are "Up to 5" on Starter. Email sends per month at the 1,000-contact tier: 10,000 (Starter and Plus), 12,000 (Pro), 15,000 (Enterprise). Seats: 1, 1, 3 and 5. Custom fields are "included" on all plans, with no number given. — [AC Pricing](https://www.activecampaign.com/pricing)
- Overage: you can "upgrade to the next contact band or plan without penalties" and you'll "never be locked out of your account". — [AC Pricing](https://www.activecampaign.com/pricing)
- Bulk import rows can fail for "exceeding the account contact limit". — [Bulk import](https://developers.activecampaign.com/reference/bulk-import-contacts)
- Rate limit (5 requests per second per account) is not plan-dependent per the docs. — [Rate limits](https://developers.activecampaign.com/reference/rate-limits)
- Bounced contacts don't count toward the contact limit, per a university IT guide (secondary). — [NCSU: contact status in ActiveCampaign](https://eit.ces.ncsu.edu/2022/04/what-does-it-mean-if-a-contact-is-active-unconfirmed-unsubscribed-or-bounced-in-activecampaign/) (snippet)

### Inferences
- Pushing a snapshot can push a customer over their contact band. The adapter should surface "rows failed: contact limit" as its own count so the human approver can see it, and the pre-approval report could warn when the snapshot's new-contact count is large relative to the account.
- Starter accounts: the tag-based audience model is effectively required, because a list per snapshot would exhaust 5 lists after a handful of snapshots.

### Gaps
- Actual prices in USD/EUR: the pricing page rendered without amounts in the fetch.
- Whether contacts that are on no list (tag-only) or unsubscribed count toward the billed contact band. One community claim says unsubscribing removes contacts from the count; not verified.
- Any tag or custom-field caps per plan.
