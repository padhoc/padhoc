# Marketing platforms' MCP servers: what they can do with audiences and contact lists (state as of 2026-10-27)

Scope: Meta Ads, Google Ads (and Data Manager), LinkedIn Marketing, TikTok Ads, Klaviyo, ActiveCampaign, Brevo, Mailchimp, HubSpot. Official servers first; notable unofficial ones noted per platform. "Schema allows" means what the tool definition accepts. "Vendor recommends" means guidance in the vendor's docs. Where a page carried no date, that is said.

## 1. Official or community? Remote or local? Launch date and status

### Takeaway
By late 2026, seven of the nine platforms have a first-party MCP server. Meta, TikTok, Klaviyo, ActiveCampaign, Brevo and HubSpot host theirs remotely. Google's is self-hosted and read-only, with a hosted pilot for allowlisted accounts only. Mailchimp's official surface is a Claude "campaign planner" connector plus a separate MCP server for Mandrill transactional email. LinkedIn has no official server. Meta's server is in open beta. Klaviyo dropped its "(Beta)" label. HubSpot is reported GA (secondary source). TikTok's is publicly available but documented only on a JS-rendered portal.

### Cited Findings

**Meta Ads (official: "Ads MCP server", part of "Meta Ads AI connectors")**
- Remote, hosted at `https://mcp.facebook.com/ads` — [Meta for Developers, Ads MCP Server overview (no page date)](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-overview)
- Launched in open beta on 29 April 2026, alongside a Meta Ads CLI — [Contextbolt, 15 Oct 2026](https://contextbolt.com/blog/meta-ads-mcp/); [Digital Applied, 7 Jun 2026](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook)
- Still described as open beta in May 2026, with "not all advertisers currently have access" — [Jon Loomer, 5 May 2026](https://www.jonloomer.com/meta-ads-ai-connectors-claude/)
- A 16 July 2026 update let developers connect any AI app through their own Meta app. It also added "ads MCP server rules", which let a business portfolio's full-control admins govern what agents can do ("from budget changes to catalog updates"). Contextbolt says Meta's docs had no page on the rules yet — [Contextbolt, 15 Oct 2026](https://contextbolt.com/blog/meta-ads-mcp/). Meta's own docs index lists no "rules" page for the MCP server — [Meta docs llms.txt](https://developers.facebook.com/documentation/ads-commerce/llms.txt)
- Auth, per Meta: OAuth via Facebook Login for Business, a user access token, or an Employee-role system user token ("Admin-role system user access tokens can't access the ads MCP server"). Minimum permissions are `ads_mcp_management` plus `ads_read` or `ads_management`, with more permissions (`catalog_management`, `business_management`, `pages_show_list`, `instagram_basic`) unlocking more tools. The app route needs a Meta developer app with the "Create & manage ads with ads MCP server" use case. For access without an app, Meta points to a separate "Meta Ads AI connectors" setup — [Meta for Developers, Get started (no page date)](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-get-started)
- Secondary sources say the no-app route (custom connector in Claude: paste URL, sign in with Facebook) uses Meta Business OAuth with three scope tiers: read-only, read/write, read/write/financial — [Digital Applied, 7 Jun 2026](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook); [Jon Loomer, 5 May 2026](https://www.jonloomer.com/meta-ads-ai-connectors-claude/)
- The connector inherits all of the connecting Facebook user's account access, including client ad accounts in that user's business portfolio — [Jon Loomer, 5 May 2026](https://www.jonloomer.com/meta-ads-ai-connectors-claude/)
- Directory status in Claude is unclear. In October 2026 Contextbolt said the server "wasn't in Claude's connector directory", and setup was via a custom connector — [Contextbolt, 15 Oct 2026](https://contextbolt.com/blog/meta-ads-mcp/). A search for an Anthropic directory listing found only third-party guides — [admanage.ai guide](https://admanage.ai/blog/connect-meta-ads-mcp-to-claude)
- Notable unofficial servers: `mikusnuz/meta-ads-mcp` (Marketing API v25/v26, ~134–135 tools, including `create_custom_audience`, `add_users_to_audience`, `create_lookalike_audience`) — [GitHub](https://github.com/mikusnuz/meta-ads-mcp); [Glama tool page](https://glama.ai/mcp/servers/mikusnuz/meta-ads-mcp/tools/add_users_to_audience). `serkanhaslak/meta-mcp` (77 tools, including six custom audience tools, one of which uploads hashed PII) — [GitHub](https://github.com/serkanhaslak/meta-mcp). Composio's Metaads toolkit (states it is not affiliated with Meta) — [Composio](https://composio.dev/toolkits/metaads)

**Google Ads (official: `googleads/google-ads-mcp`)**
- Official repo in the `googleads` GitHub org, Apache-2.0. Python/FastMCP. Self-hosted locally (stdio) or on Cloud Run (Streamable HTTP). The README shows no releases and no version — [GitHub googleads/google-ads-mcp](https://github.com/googleads/google-ads-mcp)
- Google's dev page (last updated 2026-10-16) calls the implementation "strictly read-only". It mentions a "hosted endpoint pilot" for allowlisted participants. Local auth is OAuth or a service account via ADC. Remote auth is app-level Google OAuth with the `https://www.googleapis.com/auth/adwords` scope. Developer tokens were "sunset on September 9, 2026, and are no longer required" — [Google Ads API docs, MCP server (updated 2026-10-16)](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server)
- The release date is contested. Google explored an MCP server on 7 July 2025 — [PPC Land](https://ppc.land/google-explores-mcp-server-for-ads-api-integration/). Coverage dated October 2025 reports the open-sourcing — [OpenSourceForU, Oct 2025](https://www.opensourceforu.com/2025/10/google-releases-open-source-mcp-server-for-ads-data/); [Search Engine Land](https://searchengineland.com/google-open-sources-ads-api-mcp-server-463219). Digital Applied gives 28 April 2026 and says an earlier unofficial repo was archived in favor of `googleads/google-ads-mcp` — [Digital Applied, 7 Jun 2026](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook)
- Google Data Manager API (Customer Match for Google Ads and DV360): no MCP server found. The API itself supports Customer Match with confidential matching and encryption — [Data Manager API, Audiences overview](https://developers.google.com/data-manager/api/devguides/audiences). Its reference page carried a "closed beta" banner in the search snippet (not verified on fetch) — [Data Manager API reference](https://developers.google.com/data-manager/api/reference)
- Unofficial: Activepieces' Google Ads MCP lists an "Add Customer Match Data" action — [Activepieces](https://www.activepieces.com/mcp/google-ads)

**LinkedIn Marketing (no official server)**
- Several sources dated July to October 2026 say LinkedIn has not published an official Ads MCP server. All are vendors selling alternatives — [Opus Growth](https://opus-growth.com/solutions/opus-growth-vs-linkedin-ads-mcp/); [Markifact](https://www.markifact.com/linkedin-ads-mcp); [AdPlug](https://adplug.app/best-linkedin-ads-mcp-servers); [Ryze](https://www.get-ryze.ai/linkedin-ads-mcp)
- Unofficial servers with audience tools: a Glama-listed LinkedIn Ads MCP (`upload_audience_csv`, `audience_from_salesforce`, `get_audience_status`) — [Glama](https://glama.ai/mcp/servers/s9305l9dhb); Pipeboard (create, list and attach matched audiences) — [Pipeboard](https://pipeboard.co/guides/linkedin-ads-mcp); `mharnett/mcp-linkedin-ads` — [GitHub](https://github.com/mharnett/mcp-linkedin-ads)
- The underlying Matched Audiences API is a private program. Review reportedly takes up to 60 days, and managing audiences needs the `rw_dmp_segments` scope — [ZenABM](https://zenabm.com/blog/linkedin-ads-api.md); [Glama listing](https://glama.ai/mcp/servers/akr6sik06u)

**TikTok Ads (official: "TikTok for Business MCP Server")**
- Announced at TikTok World on 13 May 2026. The article names no tools, audience features or auth details — [Digiday, 13 May 2026](https://digiday.com/marketing/tiktok-launches-mcp-server-to-let-ai-agents-run-campaigns/)
- Official docs exist but are JS-rendered and could not be read: [TikTok API for Business, TikTok for Business MCP Server v1.3](https://business-api.tiktok.com/portal/docs/tiktok-ads-mcp-server/v1.3); [How to connect a ready-made agent](https://business-api.tiktok.com/portal/docs/how-to-connect-to-tiktok-for-business-mcp-server/v1.3)
- Per a secondary directory, there are two remote endpoints. `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-flat` loads ~400 tools. `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-layer` loads ~40 core tools and discovers the rest on demand. Auth is browser OAuth with an ordinary TikTok for Business account (no developer app), and authorisation lasts 30 days. Claude omitted tools beyond the first 256 until a fix on 20 July 2026 — [MCP Playground (secondary, undated)](https://mcpplaygroundonline.com/mcp-servers/tiktok)
- Unofficial: `AdsMCP/tiktok-ads-mcp-server` (local, MIT; custom audience listing is read-only) — [GitHub](https://github.com/AdsMCP/tiktok-ads-mcp-server). StackOne (51 actions incl. rule-based custom audience and lookalike creation) — [StackOne](https://stackone.com/connectors/tiktokads/mcp/). Pipedream ("Create Audience" from hashed identifiers) — [Pipedream](https://pipedream.com/apps/tiktok-ads-manager)

**Klaviyo (official)**
- Remote server `https://mcp.klaviyo.com/mcp` (recommended): OAuth with dynamic client registration, Streamable HTTP, and an Owner/Admin/Manager role required. Local server: `uvx klaviyo-mcp-server@latest` with a private API key (scopes listed: read on Accounts/Catalogs/Flows/List/Metrics/Tags; full on Campaigns/Events/Images/Profiles/Segments/Subscriptions/Templates/Translations) — [Klaviyo, Connect to the MCP server (no date)](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server.md)
- Status: the docs page for API revision 2025-04-15 is titled "(Beta) Klaviyo MCP server". The 2026-01-15 and 2026-04-15 versions drop "(Beta)" — [v2025-04-15](https://developers.klaviyo.com/en/v2025-04-15/docs/klaviyo_mcp_server); [v2026-04-15](https://developers.klaviyo.com/en/v2026-04-15/docs/klaviyo_mcp_server). A competing vendor says it went GA in August 2025 — [Scalekit](https://www.scalekit.com/blog/klaviyo-mcp-vs-api). Individual tools still carry a `beta` flag — [Klaviyo connect page](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server.md)
- Available as a listed Claude connector and a ChatGPT app. Query parameters (read-only, toolsets, etc.) only work through a custom connector — [Klaviyo connect page](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server.md)

**ActiveCampaign (official)**
- "ActiveCampaign MCP Server" released 17 June 2025 for all plan tiers — [ActiveCampaign Help Center, "Introducing the ActiveCampaign MCP Server"](https://help.activecampaign.com/hc/en-us/articles/21100838757788-Introducing-the-ActiveCampaign-MCP-Server); [community post (now redirects)](https://community.activecampaign.com/product-updates/introducing-the-activecampaign-mcp-server-june-17-2025-2948)
- Remote: you take a per-account "Remote MCP URL" from your ActiveCampaign account, and ActiveCampaign branding must be on for the option to appear. Auth method not confirmed — [Help Center, Get started (search snippet; page returned 403)](https://help.activecampaign.com/hc/en-us/articles/22566179229596). An aggregator gives `https://mcp.activecampaign.com/mcp` as the endpoint — [Apigene](https://apigene.ai/mcp/official/activecampaign)
- Tools page updated 2026-10-23 — [ActiveCampaign Developers, MCP Available Tools](https://developers.activecampaign.com/page/mcp-available-tools/)

**Brevo (official)**
- Remote, base `https://mcp.brevo.com`. `/v1/brevo/mcp` combines all 27 modules. Per-module servers include `/v1/brevo_contacts/mcp`, `/v1/brevo_lists/mcp`, `/v1/brevo_segments/mcp`, `/v1/brevo_attributes/mcp` and `/v1/brevo_contact_import_export/mcp`. Auth is a bearer token: an API key generated with the "MCP" option checked. No status label or date on the page — [Brevo Developers, Brevo MCP Server](https://developers.brevo.com/docs/mcp-protocol)
- A third-party gateway lists Brevo's vendor MCP with "OAuth 2.1/DCR" sign-in and says it routes calls "to Brevo's own MCP server" — [Scalekit AgentKit, Brevo MCP connector](https://docs.scalekit.com/agentkit/connectors/brevomcp/)
- Unofficial: `samihalawa/brevo-mcp` (exposes a `bulk_import` operation) — [Glama](https://glama.ai/mcp/servers/samihalawa/brevo-mcp); `BusyBee3333/brevo-mcp-2026-complete` — [GitHub](https://github.com/BusyBee3333/brevo-mcp-2026-complete)

**Mailchimp (official surfaces are limited)**
- Official "Mailchimp Connector in Claude" (Intuit Mailchimp) for conversational campaign planning: email, SMS and social, with plans then taken into Mailchimp. Tools and auth are not documented — [Mailchimp, Connect Mailchimp to Claude, 3 Jun 2026](https://mailchimp.com/resources/connect-mailchimp-to-claude/)
- A Claude directory listing exists at `claude.com/connectors/intuit-mailchimp`. Only Owners or Admins can authorize it — [Carly blog, 26 Jun 2026, updated 21 Oct 2026 (competitor)](https://www.usecarly.com/blog/claude-mailchimp-integration/)
- A remote endpoint `ai-inc.mailchimp.com/claude/mcp/v2` (Streamable HTTP, OAuth) is listed by a directory. The page returned 403 to direct fetch, so this rests on the search snippet — [mcpservers.org](https://mcpservers.org/remote-mcp-servers/mailchimp)
- Separate official MCP server for Mandrill (transactional) at `mandrillapp.com/mcp`: 9 tools, static bearer API key, no Marketing API audiences or campaigns — [Growth Method, Sept 2026 (secondary)](https://growthmethod.com/mailchimp-mcp-server/)
- Unofficial: AnythingMCP connector (`mailchimp_list_audiences`, `mailchimp_upsert_member`) — [AnythingMCP](https://anythingmcp.com/guides/connect-mailchimp-to-claude); Apify (56 tools) — [Apify](https://apify.com/engaging_image/mailchimp-mcp-server); CData — [CData](https://cdn.cdata.com/help/CMK/mcp)

**HubSpot (official)**
- Remote at `https://mcp.hubspot.com`, Streamable HTTP. OAuth with PKCE (S256) is required, through an "MCP Connector" created in HubSpot (Development > MCP Connectors). Access is per user and follows that user's HubSpot permissions. The page states no overall beta or GA status, and only revenue-object reads and quotes are labeled beta — [HubSpot Developers, Integrate with the remote HubSpot MCP server (no date)](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)
- Public beta in September 2025, GA on 13 April 2026 (secondary) — [tl;dv](https://tldv.io/blog/hubspot-mcp/); public beta announcement — [HubSpot Community (403 on fetch)](https://community.hubspot.com/t5/Developer-Announcements/The-HubSpot-MCP-Server-available-in-Public-Beta/m-p/1144974)

### Inferences
- In this user's own Claude session, the claude.ai connector list includes "Meta Ads" and "Brevo" entries (authenticate-only stubs were visible). So Claude exposes connectors for both, but the tool surface behind them could not be inspected from here. This is an observation from the session, not a published source.
- Every official hosted server (Meta, TikTok, Klaviyo, HubSpot, Mailchimp connector) authenticates as an end user via OAuth and inherits that user's permissions. Brevo and ActiveCampaign can also run on account-level API keys or URLs. Whichever human connected the server, the agent can do whatever that human can do in the platform, unless the platform's own controls (Meta rules, Klaviyo read-only, HubSpot confirmations) narrow it.

### Gaps
- Meta's own beta/GA label and launch date are not on Meta's pages. The dates come from secondary sources.
- TikTok's official tool list could not be read (JS-rendered portal).
- ActiveCampaign's remote auth method (OAuth vs token-in-URL) is not confirmed. The help article returned 403.
- The Mailchimp marketing MCP endpoint (`ai-inc.mailchimp.com`) is unverified against an Intuit primary source.
- HubSpot's GA date comes only from a secondary source.
- No official LinkedIn or Google Data Manager MCP server was found. Searching in October 2026 turned up no evidence either exists.

## 2. Full list of tools; read-only or write?

### Takeaway
Meta, TikTok, Klaviyo, ActiveCampaign, Brevo and HubSpot all expose write tools that touch contacts or audiences. Google's official server is three read-only tools. Mailchimp's Claude connector is a campaign planner, and a competitor reports it has no subscriber writes. Several vendors add guardrails, which are vendor behavior rather than schema limits: Meta's paused-by-default creation and admin rules, HubSpot's confirmation on writes, ActiveCampaign's prepare/confirm sends, and Klaviyo's read-only and toolset flags.

### Cited Findings

**Meta (official)**
- Meta groups tools into seven categories: reporting, ad creation and management, catalog, signals and datasets, help and troubleshooting, A/B tests and lift studies, and activity logs — [Meta overview](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-overview)
- The "Ad creation and management" page lists 28 tools. Custom-audience tools: `ads_get_ad_account_custom_audiences` (R), `ads_get_custom_audience` (R), `ads_get_custom_audience_adsets` (R), `ads_create_custom_audience` (W; "customer file, website, lookalike, app, engagement, or offline conversion"), `ads_update_custom_audience` (W; name, description, rule, labels), `ads_update_custom_audience_users` (W; "Add or remove users on a customer list audience by uploading hashed personal data") and `ads_delete_custom_audience` (W). Campaign tools: `ads_create_campaign`, `ads_create_ad_set` and `ads_create_ad` (all created paused), `ads_update_entity`, `ads_activate_entity` (starts spend) and `ads_create_creative`. Instagram: `ads_boost_ig_post`. Read tools: `ads_get_ad_entities` (primary reporting tool) and `ads_library_search` — [Meta, Ad creation and management tools (no date)](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-ad-creation-and-management)
- Signals and datasets tools: `ads_get_datasets`, `ads_get_dataset_details`, `ads_get_dataset_stats`, `ads_get_dataset_quality` (EMQ), `ads_pixel_event_*` and `ads_pixel_parameter_*` (CRUD on pixel rules), and `ads_get_customconversions`. None uploads events or users — [Meta, Signals and datasets tools](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-signals-and-datasets)
- Tool count is contested: 29 at launch per several sources — [Jon Loomer, 5 May 2026](https://www.jonloomer.com/meta-ads-ai-connectors-claude/); [Digital Applied, 7 Jun 2026](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook). "Meta's docs list 91 tools in seven groups" — [Contextbolt, 15 Oct 2026](https://contextbolt.com/blog/meta-ads-mcp/). Digital Applied's June breakdown of the 29 tools did not include audience tools, so the custom-audience tools may have arrived after launch.

**Google Ads (official)**
- Three tools: `list_accessible_customers`, `search` (GAQL) and `get_resource_metadata`. Resources: `discovery-document`, `metrics`, `segments`, `release-notes`. "Strictly read-only … cannot modify bids, pause campaigns, or create new assets" — [Google Ads API docs (updated 2026-10-16)](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server); [GitHub](https://github.com/googleads/google-ads-mcp)

**TikTok (official)**
- Only `smart_plus_ad_create`, `smart_plus_ad_update` and `smart_plus_ad_status_update` are named in secondary sources. Other categories: campaign/ad group management, reporting and analytics, audience and targeting, e-commerce catalogs, creative management — [MCP Playground](https://mcpplaygroundonline.com/mcp-servers/tiktok)
- Read/write "across the full campaign lifecycle" — [Digital Applied](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook). A search-engine summary says the TikTok portal lists audience tools for file-based creation, rule-based creation, lookalikes, sharing and saved audiences. This could not be verified against the page body — [TikTok portal (JS-rendered)](https://business-api.tiktok.com/portal/docs/tiktok-ads-mcp-server/v1.3)

**Klaviyo (official)** — [Klaviyo, Available tools (no date)](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)
- Profiles (W): `create_profile`, `update_profile`, `create_or_update_profile`, `subscribe_profile_to_marketing`, `unsubscribe_profile_from_marketing`, `bulk_import_profiles`, `bulk_suppress_profiles`, `bulk_unsuppress_profiles`, `merge_profiles`. Profiles (R): `get_profiles`, `get_profile`, `get_bulk_import_profiles_job(s)`, `get_profile_bulk_export_job`, `get_download_for_profile_bulk_export_job` (Beta)
- Lists and segments (W): `create_list`, `update_list`, `delete_list`, `add_profiles_to_list`, `remove_profiles_from_list`, `create_segment`, `update_segment`, `delete_segment`
- Events (W): `bulk_create_events` and `create_event` (local only). Campaigns (W) include `create_campaign` and `send_campaign`. Data privacy (W): `request_profile_deletion`
- Server flags: `read-only=true` strips write tools; `toolsets=profiles:read,…` scopes by resource and access; `core-tools-only` limits to ~30 tools; `beta` enables unstable tools — [Klaviyo connect page](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server.md)

**ActiveCampaign (official)** — [ActiveCampaign, MCP Available Tools (updated 2026-10-23)](https://developers.activecampaign.com/page/mcp-available-tools/)
- 396 tools: 90 "core" and 306 "API catalog" tools, the latter mapping one-to-one to v3 endpoints, mostly read, with creates but "update and delete operations are not currently exposed through the catalog"
- Contacts: `create_or_update_contact` (W, email as key), `update_contact` (W), `bulk_import_contacts` (W), `bulk_import_status_list` (R). Lists: `create_list`, `update_list`, `add_contact_to_list` (W; status Active, Unsubscribed or Unconfirmed). Tags: `create_contact_tag`, `add_tag_to_contact` (W). Automations: `add_contact_to_automation` (W). Sending: `prepare_campaign_send` → `confirm_campaign_send` ("after user approval"). Catalog writes include `catalog_create-a-new-contact` and `catalog_apply-tags-to-a-contact`

**Brevo (official)**
- Brevo's page names modules, not tools — [Brevo MCP Server](https://developers.brevo.com/docs/mcp-protocol). Tool names as surfaced through a gateway that proxies Brevo's server: `contacts_get_contacts` (R), `contacts_create_contact` (W; `email`, `attributes`, `listIds`, `emailBlacklisted`, `updateEnabled`…), `contacts_update_contact` (W; `listIds`, `unlinkListIds`…), `contact_import_export_import_contacts` (W), `contact_import_export_update_batch_contacts` (W), `contact_import_export_create_doi_contact` (W; double opt-in), `contact_import_export_get_contacts_from_list` (R), `lists_get_lists`/`lists_get_list` (R) — [Scalekit Brevo MCP connector (names prefixed `brevomcp_`)](https://docs.scalekit.com/agentkit/connectors/brevomcp/)

**Mailchimp (official connector)**
- No published tool list. It reads past campaign results, then drafts, designs and saves campaigns. Per a competitor, it "cannot add subscribers, apply tags, or segment audiences" — [Carly, updated 21 Oct 2026](https://www.usecarly.com/blog/claude-mailchimp-integration/); [Mailchimp, 3 Jun 2026](https://mailchimp.com/resources/connect-mailchimp-to-claude/)

**HubSpot (official)** — [HubSpot remote MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)
- Reads: `get_user_details`, `get_organization_details`, `discover_hubspot_schema`, `search_crm_objects`, `get_crm_objects`, `query_crm_data`, `search_properties`, `get_properties`, `search_owners`, `read_campaign_data`, `get_marketing_email_analytics`, plus others
- Writes: `manage_crm_objects` (create/update records and activities; "requires confirmation"), `manage_segment` (create segments; add or remove records in static segments; requires confirmation), `manage_custom_properties`, `manage_custom_pipelines`, `manage_campaign_objects`, `manage_marketing_email` (drafts), `manage_landing_page`, `manage_website_page`, `manage_blog_post`, `submit_feedback`

### Inferences
- Meta's official tool list now covers the exact operation Padhoc's Meta destination would perform (create a customer-list audience, then add hashed users). The other ad platforms' official servers either cannot do it (Google is read-only), are unverified (TikTok), or do not exist (LinkedIn).
- Among email/CRM tools, Klaviyo, ActiveCampaign, Brevo and HubSpot all let an agent create contacts and put them on lists. Mailchimp's official connector apparently does not.

### Gaps
- Meta's full 91-tool inventory (if that number is right) was not retrievable as one list. Only the per-category pages were read.
- Parameter schemas for Meta, Klaviyo, ActiveCampaign and HubSpot write tools are not published on the docs pages read. The live `tools/list` response would be authoritative.
- TikTok tool names for audiences are unverified.

## 3. Can it create audiences, add users, import or subscribe contacts? Batch and payload limits

### Takeaway
Yes on Meta (create a customer-file audience; add or remove hashed users), Klaviyo (create profiles, bulk import, add to list, subscribe with consent), ActiveCampaign (create/update, bulk import, add to list with status), Brevo (create, batch update, bulk import incl. a `newList`, double opt-in) and HubSpot (create contacts; add to static segments). Each requires the user to confirm writes. Not on Google (read-only) or the Mailchimp connector (reported). TikTok probably can (official "audience" category; the underlying API supports file-based customer audiences), but this is unverified. None of the MCP docs state per-call limits. The limits below are the underlying API limits, which the MCP tools presumably inherit.

### Cited Findings

**Per-platform capability and limits**

| Platform | Create audience / list | Add users / contacts | Bulk import | Consent / subscribe | Documented limits | Source |
|---|---|---|---|---|---|---|
| Meta (official) | `ads_create_custom_audience` (customer file, lookalike, …) | `ads_update_custom_audience_users`, hashed personal data, add/remove | Same tool; no separate bulk tool | n/a (ads); Custom Audience Terms must be accepted | MCP page: none. Marketing API: max 10,000 users per request, sessions via `session_id`/`batch_seq`/`last_batch_flag` (90-min window) | [Meta MCP tools](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-ad-creation-and-management); [Meta Customer File Custom Audiences](https://developers.facebook.com/documentation/ads-commerce/marketing-api/audiences/guides/custom-audiences.md) |
| Google Ads (official) | No | No | No | n/a | Read-only | [Google docs](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server) |
| LinkedIn | No official server | Unofficial `upload_audience_csv` | Unofficial | n/a | Matching up to 48h; ~300 matched members to serve (unofficial listing) | [Glama](https://glama.ai/mcp/servers/s9305l9dhb) |
| TikTok (official) | "Audience and targeting" category; names unverified | Unverified | API: two-step file upload then create | n/a | API: 400 audiences per advertiser; up to 48h to activate | [TikTok, Create an audience by file](https://business-api.tiktok.com/portal/docs/create-an-audience-by-file/v1.3) |
| Klaviyo (official) | `create_list`, `create_segment` | `add_profiles_to_list`, `create_or_update_profile` | `bulk_import_profiles` (can attach a list) | `subscribe_profile_to_marketing` | MCP: none. API bulk import: 10,000 profiles / 5 MB per request, 100 KB per profile, scopes `lists:write` + `profiles:write`. API bulk subscribe: 1,000 profiles per call | [Klaviyo tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools); [bulk_import_profiles](https://developers.klaviyo.com/en/reference/bulk_import_profiles); [bulk_subscribe_profiles](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles) |
| ActiveCampaign (official) | `create_list` | `create_or_update_contact`, `add_contact_to_list` (Active/Unsubscribed/Unconfirmed), `add_tag_to_contact` | `bulk_import_contacts` ("10 or more contacts in one request") | Status set on list membership | Minimum 10 for bulk; per-call max not on page | [AC MCP tools](https://developers.activecampaign.com/page/mcp-available-tools/) |
| Brevo (official) | `newList` param on import (no dedicated create-list tool seen) | `create_contact` with `listIds`; `update_batch_contacts` (max 100 per request) | `import_contacts` (`fileBody`/`jsonBody` max 10 MB, ~8 MB recommended; or `fileUrl`) | `create_doi_contact` (double opt-in); API import also has `consentGroupIds` | As stated | [Scalekit Brevo MCP](https://docs.scalekit.com/agentkit/connectors/brevomcp/); [Brevo Import contacts API](https://developers.brevo.com/reference/import-contacts.md) |
| Mailchimp (official connector) | Reported no | Reported no | No | No | n/a | [Carly](https://www.usecarly.com/blog/claude-mailchimp-integration/) |
| HubSpot (official) | `manage_segment` creates static or dynamic segments | `manage_crm_objects` (create/update contacts); `manage_segment` adds/removes records in static segments | No import tool listed | Not documented | `get_crm_objects` max 100 IDs; search max 200 results/page; no batch size given for writes; writes need confirmation | [HubSpot MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server) |

**Further detail**
- Meta: entities created via MCP are paused by default, and the AI client asks for confirmation before activation. The page doesn't give a default status for audience tools — [Meta MCP tools](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-ad-creation-and-management)
- Meta Marketing API: creating or using audiences needs the Custom Audience Terms accepted (else error 1870090). Since 2 September 2025, audiences suggesting health conditions or financial status are flagged and blocked (operation status 471) — [Meta Customer File Custom Audiences](https://developers.facebook.com/documentation/ads-commerce/marketing-api/audiences/guides/custom-audiences.md)
- Klaviyo bulk subscribe: `consent` must be `SUBSCRIBED`. `historical_import=true` requires a past `consented_at`, skips double opt-in and bypasses "Added to list" flows. Without it, double opt-in lists send a confirmation first. "Add Profile to List" adds without changing subscription status — [Klaviyo bulk_subscribe_profiles](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles)
- Klaviyo bulk import adds profiles to a list via `relationships.lists`, but the page doesn't say importing subscribes them — [Klaviyo bulk_import_profiles](https://developers.klaviyo.com/en/reference/bulk_import_profiles)
- HubSpot: dynamic segments cannot have records added or removed — [HubSpot MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)
- TikTok API: file types `phone_SHA256`, `email_SHA256`, `MAID`, `MAID_SHA256`, `MAID_MD5`; multiple ID types need `MULTIPLE_TYPES`. Upload `/dmp/custom_audience/file/upload/` returns a `file_path`, which `/dmp/custom_audience/create/` consumes — [TikTok, Create an audience by file](https://business-api.tiktok.com/portal/docs/create-an-audience-by-file/v1.3) (per search summary; page is JS-rendered)
- Unofficial Meta servers: `add_users_to_audience` takes a JSON string of SHA-256-hashed emails or phones with a `schema` array — [Glama, mikusnuz/meta-ads-mcp](https://glama.ai/mcp/servers/mikusnuz/meta-ads-mcp/tools/add_users_to_audience)

### Inferences
- Through Meta's, Klaviyo's, ActiveCampaign's and HubSpot's MCP tools, rows (or hashes of rows) must be passed inline as tool arguments. They would therefore pass through the model's context window. That is directly incompatible with Padhoc's rule that "agents never get rows". Hashed identifiers are still personal data under GDPR (pseudonymised, not anonymised), so hashing does not change this.
- A rough cost estimate (my calculation, not a sourced figure): a full Meta batch of 10,000 SHA-256 email hashes is ~640 KB of hex, roughly a quarter to a third of a million tokens. That exceeds or nearly exhausts most context windows. So agent-driven inline upload is only practical for small lists, regardless of policy.
- Vendors' confirmation prompts (HubSpot, Meta activation, ActiveCampaign sends) are approvals by the human in the chat client, per tool call. They are not a signed, auditable approval of a frozen dataset like Padhoc's.

### Gaps
- Exact parameter schemas, and per-call caps, for `ads_update_custom_audience_users`, `bulk_import_profiles` (MCP), `bulk_import_contacts` (MCP) and `manage_segment`. Also whether Meta's MCP accepts plaintext and hashes server-side, or requires pre-hashed values.
- Whether Klaviyo's `subscribe_profile_to_marketing` handles one profile or many per call, and whether it exposes `historical_import`/`consented_at`.
- ActiveCampaign's underlying bulk import maximum per request (not on the MCP page; not verified).
- Whether HubSpot's `manage_crm_objects` batches.

## 4. Does any tool accept a file URL, upload handle or external reference? Could a server pull data from a third party by ID?

### Takeaway
Only Brevo's official MCP `import_contacts` tool accepts a file URL (`fileUrl`, which Brevo fetches itself). That is the same mechanism Padhoc's Brevo destination already uses server-side. TikTok's underlying audience API uses an upload handle (`file_path`), but it is unconfirmed whether the MCP exposes it. Meta, Klaviyo, ActiveCampaign and HubSpot MCP tools take inline data only. No official server documents pulling from a third-party system by ID. The only "pull" patterns are Brevo's `fileUrl` and Klaviyo's image-only `upload_image_from_url`.

### Cited Findings
- Brevo MCP `brevomcp_contact_import_export_import_contacts`: "Exactly one of `fileBody`, `jsonBody`, or `fileUrl` is required". `fileUrl` accepts .txt/.csv/.json. Inline bodies are capped at 10 MB, and the vendor recommends `fileUrl` for larger files — [Scalekit Brevo MCP connector](https://docs.scalekit.com/agentkit/connectors/brevomcp/). Underlying API: `fileUrl` is a "URL of a remote file (not a local file)", plus `notifyUrl` (called on completion) and `processId` returned (202) — [Brevo Import contacts API](https://developers.brevo.com/reference/import-contacts.md)
- Klaviyo `bulk_import_profiles` (API) is inline JSON:API only, with no file-URL option — [Klaviyo bulk_import_profiles](https://developers.klaviyo.com/en/reference/bulk_import_profiles). Klaviyo's MCP has `upload_image_from_url` (images only) — [Klaviyo tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)
- Meta `ads_update_custom_audience_users` is described as "uploading hashed personal data". No URL or handle parameter is documented — [Meta MCP tools](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-ad-creation-and-management)
- TikTok API: two-step upload, where the file upload returns `file_path` and the create call references it — [TikTok, Create an audience by file](https://business-api.tiktok.com/portal/docs/create-an-audience-by-file/v1.3)
- Unofficial LinkedIn server: `audience_from_salesforce` builds audiences from Salesforce SOQL queries, a third-party pull — [Glama LinkedIn Ads MCP](https://glama.ai/mcp/servers/s9305l9dhb)
- HubSpot MCP lists no import tool. `manage_crm_objects` and `manage_segment` work on records or IDs inside HubSpot — [HubSpot MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)

### Inferences
- In principle, an agent could call Brevo's MCP `import_contacts` with a Padhoc-signed `fileUrl` and never see rows. But the agent would then hold a URL, and the destination choice would move from admin config into the agent's hands. Both break Padhoc's rules: agents never get URLs, and destinations are admin-configured. Padhoc's current design (the worker calls Brevo's API with `fileUrl` after approval) gets the same benefit without those exposures.
- For Meta, Klaviyo, ActiveCampaign and HubSpot, the only way to keep rows out of the agent is to have a server-side worker (Padhoc's) call the platform's regular API. Their MCP servers are designed for inline, conversational writes.
- If TikTok's MCP exposes the file-upload step, the upload itself still has to come from somewhere with the file. That would be the agent's environment, which again puts rows in agent reach.

### Gaps
- Brevo's own MCP tool schema is confirmed only via a third-party gateway (Scalekit), not Brevo's docs.
- No source found on whether any official server can fetch from S3, GCS or a signed URL other than Brevo's `fileUrl`.

## 5. PII, hashing and consent guidance in the MCP server docs

### Takeaway
The MCP-specific docs say almost nothing about PII, hashing or consent. Meta's MCP page says only "hashed personal data". The real rules sit in the underlying API docs: Meta's SHA-256 normalization, Custom Audience Terms and Limited Data Use, and Klaviyo's consent and `historical_import` rules. Klaviyo's MCP docs warn about prompt injection via user-generated content. HubSpot blocks some data when "Sensitive Data" is enabled. Vendors' guardrails focus on spend and send confirmation, not on data minimisation.

### Cited Findings
- Meta MCP: the only PII wording is "uploading hashed personal data". It doesn't say who hashes — [Meta MCP tools](https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-tools-ad-creation-and-management)
- Meta Marketing API: "You must hash data as SHA256", with per-field normalization (email trimmed and lowercased; phone digits with country code; and so on). `EXTERN_ID`, MADID and page-scoped IDs need not be hashed. `customer_file_source` takes USER_PROVIDED_ONLY, PARTNER_PROVIDED_ONLY or BOTH. LDU flagging applies for California. Unused customer-file audiences are deleted after 2 years. `EXTERN_ID` data is kept 90 days — [Meta Customer File Custom Audiences](https://developers.facebook.com/documentation/ads-commerce/marketing-api/audiences/guides/custom-audiences.md)
- Klaviyo MCP: UGC tools are flagged, and the docs advise "carefully reviewing each tool call to ensure the client isn't acting on malicious instructions". They can be disabled with `disable-tools-with-user-generated-content=true`. `request_profile_deletion` is exposed — [Klaviyo connect page](https://developers.klaviyo.com/en/docs/connect_to_the_klaviyo_mcp_server.md); [Klaviyo tools](https://developers.klaviyo.com/en/docs/klaviyo_mcp_server_available_tools)
- Klaviyo API consent: subscription requires `consent: SUBSCRIBED`. `historical_import` with a past `consented_at` is for already-collected consent — [Klaviyo bulk_subscribe_profiles](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles)
- HubSpot MCP: if "Sensitive Data" is enabled, activity and conversation data are blocked via MCP. This doesn't apply to standard CRM APIs — [HubSpot MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)
- Brevo: the import API supports `consentGroupIds` and email/SMS blacklisting flags. The MCP exposes a double-opt-in create tool — [Brevo Import contacts API](https://developers.brevo.com/reference/import-contacts.md); [Scalekit Brevo MCP](https://docs.scalekit.com/agentkit/connectors/brevomcp/)
- ActiveCampaign MCP page documents no consent fields. List status can be set to Active, Unsubscribed or Unconfirmed — [AC MCP tools](https://developers.activecampaign.com/page/mcp-available-tools/)
- Data sovereignty quote on platform-run MCPs: "If you route through someone else's MCP, you lose visibility into how agents are querying you" (Shirley Marschall) — [Digiday, 13 May 2026](https://digiday.com/marketing/tiktok-launches-mcp-server-to-let-ai-agents-run-campaigns/)
- Account risk: earlier "unexplained account shutdowns" tied to unapproved AI integrations. The MCP error-check tool "only catches configuration errors, not policy rejections or account-level restrictions" — [Jon Loomer, 5 May 2026](https://www.jonloomer.com/meta-ads-ai-connectors-claude/)

### Inferences
- None of the vendors' MCP docs tell agents not to pass raw PII through the model, or discuss the fact that tool arguments are logged by MCP clients and model providers. The PII-in-context risk is unaddressed by vendors, and Padhoc's design addresses it.
- Because the docs don't say whether Meta's MCP hashes server-side, an agent might send plaintext emails into the tool call. Either way, plaintext would have been in the model's context to compute hashes.

### Gaps
- No MCP-specific privacy or data-retention statement was found for any vendor, covering what is logged of tool arguments.
- Meta's "ads MCP server rules" have no documentation page, so it is unknown whether audiences or user uploads can be restricted by rule.

## 6. Rate limits and cost

### Takeaway
All official servers are free to connect (included with the platform account). Meta's MCP is "free in beta, pricing TBD". Rate limits are the underlying API limits. Meta's points-based ad-account limits are reported by a secondary source. Klaviyo publishes per-endpoint limits. TikTok advises spacing operations. Others publish none for MCP.

### Cited Findings
- Meta: free during beta, pricing TBD, no published MCP limits — [Digital Applied, 7 Jun 2026](https://www.digitalapplied.com/blog/official-ads-mcp-servers-meta-google-tiktok-2026-playbook). On Limited access, an ad account gets 60 points (read 1, write 3), with a 300 s block when exceeded. Full access raises this to 9,000 points with a 60 s block. Ad set budgets can change 4 times per hour (error 613) — [Contextbolt, 15 Oct 2026](https://contextbolt.com/blog/meta-ads-mcp/)
- Klaviyo API: bulk import is 10 requests/s burst and 150/min steady. Bulk subscribe is 75/s burst and 750/min steady — [bulk_import_profiles](https://developers.klaviyo.com/en/reference/bulk_import_profiles); [bulk_subscribe_profiles](https://developers.klaviyo.com/en/reference/bulk_subscribe_profiles)
- TikTok: keep operations on one Upgraded Smart+ ad to one every 5 seconds. The flat endpoint loads ~400 tools, and the layered endpoint is suggested for smaller models — [MCP Playground](https://mcpplaygroundonline.com/mcp-servers/tiktok)
- Google: no MCP-specific limits or costs on the page. Self-hosting on Cloud Run carries normal Cloud Run cost — [Google docs](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server)
- HubSpot: no rate limits on the MCP page. Tool availability varies by subscription tier (e.g., AEO needs Marketing Hub Pro/Enterprise) — [HubSpot MCP docs](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server)
- ActiveCampaign: the MCP page lists no rate limits. The unofficial `mcp-activecampaign` throttles to 5 req/s with retries on 429 — [Glama, AlexlaGuardia/MCP-Activecampaign](https://glama.ai/mcp/servers/AlexlaGuardia/MCP-Activecampaign)
- Brevo: no rate limits on the MCP or import API page — [Brevo MCP](https://developers.brevo.com/docs/mcp-protocol); [Import contacts](https://developers.brevo.com/reference/import-contacts.md)

### Inferences
- The binding cost of agent-driven list uploads is not platform pricing. It is model tokens and context-window size (see the estimate in section 3), plus the risk of hitting ad-account write budgets on Meta.

### Gaps
- No primary-source rate limits for Meta's MCP, TikTok's MCP, HubSpot's MCP, ActiveCampaign's MCP or Brevo's MCP.
- Meta's post-beta pricing is not announced.
