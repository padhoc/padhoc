# How MCP moves data, and what that means for moving bulk personal data (100k e-mail addresses) through an agent

Researched 2026-10-27. Spec citations are to the current revision, **2026-07-28**, unless marked otherwise. Pages fetched under `/specification/latest/` resolved to 2026-07-28 content. Some items are marked "(not re-fetched this session)": these come from prior knowledge of stable primary URLs and should be spot-checked before they are quoted verbatim.

Spec timeline, for orientation:
- **2025-06-18**: added structured tool output (`structuredContent`, `outputSchema`), `resource_link` content in tool results, and form elicitation (not re-fetched this session; see [2025-06-18 changelog](https://modelcontextprotocol.io/specification/2025-06-18/changelog)).
- **2025-11-25**: added URL-mode elicitation and experimental tasks (confirmed indirectly by the [elicitation page](https://modelcontextprotocol.io/specification/latest/client/elicitation) and the [2026-07-28 changelog](https://modelcontextprotocol.io/specification/latest/changelog)).
- **2026-07-28** (released 28 Jul 2026, [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-07-28/)):
  - made the protocol stateless, removing sessions and the `initialize` handshake;
  - added explicit state handles;
  - moved tasks into an extension;
  - introduced Multi Round-Trip Requests (MRTR);
  - deprecated Sampling, Roots and Logging.

---

## 1. Architecture: host / client / server roles, and whether servers can talk to each other

### Takeaway
MCP is hub-and-spoke. A host runs one client per server, each with a 1:1 connection. The spec has no primitive for one server to talk to another: "cross-server interactions are controlled by the host." Data moves from server A to server B only if the host or model reads A's tool result and writes it into B's tool arguments, or if the servers share an out-of-band channel (a URL, an ID, a shared store) that MCP doesn't define. In practice the model's context is the bus, and the model is the copier.

### Cited Findings
- "The Model Context Protocol (MCP) follows a client-host-server architecture where each host can run multiple client instances. MCP is a stateless protocol: every request is self-contained…" — [MCP spec 2026-07-28, Architecture](https://modelcontextprotocol.io/specification/latest/architecture)
- The host "Creates and manages multiple client instances", "Enforces security policies and consent requirements", "Handles user authorization decisions", "Coordinates AI/LLM integration and sampling", and "Manages context aggregation across clients" — [Architecture](https://modelcontextprotocol.io/specification/latest/architecture)
- Each client "Communicates with exactly one server" and "Maintains security boundaries between servers". "A host application creates and manages multiple clients, with each client having a 1:1 relationship with a particular server." — [Architecture](https://modelcontextprotocol.io/specification/latest/architecture)
- Design principle 3: "Servers should not be able to read the whole conversation, nor 'see into' other servers". The sub-bullets are "Full conversation history stays with the host", "Each server maintains isolation", "Cross-server interactions are controlled by the host", "Host process enforces security boundaries". — [Architecture](https://modelcontextprotocol.io/specification/latest/architecture)
- Tools are "**model-controlled**, meaning that the language model can discover and invoke tools automatically based on its contextual understanding and the user's prompts." The message-flow diagram is: `LLM->>Client: Select tool to use`, then `Client->>Server: tools/call`, then `Server-->>Client: Tool result`, then `Client->>LLM: Process result`. — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- In the 2026-07-28 revision, a server that needs input from the client (sampling, elicitation, roots) returns an `InputRequiredResult` *inside its reply* rather than sending a server-initiated request. Servers "Request client input (sampling, elicitation, roots) via `InputRequiredResult` within a reply". — [Architecture](https://modelcontextprotocol.io/specification/latest/architecture); [Changelog item 7, SEP-2322](https://modelcontextprotocol.io/specification/latest/changelog)
- The 2026-07-28 "Stateful Tools" guidance says: "The model is responsible for carrying `basket_id` forward; the server stores the cart contents under that key and looks them up on each call." — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools). The release post says a server should "mint an explicit handle from a tool and have the model pass it back as an argument." — [MCP blog, 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- The release post says nothing about large data, files or server-to-server handoff. — [MCP blog, 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

### Inferences
- Applied to the scenario, "Padhoc MCP → agent → Meta Ads MCP":
  - Every e-mail address that reaches the Meta Ads server has to appear in a `tools/call` argument that the LLM generated token by token.
  - Before that, the same addresses must have entered the model's context as a tool result from the source server.
  - So the data crosses the model twice: once as input tokens and once as output tokens.
  - MCP offers no shortcut. The spec deliberately isolates servers from each other.
- The only routes that skip the model are outside MCP's data model:
  - server A hands out a reference (URL or ID) that server B dereferences itself;
  - host-side code moves the data (code execution, section 5);
  - the two systems integrate directly, which is Padhoc's worker-push design.
- The 2026-07-28 handle guidance formally endorses the pattern Padhoc already uses: a server-minted opaque ID that the model passes along, instead of the data itself.

### Gaps
- I found no SEP or 2026 roadmap item that defines a native server-to-server transfer primitive, such as "server A streams a blob to server B". The 2026-07-28 changelog and release post don't mention one. I can't rule out an open SEP proposing one.

---

## 2. Which primitives matter for data transfer, and where their content ends up

### Takeaway
Tool results (`content` and, usually, `structuredContent`) go to the client, and the host normally feeds them to the model. Tool arguments are written by the model.
- Resources are "application-driven". The host decides whether their content enters context. Annotations such as `audience: ["user"]` are only hints.
- `resource_link` lets a tool return a URI instead of bytes, but a host may still fetch it and put the content into context.
- URL-mode elicitation (2025-11-25) is the one spec mechanism explicitly designed so that data does *not* pass through the client or LLM. It covers user↔server interactions such as credentials and payments, not bulk server↔server transfer.
- Sampling is deprecated as of 2026-07-28.
- Tasks became an extension (`io.modelcontextprotocol/tasks`) for long-running or async calls. Tasks change *when* a result arrives, not *where* it goes.
- MCP Apps UI resources and the OpenAI Apps SDK's `_meta` are the documented channels for data that goes to a UI widget and not to the model.

### Cited Findings

**Tools**
- A tool result's `content` can hold text, image, audio, `resource_link` and embedded `resource` items. "All content types… support optional annotations that provide metadata about audience, priority, and modification times." — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- "**Structured** content is returned as a JSON value in the `structuredContent` field… For backwards compatibility, a tool that returns structured content SHOULD also return the serialized JSON in a TextContent block." 2026-07-28 loosened `structuredContent` to allow any JSON value (SEP-2106). — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools); [Changelog minor 10](https://modelcontextprotocol.io/specification/latest/changelog)
- If an `outputSchema` is present, "Servers **MUST** provide structured results that conform to this schema. Clients **SHOULD** validate…". The spec's own example is a `list_users` tool returning `[{"id","name","email"}…]`, with the e-mail addresses also repeated in the text block. That is exactly the "rows to the model" pattern. — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- On resource links: "A tool **MAY** return links to Resources… the tool will return a URI that can be subscribed to or fetched by the client". "Resource links returned by tools are not guaranteed to appear in the results of a `resources/list` request." — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- Embedded resources carry the full `text` or `blob` inline in the tool result. — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- Client security guidance: clients **SHOULD** "Show tool inputs to the user before calling the server, to avoid malicious or accidental data exfiltration" and "Validate tool results before passing to LLM". — [Tools, Security Considerations](https://modelcontextprotocol.io/specification/latest/server/tools)

**Resources**
- "Resources in MCP are designed to be **application-driven**, with host applications determining how to incorporate context based on their needs". This can include "automatic context inclusion, based on heuristics or the AI model's selection." — [Resources](https://modelcontextprotocol.io/specification/latest/server/resources)
- Annotations: `audience` is "An array indicating the intended audience(s)… Valid values are `"user"` and `"assistant"`". Clients "can use these annotations to: Filter resources based on their intended audience; Prioritize which resources to include in context". This is advisory wording, not normative. — [Resources](https://modelcontextprotocol.io/specification/latest/server/resources)
- Resource templates use RFC 6570 URI templates. Binary content is base64 `blob`. Resources have an optional `size` in bytes. — [Resources](https://modelcontextprotocol.io/specification/latest/server/resources)
- For `https://` URIs, servers "SHOULD use this scheme only when the client is able to fetch and load the resource directly from the web on its own—that is, it doesn't need to read the resource via the MCP server." — [Resources](https://modelcontextprotocol.io/specification/latest/server/resources)
- Claude Code's resource handling: "Resources are automatically fetched and included as attachments when referenced" with @ mentions, and "Claude Code automatically provides tools to list and read MCP resources when servers support them". In other words, resource content does end up in model context there. — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)

**Elicitation**
- Two modes. In form mode, "Data is exposed to the client." In URL mode, "Out-of-band interaction via URL navigation. Data (other than the URL itself) is **not** exposed to the client." — [Elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation)
- "URL mode elicitation is introduced in the `2025-11-25` version". It is meant for "auth flows, payment processing, and other sensitive or secure operations". This "ensures that sensitive credentials never pass through the LLM context, MCP client or any intermediate MCP servers". — [Elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation)
- Servers "**MUST NOT** use form mode elicitation to request sensitive information such as passwords, API keys, access tokens, or payment credentials". However, "General contact or profile information (such as a name, email address…) is not categorically prohibited" in form mode. — [Elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation)
- 2026-07-28 removed `notifications/elicitation/complete` and `elicitationId` (both introduced in 2025-11-25). Under MRTR, the client learns the outcome by retrying the original request. — [Changelog minor 11](https://modelcontextprotocol.io/specification/latest/changelog)

**Sampling**
- Sampling, Roots and Logging are deprecated in 2026-07-28 (SEP-2577). "Integrate directly with LLM provider APIs instead of Sampling". The `includeContext` values `"thisServer"`/`"allServers"` are now formally Deprecated (they were soft-deprecated in 2025-11-25). — [Changelog, Deprecated 1 and 3](https://modelcontextprotocol.io/specification/latest/changelog). The release post adds: "They still work, and they'll keep working for at least twelve months." — [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

**Tasks**
- Tasks were experimental in core in 2025-11-25. In 2026-07-28 they moved to the official extension `io.modelcontextprotocol/tasks`. The extension replaces blocking `tasks/result` with polling via `tasks/get`, adds `tasks/update` for client-to-server input, removes `tasks/list`, and lets servers return task handles unsolicited (SEP-2663). — [Changelog item 6](https://modelcontextprotocol.io/specification/latest/changelog)

**Other 2026-07-28 changes**
- Sessions and `Mcp-Session-Id` are removed. "Servers that need cross-call state use explicit, server-minted handles passed as ordinary tool arguments" (SEP-2567). `initialize` is removed, and each request carries version and capabilities in `_meta` (SEP-2575). `server/discover` and `subscriptions/listen` are added. `ttlMs`/`cacheScope` are added on list and read results (SEP-2549). `x-mcp-header` mirrors parameters into HTTP headers (SEP-2243). — [Changelog](https://modelcontextprotocol.io/specification/latest/changelog)
- On `x-mcp-header`: "Server developers **SHOULD NOT** mark sensitive parameters (passwords, API keys, tokens, PII) with `x-mcp-header`, as header values are visible to network intermediaries." — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)

**UI-only channels**
- MCP Apps is now an official extension alongside Tasks and Enterprise Managed Authorization. — [MCP blog, 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- In Claude Code, MCP Apps UI resources (`ui://` URIs or `text/html;profile=mcp-app`) are "pages for a host application to render rather than content for Claude to read. They don't appear in the `@` suggestions or in the resource list tool's results". — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
- OpenAI Apps SDK: `window.openai.toolResponseMetadata` is described as "the canonical widget-only tool result metadata". It carries the result's `_meta`, which the widget sees but the model does not, while `structuredContent` is read by the model. This was gathered from search summaries of the [OpenAI Apps SDK reference](https://developers.openai.com/apps-sdk/reference), not a full page fetch. A [GitHub issue](https://github.com/openai/openai-apps-sdk-examples/issues/144) reports inconsistent forwarding of `content` vs `structuredContent`.

### Inferences
- **Into model context by default:** tool `content`, `structuredContent` (in most hosts), and embedded resources.
- **Host-dependent:** resources and `resource_link` targets. Claude Code fetches them into context when they are referenced.
- **Only reaches the UI or user:** URL-elicitation pages, MCP Apps `ui://` pages, and OpenAI `_meta`.
- **Generated by the model:** every tool argument.
- **No primitive** carries bulk data from server A to server B without the model as intermediary.
- `audience: ["user"]` is a hint. A server cannot rely on it to keep PII out of the model.
- `structuredContent` alone is not a privacy boundary. The spec tells servers to duplicate it into text, and hosts typically show it to the model.

### Gaps
- I did not fetch the MCP Apps extension spec (SEP-1865 lineage) or the tasks extension page directly, so their exact data-visibility rules are unverified.
- I did not verify whether 2025-11-25 "sampling with tools" survives in the deprecated Sampling feature.
- Claude.ai's (web/desktop) handling of `resource_link` and `audience` annotations is undocumented in what I found.

---

## 3. Practical limits: output caps, context windows, token cost of 100k e-mails, and LLM copy reliability

### Takeaway
100,000 bare e-mail addresses come to roughly **0.87–0.97 million tokens**, using an OpenAI tokenizer as a proxy. That is about 35–40× Claude Code's default 25k-token MCP output cap, nearly the whole of a 1M-token context window, and 7–8× Claude's 128k max output tokens per request. So an agent cannot read them in one tool result or write them in one tool call. Batching would take dozens of round trips.

Empirical work (Jan 2026) shows LLMs fail at verbatim transcription well before this scale: no model produced a perfect run at 300 items, and runs often silently dropped everything. Moving a 100k list by value through a model is both infeasible and unreliable.

### Cited Findings

**Client caps**
- Claude Code warns when "any MCP tool output exceeds 10,000 tokens". The "default maximum is 25,000 tokens", configurable via `MAX_MCP_OUTPUT_TOKENS`. "When a successful result with no image content exceeds the token limit, Claude Code saves it to a file and replaces it in the conversation with a message that names the file path… The file goes in the session's `tool-results` directory under `~/.claude/projects/`." — [Claude Code MCP docs, "MCP output limits and warnings"](https://code.claude.com/docs/en/mcp)
- Claude Code also "saves a successful result with no image content to a file once it's longer than 50,000 characters, whatever its token count." Servers can raise this per tool with `_meta["anthropic/maxResultSizeChars"]` "up to a hard ceiling of 500,000 characters". — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
- Claude Code fails HTTP/SSE responses over 16 MiB (after decompression). Error results over ~11,000 characters keep only the first and last 5,000 characters. — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
- MCP itself defines no response-size limit. Limits are per host. — I found no size limit in the [Tools](https://modelcontextprotocol.io/specification/latest/server/tools) or [Resources](https://modelcontextprotocol.io/specification/latest/server/resources) pages.
- ChatGPT connectors: a 2026 OpenAI community report quotes "Response output was truncated at a line boundary to fit the tool response budget". The reporter found no documented limit. — [OpenAI community thread](https://community.openai.com/t/tool-response-truncation-on-mcp-connector-responses-that-previously-worked/1383071)
- A third-party table lists Claude Desktop as truncating at ~25k tokens with no override. This is unverified against Anthropic docs. — [fast.io MCP token limits](https://fast.io/resources/mcp-token-limit/)

**Context windows**
- Current Claude models have a 1M-token context window: Opus 5.5, Opus 5, Opus 4.6–4.8, Sonnet 5.5, Sonnet 5, Sonnet 4.6, Haiku 5.5 and others. "A single request to any of them can generate up to 128k output tokens (`max_tokens`)." Other models, including Sonnet 4.5, have 200k. — [Claude context windows docs](https://platform.claude.com/docs/en/build-with-claude/context-windows)
- "Everything in the request counts toward the context window: the system prompt, every message… (including tool results…), and your tool definitions." "As token count grows, accuracy and recall degrade, a phenomenon known as *context rot*." — [Claude context windows docs](https://platform.claude.com/docs/en/build-with-claude/context-windows)

**Token estimate (own measurement, 2026-10-27)**
- Method: 100,000 synthetic addresses in `first.last@gmail.com` and similar styles, with Dutch and international names and common NL and global domains. Tokenized with `tiktoken` `o200k_base` (GPT-4o/GPT-5-family tokenizer) as a proxy:
  - newline-separated list: 2.33M chars, **869,076 tokens** (8.7 tokens/address)
  - JSON array: 2.63M chars, **969,077 tokens** (9.7 tokens/address)
  - JSON objects `{email, first_name}`: 6.40M chars, **2.21M tokens** (22.1 tokens/row)
- Derived figures:
  - The 50,000-char threshold holds about 2,100 addresses.
  - The 25k-token cap holds about 2,900.
  - The 500,000-char ceiling holds about 21,000.
  - 128k output tokens hold about 13,000–14,700 addresses per model turn.
- (Own computation; Claude's tokenizer was not measured, and real addresses with random strings or digits tokenize worse than these synthetic ones.)

**Verbatim copying reliability**
- *Verbatim Data Transcription Failures in LLM Code Generation* (Haque et al., arXiv 2601.03640, 7 Jan 2026) tested 11 local open-weight models (gpt-oss 20B/120B, llama3.3 70B, deepseek, qwen3-coder, mistral-large and others) on embedding N high-precision decimal constants unchanged:
  - Perfect runs at N=100: 44.09% (batch A) and 38.55% (batch B).
  - Perfect runs at N=300 and N=500: zero in either batch.
  - Mean match across models fell from 63.46% (N=100) to 15.65% (N=300) to 7.12% (N=500).
  - 45.19% of N=300 runs and 56.50% of N=500 runs contained none of the expected values ("derailment").
  - The best model (gpt-oss-120b) peaked at about 271/500.
  - The authors recommend treating LLM output as untrusted and verifying with "external data files, checksums, or assertions."
  - Caveats: no frontier closed models were tested, numeric constants are not e-mails, and the paper does not separate altered values from invented ones. — [arXiv 2601.03640 (HTML)](https://arxiv.org/html/2601.03640)
- An Oct 2026 paper on copy-constrained decoding reports that standard decoding "drifts mid-span" by substituting plausible but wrong tokens and sometimes overruns the end of the span. — [arXiv 2610.28393](https://arxiv.org/html/2610.28393) (search summary only, not fetched)
- AbsenceBench, as cited in a 2026 clinical-notes paper, reports that models are much worse at detecting omissions than insertions. LLM "judges" verify presence, not absence. — [arXiv 2608.31016](https://arxiv.org/html/2608.31016) (search summary only, not fetched)

**Code execution as the token workaround**
- Anthropic's own measurement: routing a document between two MCP tools through the model ("Every intermediate result must pass through the model") versus via code execution cut usage "from 150,000 tokens to 2,000 tokens—a time and cost saving of 98.7%". — [Anthropic Engineering, "Code execution with MCP", 4 Nov 2025](https://www.anthropic.com/engineering/code-execution-with-mcp)

### Inferences
- Reading 100k addresses alone would consume about 0.9M tokens of a 1M window. Writing them back as tool arguments needs at least 7–8 maximal output turns, and realistically dozens of batched tool calls under the 25k/50k-char result caps.
- Every batch is a fresh chance for silent omission, alteration or hallucination. Given the evidence above, an exact 100k-row transfer by value should be treated as practically impossible to guarantee without deterministic verification, such as count plus hash checks outside the model.
- In Claude Code, an oversized MCP result is persisted to a local file (`~/.claude/projects/.../tool-results/`). For a PII-returning tool, the data therefore also lands unencrypted on the operator's disk. I observed this mechanism during this research session with a large docs page.
- Meta Custom Audiences require SHA-256-hashed identifiers. Meta's guide states "You must hash data as SHA256" with schema `EMAIL_SHA256` ([Meta custom audiences guide](https://developers.facebook.com/docs/marketing-api/audiences/guides/custom-audiences), search snippet). An LLM can't reliably compute SHA-256 over 100k addresses in-context. A "Meta Ads MCP" upload would need either a server that hashes server-side, which still requires the plaintext in arguments, or code execution.

### Gaps
- I found no official documented MCP result limits for Claude.ai web or desktop connectors, ChatGPT apps/connectors, or Cursor.
- I didn't measure Claude-tokenizer counts for e-mail lists. The token counting API would need an API key.
- I found no benchmark of verbatim copying of e-mail lists by frontier models (Claude Opus 5.x, GPT-5.x) between tool calls.
- I couldn't confirm Meta's per-request batch limit for `/{audience_id}/users` from official docs.
- I didn't inspect the tools of the official Meta Ads connector visible in this environment (it requires authentication), so I can't say whether it even exposes customer-list upload.

---

## 4. Security: spec best practices, prompt injection and exfiltration, OWASP, GDPR

### Takeaway
The MCP Security Best Practices cover several classes of attack:
- confused deputy, which requires per-client consent at proxy servers;
- token passthrough, which is forbidden: servers "MUST NOT accept any tokens that were not explicitly issued for the MCP server";
- SSRF;
- state-handle hijacking, which replaced session hijacking in 2026-07-28: a handle "is a name, not a capability";
- local server compromise;
- scope minimization.

An agent that holds 100k personal records, reads any untrusted content, and has a write or egress tool such as an ads upload is Willison's "lethal trifecta". There is no reliable guardrail for it.

On GDPR, routing the data through the model adds a processing operation and a recipient (the model provider), plus retention surfaces: transcripts, client logs and persisted tool-result files. This cuts against data minimisation and data protection by design.

### Cited Findings

**MCP spec security**
- Confused deputy: MCP proxy servers using a static client ID with a third-party AS, plus dynamic client registration, plus consent cookies, can leak authorization codes. "MCP proxy servers **MUST** implement per-client consent and proper security controls". They MUST maintain a registry of approved `client_id`s per user, validate `redirect_uri` by exact match, and use single-use `state`. — [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices)
- Token passthrough: "an anti-pattern where an MCP server accepts tokens from an MCP client without validating that the tokens were properly issued *to the MCP server* and passes them through to the downstream API… explicitly forbidden in the authorization specification". Mitigation: "MCP servers **MUST NOT** accept any tokens that were not explicitly issued for the MCP server." The listed risks include that "a malicious actor in possession of a stolen token can use the server as a proxy for data exfiltration." — [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices)
- State handle hijacking (2026-07-28): "MCP servers **MUST NOT** treat possession of a state handle as authentication." Servers SHOULD use non-deterministic handles and "SHOULD bind handles server-side to the authenticated user… keying stored state as `<user_id>:<handle>`". The 2025-11-25 session-hijacking guidance is kept for older versions. — [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices). On authorization: "a handle is a name, not a capability. The server should validate the caller's authorization against the handle on every call." — [Tools, Stateful Tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- SSRF: malicious servers can point OAuth metadata URLs at `169.254.169.254` or internal IPs. Clients SHOULD enforce HTTPS, block private ranges and use egress proxies. — [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices)
- Scope minimization: avoid omnibus scopes, and use progressive step-up via `WWW-Authenticate` `scope=`. — [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices)
- URL-elicitation rules that bear on URL handoff. Servers "**MUST NOT** include sensitive information about the end-user, including credentials, personally identifiable information, etc., in the URL" and "**MUST NOT** provide a URL which is pre-authenticated to access a protected resource, as the URL could be used to impersonate the user by a malicious client." Clients "MUST NOT automatically pre-fetch the URL" and MUST open it so the "client or LLM" can't inspect the content. — [Elicitation, Safe URL Handling](https://modelcontextprotocol.io/specification/latest/client/elicitation)
- Tool spec: "For trust & safety and security, there **SHOULD** always be a human in the loop with the ability to deny tool invocations." Clients "MUST consider tool annotations to be untrusted unless they come from trusted servers." — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools)

**Prompt injection and exfiltration**
- The lethal trifecta (Simon Willison, 16 Jun 2025) is "Access to your private data", "Exposure to untrusted content", and "The ability to externally communicate in a way that could be used to steal your data". On MCP: "it encourages users to mix and match tools from different sources that can do different things." On guardrails: "we still don't know how to 100% reliably prevent this from happening… 95% is very much a failing grade." He cites the principle that once an agent ingests untrusted input it "must be constrained so that it is impossible for that input to trigger any consequential actions." — [Simon Willison, "The lethal trifecta for AI agents"](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- Invariant Labs (late May 2025) showed the official GitHub MCP server could be hijacked by a malicious public issue into leaking private-repo data via a PR, which they called a "toxic agent flow". It is not a server bug and has no CVE. The suggested mitigation is to separate public and private sessions. — [Invariant Labs](https://invariantlabs.ai/blog/mcp-github-vulnerability); [DevClass, 27 May 2025](https://www.devclass.com/ai-ml/2025/05/27/researchers-warn-of-prompt-injection-vulnerability-in-github-mcp-with-no-obvious-fix/1623458)

**OWASP**
- The OWASP MCP Top 10 is in "Phase 3, Beta Release and Pilot Testing", with labels still ":2025" and listed as v0.1 on the project page:
  - MCP01 Token Mismanagement & Secret Exposure
  - MCP02 Privilege Escalation via Scope Creep
  - MCP03 Tool Poisoning
  - MCP04 Software Supply Chain Attacks & Dependency Tampering
  - MCP05 Command Injection & Execution
  - MCP06 Prompt Injection via Contextual Payloads
  - MCP07 Insufficient Authentication & Authorization
  - MCP08 Lack of Audit and Telemetry
  - MCP09 Shadow MCP Servers
  - MCP10 Context Injection & Over-Sharing ("sensitive information from one task, user, or agent may be exposed to another")
  - — [OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/)
- The OWASP Top 10 for LLM Applications 2025 is relevant here for LLM01 Prompt Injection, LLM02 Sensitive Information Disclosure, LLM06 Excessive Agency, and LLM10 Unbounded Consumption. — [OWASP GenAI LLM Top 10](https://genai.owasp.org/llm-top-10/) (not re-fetched this session)

**Data retention and GDPR**
- Anthropic consumer terms (announced 28 Aug 2025, decision deadline 28 Sep 2025): if users allow training, "extending data retention to five years". Otherwise the "existing 30-day data retention period" applies. The changes "do not apply to services under our Commercial Terms… or API use". — [Anthropic, "Updates to our consumer terms"](https://www.anthropic.com/news/updates-to-our-consumer-terms)
- Claude Code: Team, Enterprise and API get 30-day retention, and zero data retention is available with appropriately configured API keys. — [Claude Code data usage](https://docs.anthropic.com/en/docs/claude-code/data-usage) (search summary)
- GDPR principles engaged: data minimisation, Art. 5(1)(c); data protection by design and by default, Art. 25; processor contracts, Art. 28; third-country transfers, Chapter V (Art. 44 ff.). — [GDPR text, EUR-Lex 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj) (not re-fetched this session)

### Inferences
- **Meta Ads MCP route.** The agent holds bulk PII from Padhoc, any web or e-mail content it read is untrusted, and the ads-upload tool is an egress channel. All three trifecta legs are present by construction. An injected instruction could redirect the list to another audience or account, or into a free-text field.
- **Padhoc's design** breaks the trifecta at the data leg: the agent only sees counts, distributions and masked examples. The egress leg goes to admin-configured destinations with human approval.
- **Presigned URLs are bearer credentials.** Handing one to the model would put a credential in model context, transcripts and logs. That is analogous to the spec's ban on pre-authenticated URLs in URL elicitation, and it fits Padhoc's "agents never get URLs" rule.
- **Snapshot IDs** should follow the spec's handle guidance: high-entropy, bound server-side to the tenant or principal, and authorized on every call. They should never be treated as a capability.
- **GDPR, by-value route.** A by-value transfer through an LLM adds:
  - the model provider as a recipient and processor (and possibly a third-country transfer);
  - provider-side retention: 30 days by default, 5 years on consumer plans with training opt-in;
  - client-side copies: transcripts and Claude Code's persisted `tool-results` files;
  - a purpose and minimisation problem, because the model has no need to see the addresses in order to move them.
- **GDPR, by-reference route.** The model processes only aggregates, which is easier to justify under Art. 5(1)(c) and Art. 25. This is a legal inference, not a ruling.

### Gaps
- I did not find an EDPB or national-DPA statement specifically on PII in MCP tool results or agent context. The EDPB Opinion 28/2024 on AI models is related but was not fetched.
- I didn't verify current Claude.ai consumer retention terms for late 2026 beyond the 2025 announcement.
- I didn't check whether OWASP has published a final (non-beta) MCP Top 10.

---

## 5. Pass-by-reference patterns, and which keep bulk data out of the model

### Takeaway
The patterns that keep bulk data out of the model all share one property: **the model carries a name, and a trusted system that already has authority dereferences it**.
- Server-minted handles or IDs (now first-class guidance in the 2026-07-28 spec) do this when the receiving system resolves them server-side.
- Presigned or tokenized URLs do it too, but they are bearer credentials that the model can see and leak.
- MCP `resource_link` does it only if the host chooses not to read the link into context.
- URL-mode elicitation keeps data out of client and LLM, but it covers human interactions only.
- "Code execution with MCP" (Anthropic, 4 Nov 2025) keeps intermediate data in a sandbox and can tokenize PII. The data still passes through the agent's runtime, though, and needs a hardened sandbox.
- A2A 1.0 artifacts can carry files by `url` instead of `raw` bytes.

MCP has no standard server-to-server handoff. Padhoc's flow is this pattern done end to end: an ID to the agent, human approval, and Padhoc's own worker pushing to an admin-configured destination, or the destination fetching a Brevo `fileUrl` itself.

### Cited Findings

**Handles and IDs**
- "Servers that need to maintain state across calls… should do so by returning an explicit handle from a creation tool and accepting that handle as an argument on subsequent calls." Handle design should cover authorization ("a handle is a name, not a capability"), opacity, lifetime stated in the tool description, and expiry errors. — [Tools, Stateful Tools (2026-07-28)](https://modelcontextprotocol.io/specification/latest/server/tools); [Changelog SEP-2567](https://modelcontextprotocol.io/specification/latest/changelog)

**Resource links**
- A tool returns a URI "that can be subscribed to or fetched by the client". These links are "not guaranteed to appear in the results of a `resources/list`". Resources are application-driven, and the host decides whether to include them. — [Tools](https://modelcontextprotocol.io/specification/latest/server/tools); [Resources](https://modelcontextprotocol.io/specification/latest/server/resources)
- In Claude Code, referenced resources are "automatically fetched and included as attachments". — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)

**URL-mode elicitation**
- "Data (other than the URL itself) is **not** exposed to the client". It "ensures that sensitive credentials never pass through the LLM context, MCP client or any intermediate MCP servers". The MCP server must be stateful and store third-party tokens bound to the user. — [Elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation)

**Code execution with MCP (Anthropic, 4 Nov 2025)**
- "intermediate results stay in the execution environment by default". "The MCP client intercepts the data and tokenizes PII before it reaches the model… The real email addresses, phone numbers, and names flow from Google Sheets to Salesforce, but never through the model." Caveat: "Running agent-generated code requires a secure execution environment" with sandboxing, resource limits and monitoring. — [Anthropic Engineering, "Code execution with MCP"](https://www.anthropic.com/engineering/code-execution-with-mcp)

**UI-only channels**
- MCP Apps `ui://` resources are for the host to render, "rather than content for Claude to read". — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
- OpenAI Apps SDK `_meta` goes to the widget only. — [OpenAI Apps SDK reference](https://developers.openai.com/apps-sdk/reference) (via search summaries)

**A2A Protocol (latest 1.0.0; A2A has joined the Agentic AI Foundation)**
- "A `Part` MUST contain exactly one of the following: `text`, `raw`, `url`, `data`". `raw` is inline (base64 in JSON), while `url` is "A URL pointing to the file's content". An Artifact is "An output (e.g., a document, image, structured data) generated by the agent as a result of a task, composed of `Parts`". "Results SHOULD BE returned using Artifacts associated with a Task."
- The spec's own example returns `https://storage.example.com/processed/task-bbb/output.png?token=xyz`, a tokenized URL, and gives no file-URL security guidance in the excerpt read. — [A2A specification](https://a2a-protocol.org/latest/specification/)

**Sampling**
- Deprecated in 2026-07-28. Servers that want LLM calls should "integrate directly with LLM provider APIs". — [Changelog](https://modelcontextprotocol.io/specification/latest/changelog)

### Inferences
Ranking for "keeps 100k rows out of the model":

1. **A server-side ID resolved by a trusted backend.** The model never sees rows or credentials. Safest when the ID is bound to a tenant and authorized per call. This is Padhoc's snapshot ID plus the worker push.
2. **A destination pulls from a URL that the backend gives it directly.** An example is Brevo's `fileUrl` import, when Padhoc's worker, not the agent, supplies the URL to Brevo. The rows and the URL both stay out of the model.
3. **Code execution or sandboxed scripts with PII tokenization.** Rows stay out of the context, but they sit in the agent's sandbox, and model-written code could exfiltrate them. Lethal-trifecta risk remains.
4. **A presigned URL or `resource_link` passed through the model to another server.** Rows stay out, but the bearer URL is in context and logs, and the host may still fetch and inline the content.
5. **By value** (tool result, then tool args). Infeasible at 100k and unreliable (section 3).

**MCP has no "server A → server B" handoff primitive.** The industry-standard by-reference artifact is A2A's `url` Part, which is agent-to-agent, not server-to-server, and has the same bearer-URL caveat. Any cross-system bulk transfer that keeps the model out has to be designed outside MCP, by direct integration or a shared store with server-side authorization. Padhoc's architecture fills exactly that gap.

### Gaps
- I didn't fetch Anthropic's "programmatic tool calling" API docs or Cloudflare's "Code Mode". Both are related code-execution approaches.
- I didn't check whether any 2026 SEP proposes a standard "blob/transfer" or signed-URL content type for MCP.
- I didn't verify the A2A 1.0 release date or its file-URL security section (sections 13+ not read).
