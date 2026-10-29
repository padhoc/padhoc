# 0009 — Agents carry deliveries; rows never enter the model

**Status:** accepted · **Date:** 2026-10-29 · **Amends:** [0002](0002-approval-in-padhoc.md)
(the approval binds to the rendition that leaves, not only to the snapshot)

## Context

Padhoc exists so that agents can move data: to another agent, or into the systems they work
with (an e-mail platform, a CRM, an ad account), through a platform the customer hosts and
trusts. Until now the agent stopped at "request delivery" and Padhoc's worker did the transfer
with a hand-written adapter per destination. That has two problems.

- Adapters that batch and push rows per platform turn Padhoc into reverse ETL: every platform's
  API, versions and rate limits become Padhoc's maintenance (Meta ships a Marketing API
  version a year, Google moved Customer Match to the Data Manager API in 2026, Klaviyo
  versions its API by revision date). Syncing is not what Padhoc is for.
- The platforms agents need accept data in different ways (checked October 2026):

  | Platform | Fetches a file itself | Takes rows by API | Its own MCP server |
  | --- | --- | --- | --- |
  | Brevo | yes, `fileUrl` on contact import | yes | accepts `fileUrl` |
  | Google Customer Match | yes, Data Manager pulls from S3, Cloud Storage, HTTPS, BigQuery and others | yes, Data Manager API | read-only |
  | Klaviyo | through its SFTP import, or a warehouse import | JSON, 10,000 profiles per job | rows inline |
  | ActiveCampaign | no | JSON, 250 contacts per request | rows inline |
  | Meta Custom Audiences | no | SHA-256 hashes, 10,000 per request | hashes inline |
  | LinkedIn, TikTok | a CSV uploaded by API | yes | none / unverified |

  Platform MCP servers take rows as tool arguments, so an agent that used them for the
  transfer would put every row in its context. MCP has no channel between servers: what one
  server returns passes through the model before another server receives it.

The maintainer decided on 2026-10-29 that agents must be able to complete deliveries
themselves, by MCP, API or browser; that a human still approves every delivery not covered by
an auto-approval rule; and that rows may pass through an agent's sandbox but never through a
model.

## Decision

1. **Rows never enter a model's context.** Tool results stay counts, distributions, masked
   examples and identifiers. This replaces "agents never get rows, URLs or credentials".
2. **Renditions before approval.** `deliver_snapshot` renders the sealed snapshot into the
   destination's format with a declared, versioned recipe: columns selected and renamed, keys
   normalized, hashed where the platform asks (SHA-256 for ad platforms), file format and part
   size. The rendition is sealed as a child of the snapshot, with its own fingerprint and the
   recipe's hash in the manifest. The approval binds to the rendition's fingerprint, so a
   person approves the bytes that leave. Recipes belong to destinations; an agent cannot pick
   one.
3. **Three transports, set per destination.**
   - *Padhoc hands over a reference.* The platform fetches the file itself (Brevo's
     `fileUrl`; a feed that Google Data Manager pulls on a schedule), or Padhoc drops the file
     where the platform reads (S3, SFTP). Padhoc does no per-platform batching.
   - *The agent carries it.* After approval, `get_delivery` returns a delivery grant: an opaque
     id bound to one rendition and one destination, single use, valid for minutes. The Padhoc
     SDK in the agent's sandbox redeems it, checks hashes and signature against the approved
     fingerprint and gives the agent's code the file; the code calls the platform's API and the
     agent reports the platform's answer with `confirm_delivery`. The model sees the grant id
     and counts.
   - *Browser use*, only for one-time setup in a platform's interface and as a fallback where
     an advertiser has no API access. The file goes from disk to the page's upload control,
     not through the model.
4. **Destinations are an allowlist of targets.** A destination names a platform, an account,
   a transport and a recipe; an admin activates it. An agent may propose one with
   `propose_destination`; it does nothing until an admin activates it. For agent-carried
   transports the platform credentials live in the agent's runtime, not in Padhoc; for
   Padhoc-run transports they stay encrypted in Padhoc.
5. **Agent tokens carry delivery rights.** Besides sources and purposes, a token is scoped to
   destinations, to whether it may redeem grants, and to a row cap per delivery.
6. **Platform knowledge ships as skills, not workers.** One skill per platform (Meta, Klaviyo,
   ActiveCampaign, Google, LinkedIn, TikTok) with the API steps, batch sizes, error codes and
   what to report back.
7. **Every channel has a canary test.** A snapshot seeded with fake addresses is delivered by a
   real agent to a test account; the test fails if any fake address appears in the model's
   transcript.
8. **Humans approve**, as in 0002. Auto-approval stays an explicit per-destination,
   per-purpose rule with a row cap.

## Consequences

- The rules in `AGENTS.md` change: "rows never enter a model" replaces "no rows, URLs or
  credentials"; destinations become an allowlist agents may propose to; Padhoc does not sync.
- The threat model gains a trust boundary Padhoc cannot police: the agent's sandbox. Once a
  grant is redeemed, Padhoc does not see where the bytes go. Mitigations: approval first,
  single use, minutes of validity, hashed renditions for ad platforms, every redemption logged
  and compared with `confirm_delivery`, and documented advice to limit sandbox network egress
  to the platform's API.
- Agent-carried delivery needs a runtime with code execution and network access (Claude Code,
  the Agent SDK, hosted agents with a sandbox). Chat-only agents keep the reference transports.
- The MCP surface grows (grants in `get_delivery`, `confirm_delivery`, `propose_destination`);
  `api/tests/snapshots/mcp_tools.json` changes on purpose. The SDKs gain grant redemption.
- The Brevo adapter stays: it hands over a URL. The Resend adapter, which pushes contacts one
  by one, moves to an agent-carried transport once grants exist.
- A feed needs a stable address per destination that serves the latest approved rendition. The
  address resolves to immutable objects, so nothing in storage is overwritten.
- Rollout: renditions; grants, redemption and `confirm_delivery`; Meta as the first
  agent-carried channel against a test ad account, with its skill and canary test; Klaviyo and
  ActiveCampaign; the Google feed; browser playbooks for setup. Real use of ad platforms waits
  until the data owner collects a separate consent for advertising platforms; a marketing
  e-mail opt-in does not cover it.
