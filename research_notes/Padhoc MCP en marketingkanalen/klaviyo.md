# Klaviyo: bulk profile import, lists, consent, subscriptions, MCP server, and how a Padhoc adapter would work

Research date: 2026-10-27. Latest GA API revision is **2026-10-15**; every reference page fetched today defaults its `revision` header to `2026-10-15` ([Changelog](https://developers.klaviyo.com/en/docs/changelog_); [Bulk Import Profiles reference](https://developers.klaviyo.com/en/reference/bulk_import_profiles)). Help-center pages cited below were last updated between Aug 2025 and Mar 2026, as noted per item.

## API basics: private API keys and scopes vs OAuth apps, revision headers, rate limits

### Takeaway
A self-hosted server-side integration can use a scoped private key (`pk_...`, header `Authorization: Klaviyo-API-Key ...`) plus a pinned `revision` date header. OAuth is required only for App Marketplace listing, and it brings a separate rate-limit quota per installed app. Private-key integrations share a single per-account quota with everything else on that account. Rate limits are per endpoint, in tiers XS to XL with burst and steady windows.

### Cited Findings
- Private keys start with `pk_` and are sent as `Authorization: Klaviyo-API-Key your-private-api-key`. A key can be Custom (per-resource scopes such as `lists:read` and `lists:write`), Read-Only, or Full Access. Scopes cannot be added to an existing key, and keys cannot be edited. To change access you delete the key and create a new one. Keys are not shown again after creation. Only Owner, Admin or Manager roles can manage keys. — [Klaviyo: Authenticate](https://developers.klaviyo.com/en/docs/authenticate_)
- Private keys must never be used with the client (`/client`) endpoints. The 6-character public key (site ID, `company_id`) is for client-side tracking only. — [Klaviyo: Authenticate](https://developers.klaviyo.com/en/docs/authenticate_)
- Klaviyo recommends OAuth for tech partners. It cites security, usability, "improved rate limits" and App Marketplace eligibility, and says OAuth is required for a Marketplace listing. Each authorization request must name its scopes. — [Klaviyo: Authenticate](https://developers.klaviyo.com/en/docs/authenticate_)
- For ad-platform partners, Klaviyo says to build a public OAuth app because "private API keys are not acceptable for the marketplace". It also says to request no more scopes than needed, since extra scopes are flagged in review. — [Integrate an ad platform](https://developers.klaviyo.com/en/docs/guide_to_integrating_an_ad_platform)
- Rate limits are scoped per account. Private-key integrations share one quota per account, while each installed OAuth app instance gets its own quota (per account, per app). Requests using `additional-fields` or `include` count against separate, stricter limits. — [Rate limits and error handling](https://developers.klaviyo.com/en/docs/rate_limits_and_error_handling)
- Tiers (burst/steady): XS 1/s and 15/m; S 3/s and 60/m; M 10/s and 150/m; L 75/s and 700/m; XL 350/s and 3500/m. Endpoints use these tiers unless their reference page says otherwise. — [Rate limits and error handling](https://developers.klaviyo.com/en/docs/rate_limits_and_error_handling)
- Non-429 responses carry `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`, all for the steady window. A 429 carries `Retry-After` in seconds instead. Klaviyo's guidance is exponential backoff with jitter, never retrying before `Retry-After` expires ("Immediate retries will always receive a 429 error"), and the same backoff for 503. Other 4xx errors mean the request must be fixed. — [Rate limits and error handling](https://developers.klaviyo.com/en/docs/rate_limits_and_error_handling)
- Per-endpoint limits relevant to an adapter:
  - Bulk Import Profiles: 10/s burst, 150/m steady ([ref](https://developers.klaviyo.com/en/reference/bulk_import_profiles)).
  - Create List: 10/s, 150/m and also **150 per day** ([ref](https://developers.klaviyo.com/en/reference/create_list)).
  - Add Profiles to List: 10/s, 150/m ([ref](https://developers.klaviyo.com/en/reference/add_profiles_to_list)).
  - Bulk Subscribe, Bulk Unsubscribe and Bulk Suppress: 75/s, 750/m ([subscribe](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles), [unsubscribe](https://developers.klaviyo.com/en/reference/bulk_unsubscribe_profiles), [suppress](https://developers.klaviyo.com/en/reference/bulk_suppress_profiles)).
- Versioning:
  - The `revision` header takes an ISO date. A revision is stable for about 1 year, then deprecated for 1 year, then retired after 2 years.
  - Breaking changes to an existing revision get 30 days' notice. Endpoints removed since your revision return 410.
  - A retired revision "falls forward" to the next oldest one unless you send `X-Klaviyo-Revision-Fall-Forward-Opt-Out:1`.
  - Klaviyo advises pinning a static revision and upgrading every 12 to 18 months. Beta revisions use a `.pre` suffix and are not for production.
  - Source: [API versioning and deprecation policy](https://developers.klaviyo.com/en/docs/api_versioning_and_deprecation_policy)
- Revisions follow a quarterly-looking cadence: 2025-10-15, 2026-01-15, 2026-04-15, 2026-07-15 and 2026-10-15 (GA), each with a `.pre` beta. 2026-10-15 GA'd the Brands, Text Messaging and Translations APIs and the omnichannel Campaigns API. The changelog lists no changes to Bulk Profile Import since it was introduced in 2023-12-15. — [Changelog](https://developers.klaviyo.com/en/docs/changelog_)
- Consent-relevant breaking changes in the changelog:
  - 2023-10-15: subscription data is no longer returned on Get Profile(s) unless requested via `additional-fields`.
  - 2024-07-15: a historical consent flag was added, requiring a past `consented_at`.
  - 2025-01-15: Bulk Subscribe and Bulk Unsubscribe now require the `subscriptions` field.
  - 2026-07-15.pre: a beta API Keys API (`credentials:read`/`credentials:write`) was added.
  - Source: [Changelog](https://developers.klaviyo.com/en/docs/changelog_)

### Inferences
- For Padhoc, an admin-created **Custom private key with only `profiles:write`, `lists:write`** (plus `profiles:read`/`lists:read` for polling jobs and errors) is the natural credential. Leaving out `subscriptions:write` makes it impossible for the adapter to subscribe, unsubscribe, suppress or unsuppress anyone. That is the Klaviyo equivalent of "never touch the Brevo blacklist", enforced by Klaviyo rather than by Padhoc code.
- A private key shares the merchant's account-wide quota with their storefront integrations. Padhoc's worker must honour `Retry-After` and should not burst at the 10/s ceiling. Going the OAuth route (a Padhoc OAuth app) would give Padhoc its own quota but needs a hosted redirect and client registration, which fits poorly with "admin pastes an encrypted credential" in a self-hosted open-source deployment.
- Pin `revision: 2026-10-15` in the adapter and store it next to the destination config. It will be deprecated around Oct 2027 and retired around Oct 2028, so the fall-forward opt-out header is worth sending to fail loudly instead of drifting.

### Gaps
- Klaviyo does not publish the exact OAuth rate-limit uplift ("improved rate limits" is not quantified).
- I did not verify the scopes required by `GET /api/profile-bulk-import-jobs/{id}` and `/lists`. A search snippet says the import-errors endpoint needs `profiles:read`, but I did not open that reference page.

## Bulk Profile Import Jobs (POST /api/profile-bulk-import-jobs): limits, list attachment, status and errors, processing, idempotency, file imports

### Takeaway
One job takes at most 10,000 profiles, 5 MB per request and 100 KB per profile. It upserts profiles, can attach all of them to one or more lists through `relationships.lists`, **does not change consent**, and cannot null-clear fields. Status, errors, profiles and lists are each read from sub-resources, and jobs expire after 7 days. There is no idempotency key, and no API that imports from a file or URL: Klaviyo cannot fetch a CSV the way Brevo's `fileUrl` does.

### Cited Findings
- `POST https://a.klaviyo.com/api/profile-bulk-import-jobs` (operation `bulk_import_profiles`, aliases `spawn_bulk_profile_import_job` and `create_profile_bulk_import_job`).
  - Limits: max 10,000 profiles and 5 MB per request, 100 KB per profile.
  - Rate: burst 10/s, steady 150/m.
  - Scopes: `lists:write`, `profiles:write`. Revision default `2026-10-15`.
  - Source: [Bulk Import Profiles reference](https://developers.klaviyo.com/en/reference/bulk_import_profiles)
- Body:
  - `data.type = "profile-bulk-import-job"`, with `attributes.profiles.data[]` holding `{type:"profile", attributes:{...}}`.
  - Profile attributes: `email`, `phone_number`, `external_id`, `_kx`, names, `organization`, `locale`, `title`, `image`, `location`, and custom `properties`.
  - `meta.patch_properties` supports `append`, `unappend` and `unset`. `meta.patch_identifiers` manages secondary emails.
  - Lists are attached through `relationships.lists.data: [{type:"list", id}]`.
  - Source: [Bulk Import Profiles reference](https://developers.klaviyo.com/en/reference/bulk_import_profiles)
- Response: the reference shows 202 with `status` ∈ `queued | processing | complete | cancelled`, counters `total_count`, `completed_count` and `failed_count`, timestamps `created_at`, `started_at`, `completed_at` and `expires_at`, and relationships `lists`, `profiles` and `import-errors`. — [Bulk Import Profiles reference](https://developers.klaviyo.com/en/reference/bulk_import_profiles). The guide speaks of a "200 response" on submission instead. This is a minor documentation inconsistency. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- The import **"doesn't change consent status"**. To set consent, Klaviyo says to fetch the upserted profile IDs from the job and call Subscribe Profiles. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- Fields cannot be set to `null` to clear them. Clearing requires Update Profile or Create-or-Update Profile. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- Matching is an upsert on email, phone number or external ID, and each profile needs at least one identifier. The guide does not document priority between identifiers. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api). Census/Fivetran notes that Klaviyo checks whether email, phone and external ID point to the same profile, and returns a conflict error if they resolve to different profiles. — [Fivetran Activations: Klaviyo](https://fivetran.com/docs/activations/destinations/available-destinations/klaviyo). Since 2024-10-15 and 2025-01-15, Create/Update Profile uses an "enhanced identity resolution processor" that follows an identifier priority order. — [Changelog](https://developers.klaviyo.com/en/docs/changelog_)
- Follow-up endpoints:
  - Status: `GET /api/profile-bulk-import-jobs/{job_id}/?fields[profile-bulk-import-job]=status`
  - Pending jobs: `GET /api/profile-bulk-import-jobs/?filter=any(status,["queued","processing"])`
  - Errors: `GET /api/profile-bulk-import-jobs/:id/import-errors/`
  - Profiles: `GET /api/profile-bulk-import-jobs/:id/profiles`. This returns *current* profile state, not the state at import time.
  - List: `GET /api/profile-bulk-import-jobs/:id/lists`
  - Source: [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- Jobs expire after **7 days**, and later requests return 404. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- Failure modes:
  - A 400 means synchronous validation failed: no job is created and nothing is imported. Synchronous validation reports at most one error per profile.
  - A profile over 100 KB is dropped from the job.
  - Processing order is not guaranteed. A duplicate within a job can appear multiple times in the successful list, or the upsert may be dropped and reported in import-errors.
  - For small updates or guaranteed ordering, the guide says to use the synchronous profile APIs or wait for a batch to finish.
  - Source: [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api)
- A search snippet summarizing the errors reference lists common processing errors: missing identifiers, invalid emails, non-E.164 phones, duplicate upserts dropped, and oversized custom properties dropped. It gives the import-errors endpoint 10/s and 150/m, scope `profiles:read`. — [Get Errors for Bulk Import Profiles Job (via search snippet)](https://developers.klaviyo.com/en/reference/get_errors_for_bulk_import_profiles_job)
- File-based import: the API guide describes no file upload. It points to the UI list upload and an SFTP import tool as separate options. — [Bulk Profile Import API guide](https://developers.klaviyo.com/en/docs/use_klaviyos_bulk_profile_import_api). UI CSV uploads are capped at 50 MB per file and "do not trigger double opt-in". — [How to import subscribers to a list (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/360043841811)
- Hightouch's Klaviyo "Profiles" sync (upsert) uses the bulk profile import job endpoint. — [Hightouch: Klaviyo destination](https://hightouch.com/docs/destinations/klaviyo)

### Inferences
- **Comparison with Brevo.**
  - Brevo pulls a CSV from `fileUrl`. Klaviyo must be *pushed* JSON in chunks of up to 10,000 profiles and 5 MB. The Padhoc worker would read the sealed artifact itself, chunk it, and POST each chunk with the same `relationships.lists` ID. A positive side effect is that no presigned storage URL ever leaves Padhoc.
  - At 150 jobs per minute the throughput ceiling is about 1.5M profiles per minute, so the 5 MB cap per request will bind before the count does once attribute columns are wide.
- **No null-clearing** gives the same safety as Brevo's `emptyContactsAttributes: false`. An empty snapshot cell should be *omitted* from the payload rather than sent as `""`, because the behavior of an empty string is undocumented. Updates to existing profiles are always on (it is an upsert), matching Brevo's `updateExistingContacts: true`. Padhoc should never use `meta.patch_properties.unset`.
- **Idempotency.** Reposting a chunk creates a new job. Profile upserts and list membership are naturally repeatable, so re-running is mostly harmless. Padhoc should still persist each chunk's job ID before polling, poll until `complete`/`cancelled`, and pull `import-errors` within the 7-day expiry. Reporting is then counts only (`total_count`, `completed_count`, `failed_count`, plus error codes), which fits the "agents get counts, not rows" rule. Import errors may echo identifiers, so they should be masked before any agent sees them.
- **Identifiers.** Send only the snapshot's key identifier (email *or* E.164 phone) as the Klaviyo identifier. Sending both email and phone risks identity-resolution conflicts (Census's warning). A secondary contact column should go into a custom property, or be left out, rather than into `phone_number`/`email`.
- Attribute mapping should be explicit: map into Klaviyo standard fields (`first_name`, `last_name`, `location.*`, `locale`) or into custom `properties`. The 100 KB per-profile cap is unlikely to bind.

### Gaps
- Klaviyo publishes no processing-time estimate or SLA for bulk import jobs.
- Not documented: how an empty string in a property is treated, the exact identifier priority order, and whether attaching a list via bulk import triggers "Added to list" flows. The subscribe docs imply list-triggered flows normally fire, since `historical_import` is described as bypassing them.
- It is not documented whether bulk import accepts phone-only profiles in accounts without SMS configured. The SMS-configuration error is documented only for subscribe.

## Adding to a list vs subscribing: Bulk Subscribe, Bulk Unsubscribe, Suppress, and their effect on consent

### Takeaway
"Add to list", whether through Add Profiles to List or bulk import with a list relationship, leaves consent untouched, so new profiles stay `NEVER_SUBSCRIBED`. **Bulk Subscribe** sets `SUBSCRIBED` (immediately or after double opt-in), and **removes `UNSUBSCRIBE`, `SPAM_REPORT` and `USER_SUPPRESSED` suppressions**, which means it re-subscribes people who opted out. Bulk Unsubscribe sets `UNSUBSCRIBED`, globally if the profile is not in the given list. Bulk Suppress blocks email regardless of consent. A Padhoc adapter should only ever "add to list".

### Cited Findings
- **Add Profiles to List.** `POST /api/lists/{id}/relationships/profiles`, max 1,000 profile IDs per request (it requires Klaviyo profile `id`s, not emails), 10/s and 150/m, scopes `lists:write` and `profiles:write`. It points to Subscribe Profiles for consent. — [Add Profiles to List reference](https://developers.klaviyo.com/en/reference/add_profiles_to_list)
- Add Profile to List "adds to list without subscribing; consent stays `NEVER_SUBSCRIBED`", and is described as the route for implied consent. Remove Profile from List removes the profile without changing subscription status. — [Collect email and SMS consent via API](https://developers.klaviyo.com/en/docs/collect_email_and_sms_consent_via_api)
- **Bulk Subscribe.** `POST /api/profile-subscription-bulk-create-jobs`, max **1,000 profiles** per request, 75/s and 750/m, scopes `lists:write`, `profiles:write`, `subscriptions:write`, returns 202. — [Bulk Subscribe Profiles reference](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles)
  - `attributes.subscriptions` is required, with channels `email.marketing`, `sms.marketing`, `sms.transactional`, `whatsapp.marketing`, `whatsapp.transactional` and `push.marketing`, each with `consent: "SUBSCRIBED"`. `email.open_tracking` and `email.click_tracking` are also accepted.
  - `age_gated_date_of_birth` is required for SMS in age-gated accounts. `custom_source` is stored on consent records. The list is set through `relationships.list.data`.
  - If the target list is double opt-in, a confirmation is sent and the profile is subscribed only after confirming. If it is single opt-in, the profile is subscribed immediately. With no list, the account default applies.
  - Profiles that are not found are created and then subscribed.
  - Source: [Bulk Subscribe Profiles reference](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles)
- Bulk Subscribe **"removes `UNSUBSCRIBE`, `SPAM_REPORT`, and `USER_SUPPRESSED` suppressions"** from submitted profiles. — [Bulk Subscribe Profiles reference](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles). Deliverability suppressions such as hard bounces "are not removed by subscribe actions". — [Understanding suppressed email profiles (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/115005246108)
- `historical_import: true` bypasses double opt-in emails and "Added to list" flows, and then requires a past `consented_at` for each profile. Sending `consented_at` without `historical_import: true` raises an error. — [Bulk Subscribe Profiles reference](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles). With the default (`false`), the subscription date is set to now. — [Understanding consent in profiles (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/360037101072)
- **Bulk Unsubscribe.**
  - `POST /api/profile-subscription-bulk-delete-jobs`, max **100 profiles**, 75/s and 750/m, scopes `lists:write`, `profiles:write`, `subscriptions:write`.
  - It sets `consent: "UNSUBSCRIBED"` per channel and message type: email marketing/open/click, SMS marketing/transactional, WhatsApp marketing/transactional/conversational, and push marketing (which also removes tokens).
  - "Profiles not in the specified list will be globally unsubscribed." Unmatched identifiers create a new profile, which is then unsubscribed.
  - To leave a list without a consent change, use Remove Profiles from List.
  - Source: [Bulk Unsubscribe Profiles reference](https://developers.klaviyo.com/en/reference/bulk_unsubscribe_profiles)
- **Bulk Suppress.** `POST /api/profile-suppression-bulk-create-jobs`, max **100 emails** (email only), 75/s and 750/m, scopes `profiles:write` and `subscriptions:write`. It can alternatively take a list or segment ID to suppress all current members. Unknown emails create a profile that is suppressed immediately. Suppressed profiles "can't receive email marketing, regardless of their consent status". The job response includes a `skipped_count`. — [Bulk Suppress Profiles reference](https://developers.klaviyo.com/en/reference/bulk_suppress_profiles)
- **Unsuppress** removes only manual (`USER_SUPPRESSED`) suppressions. "Unsuppressing doesn't override an unsubscribe": an unsubscribed profile does not regain email eligibility. — [Collect email and SMS consent via API](https://developers.klaviyo.com/en/docs/collect_email_and_sms_consent_via_api). After a manual unsuppress, a profile cannot be manually re-suppressed for 90 days from the original suppression. — [Understanding suppressed email profiles](https://help.klaviyo.com/hc/en-us/articles/115005246108)
- Hightouch exposes this split directly. "Lists" (add/remove) uses the create list relationships endpoint, and "Subscription Lists" (add/remove) uses the subscribe profiles endpoint. — [Hightouch: Klaviyo destination](https://hightouch.com/docs/destinations/klaviyo)

### Inferences
- Padhoc's Brevo rule, "existing contacts are only added to a list, blacklist never touched", maps cleanly to Klaviyo as **bulk import with `relationships.lists` only, never Bulk Subscribe, Unsubscribe, Suppress or Unsuppress**. Bulk Subscribe is actively dangerous for Padhoc. A snapshot that happens to contain someone who unsubscribed or marked spam would silently re-subscribe them, because the endpoint strips those suppressions. That would violate the consent intent behind Padhoc even if the customer's database says "opted in".
- Bulk import with a list relationship is preferable to Add Profiles to List. Add Profiles to List needs Klaviyo profile IDs (a second round trip per profile), has a lower batch size (1,000 vs 10,000), and sits on the same 10/s and 150/m tier.
- If Padhoc ever wants to carry consent into Klaviyo, for example to make SMS possible, it should be a separate, explicitly admin-enabled mode. That mode would need `subscriptions:write`, should use `historical_import: true` with a real `consented_at` from the snapshot, and should first *exclude* any profile whose current Klaviyo status is UNSUBSCRIBED or suppressed. Reading that status requires `additional-fields[profile]=subscriptions`, which is subject to stricter query-parameter rate limits. This is a design option, not a recommendation.

### Gaps
- Klaviyo does not document whether Bulk Subscribe on a double opt-in list sends a confirmation even to a previously *unsubscribed* profile, or whether the suppression removal happens before or after confirmation.
- The scopes and limits of the bulk unsuppress endpoint were not fetched. It exists as MCP tool `bulk_unsuppress_profiles`.

## Consent model: statuses, sending to "never subscribed", per-list opt-in, import safeguards, EU/GDPR

### Takeaway
Email consent is one of `SUBSCRIBED`, `NEVER_SUBSCRIBED` or `UNSUBSCRIBED`. Suppression is a separate flag, and unsubscribes and spam complaints show up as `UNSUBSCRIBED`, not as a suppression reason. **Klaviyo campaigns can be sent by email to `NEVER_SUBSCRIBED` profiles that are not suppressed**, although Klaviyo recommends express consent. SMS and push always require explicit consent. Opt-in mode (single or double) is set per list and can be set through the API. Klaviyo's import safeguards are thin: deliverability suppressions survive subscribe actions, but subscribe actions and consent-bearing imports *can* lift unsubscribes and manual suppressions.

### Cited Findings
- Consent values are `SUBSCRIBED`, `NEVER_SUBSCRIBED` and `UNSUBSCRIBED`, in fields `subscriptions.email.marketing.consent` and `subscriptions.sms.marketing.consent`.
  - Related fields: `can_receive_email_marketing`, `can_receive_sms_marketing`, `consent_timestamp`, `method`, `method_detail`, `double_optin`, `suppression`, `list_suppressions`.
  - Retrieval needs `?additional-fields[profile]=subscriptions`.
  - SMS has no suppression status.
  - Source: [Collect email and SMS consent via API](https://developers.klaviyo.com/en/docs/collect_email_and_sms_consent_via_api)
- A Never subscribed profile has "neither subscribed nor opted out". It "can receive emails if not suppressed", and "You can only send emails to these profiles": no SMS or push marketing. Klaviyo says implied consent may apply depending on local regulation, but recommends emailing only express-consent profiles. Unsubscribes and spam complaints always show as Unsubscribed consent. A subscribed profile can be suppressed and keep its consent status. — [Understanding consent in profiles (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/360037101072)
- SMS has two consent rows: marketing and transactional. Marketing consent also permits transactional messages. An SMS opt-out keyword opts out of both. SMS consent is tied to the specific phone number. Double opt-in is "highly recommended" for SMS marketing and not supported for transactional. — [Understanding consent in profiles](https://help.klaviyo.com/hc/en-us/articles/360037101072). Implied consent does not apply to SMS. — [Collect email and SMS consent via API](https://developers.klaviyo.com/en/docs/collect_email_and_sms_consent_via_api)
- Opt-in rules: with a list, the list's opt-in setting governs. Without a list, the account default applies, and the default is double opt-in. `double_optin` is `true` only when the profile confirmed. — [Collect email and SMS consent via API](https://developers.klaviyo.com/en/docs/collect_email_and_sms_consent_via_api). Create List accepts `opt_in_process: single_opt_in | double_opt_in`, defaulting to the account default. — [Create List reference](https://developers.klaviyo.com/en/reference/create_list)
- Suppression reasons: hard bounce or invalid email (automatic), soft bounce (7 consecutive within 2 years), user suppressed, and previous ESP. A profile is unsuppressed when it resubscribes through "a list uploaded with consent or a signup form". Deliverability suppressions are not removed by subscribe actions. — [Understanding suppressed email profiles (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/115005246108)
- CSV import consent semantics:
  - Each consent column (Email Marketing Consent, SMS Marketing Consent, SMS Transactional Consent) takes Subscribed, Unsubscribed or Never subscribed. Importing "Never subscribed", or leaving a cell blank, leaves existing consent unchanged.
  - A valid timestamp with no status *subscribes* the contact.
  - "Only import the consent in my file" leaves other consent types unchanged. Bulk consent for missing types should be applied only if every contact consented.
  - Backdated consent timestamps "may be skipped". Uploads do not trigger double opt-in.
  - Source: [How to import subscribers to a list (updated 2026-03-30)](https://help.klaviyo.com/hc/en-us/articles/360043841811)
- Manual resubscription in the UI ("Resubscribe" in the consent menu) uses single opt-in and sends no confirmation. Klaviyo says to do it only with the person's explicit agreement. — [Understanding suppressed email profiles](https://help.klaviyo.com/hc/en-us/articles/115005246108); [Understanding consent in profiles](https://help.klaviyo.com/hc/en-us/articles/360037101072)
- A search snippet states that to exclude non-subscribers from a campaign, the segment condition can add "because person Subscribed". — [How to segment on channel consent (search result)](https://help.klaviyo.com/hc/en-us/articles/19514751281307)
- EU/GDPR: the consent article says GDPR governs EU residents and links to a separate GDPR-consent article. It does not describe list-level GDPR fields. For Shopify stores, onsite tracking of EU/EEA/UK/CH visitors can depend on Customer Privacy consent. — [Understanding consent in profiles](https://help.klaviyo.com/hc/en-us/articles/360037101072). A data-subject deletion API exists, exposed as MCP tool `request_profile_deletion`. — [Klaviyo MCP available tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)

### Inferences
- Because Klaviyo *will* email `NEVER_SUBSCRIBED` list members, a Padhoc snapshot pushed to a Klaviyo list becomes an emailable audience the moment someone builds a campaign on it. Legally that relies on whatever basis the customer has. Padhoc's approval step is therefore the real consent gate, and the approval UI should state plainly that "Klaviyo can email everyone in this list who has not unsubscribed or been suppressed".
- At the same time, Klaviyo enforces unsubscribes and suppressions at send time. Profiles that are `UNSUBSCRIBED` or suppressed in Klaviyo stay unreachable even after Padhoc adds them to a list: list membership does not lift either, and only subscribe actions do. That makes "add to list only" safe in the same way as Brevo's blacklist protection.
- For phone-keyed (E.164) snapshots, adding to a Klaviyo list does **not** make anyone textable, because SMS needs explicit `SUBSCRIBED`. A Klaviyo SMS destination is only useful for people already SMS-subscribed in Klaviyo. Padhoc should report how many snapshot members cannot receive SMS, or treat phone snapshots as "audience tagging only".
- Recommend creating Padhoc lists with `opt_in_process: "single_opt_in"`. This is inert anyway, because bulk import does not run opt-in. Never pass `double_opt_in` expecting confirmations: bulk import will not send them.

### Gaps
- I found no Klaviyo-documented account setting that hard-blocks campaigns to `NEVER_SUBSCRIBED` profiles. A search-tool summary claimed eligibility "depends on your account's consent settings", but I could not verify that on a primary page.
- The GDPR-consent help article and EU data-residency options were not fetched. I found no reliable source on whether Klaviyo offers EU data hosting.

## Lists vs segments: the idiomatic way to mark "this snapshot's audience", and limits

### Takeaway
Lists are static and can be imported into. Segments are dynamic, rule-based, and cannot be imported into. So a frozen snapshot maps to a **list**. Default caps are 1,000 lists per account, 1,250 new lists per rolling 7 days, and 150 Create List API calls per day, so one fresh list per snapshot needs a retention and cleanup policy.

### Cited Findings
- Per a search snippet:
  - Lists are static: membership changes only through forms, manual add, import or removal.
  - Segments are dynamic and condition-based. You "can't add profiles to a segment manually or import into one", and segments draw from all contacts without opt-in criteria.
  - A *segment snapshot* creates a static list from current segment members.
  - Source: [Understanding the difference between segments and lists (search snippet)](https://help.klaviyo.com/hc/en-us/articles/115005061447)
- Default limits:
  - **1,000 lists** per account and 1,000 active segments (starred segments count; inactive segments are unlimited).
  - 100 criteria per segment, and 500 values for multi-value event filters.
  - **1,250 lists and 1,250 segments created per rolling 7 days.** Deleted lists, and deleted or deactivated segments, still count toward the rolling limit until more than 7 days old.
  - A warning appears within 50 of a cap. At the cap you cannot create more. Nothing is auto-deleted. Support can grant conditional increases.
  - Source: [List and segment limits in Klaviyo (updated 2026-03-25)](https://help.klaviyo.com/hc/en-us/articles/48218796985883)
- Create List API: `POST /api/lists` with `name` and optional `opt_in_process`. Rate limit 10/s, 150/m and **150/day**. Scope `lists:write`. — [Create List reference](https://developers.klaviyo.com/en/reference/create_list)
- List and segment member pagination: page size up to 1,000 on profile relationship endpoints. `joined_group_at` is available for sort and filter. — [Changelog (2023-09-15)](https://developers.klaviyo.com/en/docs/changelog_)
- Tags can be applied to lists (MCP tools `tag_lists` and `remove_tag_from_lists` wrap the Tags API). — [Klaviyo MCP available tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)

### Inferences
- The Brevo pattern, a fresh `padhoc-{number}-{name}` list per snapshot, works in Klaviyo and is the idiomatic way to freeze an audience. But at 1,000 lists per account, a customer approving several snapshots per day exhausts the cap within months. The adapter should:
  - tag every Padhoc list (for example with a `padhoc` tag) so admins can find and archive them;
  - surface the list count in the destination health check;
  - offer an admin-configured retention, such as deleting Padhoc lists older than N days after the campaign has sent. This is deletion in the destination, not overwriting Padhoc storage. It is an admin decision, never an agent tool.
- Bulk import's `relationships.lists` accepts an array. One import can therefore also add profiles to a stable "padhoc-all" list, but that would muddle "this snapshot's audience". Keep one list per snapshot.
- Klaviyo marketers usually target *segments* that include a consent condition. Padhoc's list can be used either as the campaign audience directly, or as a membership condition inside a segment that adds "email marketing consent = subscribed". The second is a stricter, Klaviyo-native safeguard worth recommending in Padhoc docs.

### Gaps
- The search snippet about lists vs segments and segment snapshots was not verified by opening the page.
- The rate limit for Delete List and the semantics of deleting a list (does it affect profiles or consent?) were not checked.

## Klaviyo's official MCP server: launch, remote/local, auth, tools, write capabilities, limits, PII guidance

### Takeaway
Klaviyo's official MCP server went GA with a remote option on 2025-08-20, after a local beta. The remote server is `https://mcp.klaviyo.com/mcp` (Streamable HTTP, OAuth with dynamic client registration, Owner, Admin or Manager role only). The local server is `uvx klaviyo-mcp-server` with a private key. It exposes about 200 tools, including many write tools that touch PII and consent directly: `get_profiles`, `bulk_import_profiles`, `subscribe_profile_to_marketing`, `bulk_unsuppress_profiles`, `add_profiles_to_list`, `send_campaign` and `request_profile_deletion`. Controls are coarse (read-only, toolsets, a UGC toggle), and there is no PII-specific guidance.

### Cited Findings
- Newsroom release dated **August 20, 2025** announced GA of the "enhanced" MCP server "available to all Klaviyo customers". It adds improved reporting context and a new remote server, with setup "via OAuth or a private Klaviyo API key". It names Claude Desktop, Cursor, VS Code and Windsurf. Claimed abilities include drafting emails and "uploading profiles and images". There is no PII or retention statement. — [Klaviyo newsroom: MCP server](https://www.klaviyo.com/newsroom/mcp-server)
- Versioned developer docs for revision 2025-04-15 are titled "(Beta) Klaviyo MCP server", which indicates a beta before the August 2025 GA. — [v2025-04-15 docs (title from search result)](https://developers.klaviyo.com/en/v2025-04-15/docs/klaviyo_mcp_server). A follow-up blog post, "introducing MCP server", exists. Search results date it around Aug 21 to Sep 25, 2025, but I did not verify the date. — [Klaviyo blog](https://www.klaviyo.com/blog/introducing-mcp-server)
- Remote server:
  - URL `https://mcp.klaviyo.com/mcp`, Streamable HTTP, OAuth with dynamic client registration.
  - Requires the Owner, Admin or Manager role.
  - Clients: Claude (listed connector or custom), ChatGPT (listed app or custom), Cursor, VS Code, and others that support remote servers.
  - Source: [Connect to the Klaviyo MCP server](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server)
- Local server:
  - `uvx klaviyo-mcp-server@latest`, authenticated with `PRIVATE_API_KEY`.
  - Env vars: `READ_ONLY` (default false) and `ALLOW_USER_GENERATED_CONTENT` (default true).
  - Helper launchers `run-claude` and `run-cursor` keep the key out of plaintext config.
  - Required key scopes: Full for Campaigns, Events, Images, Profiles, Segments, Subscriptions, Templates and Translations; Read for Accounts, Catalogs, Flows, List, Metrics and Tags.
  - Source: [Connect to the Klaviyo MCP server](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server)
- Remote query parameters: `read-only`, `disable-tools-with-user-generated-content`, `core-tools-only` (about 30 tools), `include-output-schemas`, `beta`, `toolsets` (comma-separated `resource:access`), `paginate-lists` and `list-page-size` (default 20). These are not supported through the *listed* Claude connector or ChatGPT app, only through custom connectors. — [Connect to the Klaviyo MCP server](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server)
- Tool catalogue (R = read, W = write). The groups are Accounts, Campaigns, Catalogs, Events, Flows, Groups (Lists & Segments), Images, Profiles, Reporting, Templates, Translations, Coupons, Tags, Webhooks, Forms, Reviews, Data Privacy, Applications, Billing, Brands, Customer Agent, Sending Domains, Text Messaging and Feedback. The ones relevant here:
  - Profiles: `get_profiles` and `get_profile` (R, flagged UGC), `create_profile`, `update_profile`, `create_or_update_profile`, `subscribe_profile_to_marketing`, `unsubscribe_profile_from_marketing`, `bulk_import_profiles`, `bulk_suppress_profiles`, `bulk_unsuppress_profiles`, `merge_profiles`, the bulk job status getters, and `get_download_for_profile_bulk_export_job` (beta).
  - Groups: `get_lists`, `get_segments`, `create_list`, `update_list`, `delete_list`, `add_profiles_to_list`, `remove_profiles_from_list`, `create_segment`, `update_segment`, `delete_segment`.
  - Campaigns: `create_campaign`, `send_campaign` ("Sends a campaign to its audience"), `cancel_campaign_send`, and recipient estimation.
  - Templates: `create_template_preview_send_job` sends previews (beta).
  - Data Privacy: `request_profile_deletion`.
  - Events: `create_event` is local-only, `bulk_create_events`, and `get_events` (UGC).
  - Feedback: `report_unsupported_task`, which shares prompt intent with Klaviyo only with consent.
  - Source: [Klaviyo MCP available tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)
- The docs flag tools that read user-generated content (for example `get_profiles`, `get_events`, `get_reviews`) as able to return content "your LLM could interpret". They advise reviewing each tool call "to ensure your client is not acting on malicious instructions". The tools page states no per-call limits (such as profiles per call) and no PII handling rules. — [Klaviyo MCP available tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools); [Connect to the Klaviyo MCP server](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server)
- The overview page lists example tasks: campaign and flow performance reports, and creating a campaign. — [Klaviyo MCP server overview](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server)

### Inferences
- Klaviyo's MCP is the opposite of Padhoc's model:
  - An agent connected with a Manager+ OAuth grant can read raw profiles (PII), bulk-import profiles, subscribe people to marketing, unsuppress them, and send a campaign live, all without a human approval step inside Klaviyo.
  - The only guardrails are client-side tool-call review and coarse server flags (`read-only`, `toolsets`, UGC off).
  - This is a strong positioning point for Padhoc: agents propose audiences, a human approves, a worker delivers, and the agent sees only counts.
- A practical deployment pattern is to run Klaviyo's MCP with `?read-only=true` (or `toolsets` limited to campaigns, templates and reporting) next to Padhoc's MCP. Audience writes then go only through Padhoc. This needs a *custom* connector, because the listed Claude and ChatGPT connectors ignore query parameters.
- Batch limits for the MCP's `bulk_import_profiles` and `add_profiles_to_list` presumably mirror the API (10,000 and 1,000), but this is not documented for the MCP.

### Gaps
- No primary source gives the exact beta launch date or the OAuth scopes requested by the remote server. The page defers to a "Set custom scopes" section that I did not fetch.
- No PII or data-retention statement exists for what flows through the MCP. The newsroom links a "Guardrails" help article that I did not open.

## Klaviyo's own syncing of lists and segments to Meta and Google ad audiences (precedent)

### Takeaway
Klaviyo syncs a list or segment 1:1 to a Google Customer Match audience (email and phone) or to a Meta custom audience (email only), one-way, taking up to 48 hours. For consent, Klaviyo uses an **account-level attestation**. For Google in the EEA, UK and CH, ticking the box makes Klaviyo send `ad_user_data` and `ad_personalization` as "granted" for *every* synced profile, without checking per-profile consent. Per-profile filtering is left to the merchant: CMP-derived properties used as segment conditions.

### Cited Findings
- Google Ads:
  - Matching uses email and phone, and each profile needs at least one. Connections are strictly 1:1 between a list or segment and a Google audience.
  - The first population takes up to 48 hours. Ongoing updates are "real-time", but Google may take 48 hours to process them.
  - Google expires membership up to 540 days after the last add. Deactivating a sync does not remove existing members.
  - You must be a direct admin of the Google Ads account, and MCC is not supported.
  - Source: [Getting started with Google Ads (updated 2025-08-05)](https://help.klaviyo.com/hc/en-us/articles/6353315757211)
- Google consent:
  - If you market to the EEA or UK you must agree to send only audiences that granted ad-targeting consent. Klaviyo then sends ad personalization and ad user data consent as granted for all synced profiles: "This setting does not collect consent or check each profile's custom consent properties."
  - Ad consent is separate from marketing consent and must be collected outside Klaviyo, through a CMP.
  - An optional script syncs OneTrust/CookiePro consent into the `ad_user_data` and `ad_personalization` profile properties, and synced segments must then require both to be granted. Setting the properties alone does not filter the audience.
  - If consent is withdrawn, remove the person from the synced segment.
  - Source: [Getting started with Google Ads](https://help.klaviyo.com/hc/en-us/articles/6353315757211)
- Meta: "The sync uses email addresses, so profiles with only a phone number are not included." Audiences are smaller than their source because of match rates. Allow up to 48 hours to populate. Segments with relative time conditions refresh about every 24 hours. The article gives no formal consent guidance and does not say whether unsubscribed or suppressed profiles are excluded. Its strategy advice includes targeting unengaged and unsubscribed profiles with ads. — [How to determine your Meta audience sync strategy (updated 2025-11-18)](https://help.klaviyo.com/hc/en-us/articles/360040954011). A search-tool summary of "Getting started with Meta Ads" said Meta requires at least 100 profiles to create a custom audience and that sync is one-way. I did not verify this on the page. — [Getting started with Meta Ads (search snippet)](https://help.klaviyo.com/hc/en-us/articles/115005082127)
- Klaviyo's guide for ad-platform partners:
  - Read lists and segments (`GET /api/lists`, `GET /api/segments?filter=equals(is_active,true)`), store IDs not names, and page members via `links.next`.
  - Sync primary email only, hashed with SHA-256 after trim and lowercase, with no salt.
  - "There is no webhook for list or segment membership changes", so partners keep a local snapshot and diff it daily.
  - Map each Klaviyo list or segment 1:1 to an audience. Default to a daily sync, or hourly if needed.
  - Scopes: `lists:read`, `segments:read`, `profiles:read`.
  - Build suppression audiences in Klaviyo (unsubscribers, recent purchasers) and sync them as exclusions.
  - Source: [Integrate an ad platform](https://developers.klaviyo.com/en/docs/guide_to_integrating_an_ad_platform)
- A help article titled "How to market to profiles you shouldn't email" exists (title only, seen in search). It suggests Klaviyo positions ad audiences as a channel for non-email-consented profiles. — [Help center (search result)](https://help.klaviyo.com/hc/en-us/articles/115002565892)

### Inferences
- Precedent for Padhoc:
  - An established ESP treats ad-audience consent as a *merchant attestation plus optional per-profile property filter*, not as enforced per-row consent.
  - It deliberately separates ad consent from email/SMS marketing consent.
  - It even recommends advertising to people who unsubscribed from email.
  - Padhoc could match this (an admin attests per destination) or exceed it (require a per-row ad-consent column for ad destinations and drop rows without it before sealing). Exceeding it would be a differentiator.
- Klaviyo's "freeze-free" model (live 1:1 sync of a dynamic segment, no webhook, partners diffing snapshots daily) contrasts with Padhoc's sealed, approved snapshot. Klaviyo's own advice to partners to "keep a local snapshot and compute the diff" is close to Padhoc's model, and supports Padhoc's "deltas later" roadmap item.
- If Padhoc pushes a snapshot list into Klaviyo and the merchant connects that list to Meta or Google inside Klaviyo, Klaviyo's ad sync takes over, with only its account-level consent attestation. Padhoc docs should flag that downstream hop.

### Gaps
- Klaviyo's Meta articles do not say whether removals propagate when a profile leaves a segment, or how identifiers are hashed in Klaviyo's own Meta sync. The partner guide covers hashing only for partner integrations.

## What a server-side integration from a third-party tool looks like (Census/Hightouch), and a Padhoc adapter design compared with Brevo

### Takeaway
Reverse-ETL tools split Klaviyo into four distinct sync types: profile upsert via bulk import, plain list add/remove via list relationships, subscription lists via subscribe, and events. They authenticate by OAuth (Hightouch) or by private plus public key (Census/Fivetran). A Padhoc Klaviyo adapter is a smaller version of the "profiles + list" path:
1. create list;
2. chunked bulk import jobs with a list relationship;
3. poll;
4. collect errors.

It differs from Brevo mainly in push-JSON vs fetch-file, smaller batches, list caps, and a subscribe endpoint that would undo opt-outs.

### Cited Findings
- Hightouch:
  - OAuth "Log in to Klaviyo" is recommended. Basic auth with public plus private keys is deprecated.
  - Profiles: upsert via the bulk profile import job endpoint. Events: insert via create event. Lists: add/remove via the create list relationships endpoint. Subscription Lists: add/remove via the subscribe profiles endpoint.
  - Matching on email, phone or Klaviyo ID. It auto-creates unknown custom fields and supports up to five secondary emails.
  - Source: [Hightouch: Klaviyo destination](https://hightouch.com/docs/destinations/klaviyo)
- Census (now Fivetran Activations):
  - Uses a Private API key (Full Access, or Custom with the needed permissions) plus a Public key/Site ID. The public key powers high-volume profile upsert via the client `create_client_profile` API.
  - Objects: Profile (upsert, update-only, delete) and Profile & List "Audience Sync" (mirror). External ID is the recommended key.
  - It warns about duplicate profiles and identifier conflicts.
  - Source: [Fivetran Activations: Klaviyo](https://fivetran.com/docs/activations/destinations/available-destinations/klaviyo)

### Inferences
- **Proposed Padhoc Klaviyo adapter.** This mirrors the Brevo adapter semantics and is design input, not vendor guidance.
  1. Credential: an admin-entered Custom private key with `profiles:write`, `lists:write`, `profiles:read` and `lists:read`. No `subscriptions:write`. Stored encrypted. Every call carries `revision: 2026-10-15`.
  2. On approval, the worker calls `POST /api/lists` with `name: "padhoc-{number}-{name}"` and `opt_in_process: "single_opt_in"`, then optionally tags it `padhoc`. Mind the 150/day and 1,000-list caps, and save the list ID before continuing so retries do not create duplicate lists.
  3. Stream the sealed snapshot in chunks of at most 10,000 rows and under 5 MB. For each chunk, `POST /api/profile-bulk-import-jobs` with profiles carrying only the key identifier (`email` or E.164 `phone_number`) plus explicitly mapped standard and custom `properties`, and with `relationships.lists = [{type:"list", id}]`. Omit empty values. Persist the job ID before anything else.
  4. Poll `GET /api/profile-bulk-import-jobs/{id}` with backoff until `complete`. Read `total_count`, `completed_count` and `failed_count`, and page `import-errors`, all within 7 days. Agents get counts and error-code distributions only.
  5. Never call subscribe, unsubscribe, suppress, unsuppress, Update Profile with nulls, or `patch_properties.unset`.
- **Versus Brevo.**
  - Brevo fetches one CSV by URL in one call. Klaviyo needs N JSON pushes of up to 10k profiles plus polling, so the worker carries the data.
  - Both keep existing contacts and only add list membership.
  - Brevo's `emptyContactsAttributes: false` has an inherent equivalent in Klaviyo, which cannot null-clear in bulk.
  - Brevo's blacklist corresponds to Klaviyo's UNSUBSCRIBED status plus suppressions. Both are enforced at send time and untouched by list adds.
  - Klaviyo adds two hazards Brevo's import did not highlight. Bulk Subscribe actively lifts unsubscribe, spam and manual suppressions. And `NEVER_SUBSCRIBED` contacts are emailable by default.
  - Klaviyo's list caps (1,000 total, 1,250 per 7 days, 150 creates per day via API) are stricter than anything noted for Brevo, so per-snapshot lists need lifecycle management.
- **Phone-keyed snapshots** have limited value in Klaviyo unless recipients are already SMS-subscribed there. The adapter should state this in its preflight report.

### Gaps
- Neither Census nor Hightouch documents how its subscription syncs handle double opt-in, `historical_import`, or previously unsubscribed profiles.
- No public benchmark of Klaviyo bulk-import job latency was found.
