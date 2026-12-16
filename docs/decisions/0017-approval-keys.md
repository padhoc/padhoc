# 0017 — A connected app may pass on its people's approvals

**Status:** accepted · **Date:** 2026-12-16 · **Amends:** [0002](0002-approval-in-padhoc.md)
(where a person decides), [0013](0013-structured-questions-and-lists.md) (which tokens read exact
numbers)

## Context

Since 0002 a person approves a delivery in Padhoc's console. That works for the people who run
Padhoc. It fails for people who work in another product, where an agent prepares the list and
where they already approve mailings, posts and changes. For one file they leave that product,
sign in to a console they may not know by name, and come back to tell the agent.

Two things made it worse. An agent could only say "a person has to approve this", because tokens
never read a URL, so nobody got a link. And nothing said that a decision had been made: channels
heard of a request, a delivery and a failure, not of an approval or a rejection.

The maintainer decided on 2026-12-16 that a connected app may pass decisions on, and that Padhoc
trusts the app's key for it, the way a payment provider trusts the secret key of a shop's server.
People who approve in the app need no account in Padhoc.

## Decision

1. **A fourth kind of token: the approval key** (`ph_approval_…`). It lists, reads, approves and
   rejects approval requests, and does nothing else. Every other route of a workspace refuses it,
   the MCP tools included, and new routes do so by default.
2. **Asking and deciding stay apart.** An agent token asks and cannot decide; an approval key
   decides and cannot ask, question, seal or carry. The right is not added to admin tokens: those
   work on the MCP tools, so an agent holding one would approve its own deliveries. For the same
   reason only a logged-in owner or admin creates an approval key, never a token.
3. **The app says who decided.** A decision names the person (`decided_by`: the app's own id and
   a name). Padhoc records it as the app's word: the audit log's actor is the key, and the person
   stands beside it with the app that named them.
4. **The decision repeats the fingerprint the person was shown.** A request that changed in
   between is refused, so an approval lands on the file that was on the screen.
5. **An admin limits the key** to destinations, sources, purposes and a number of rows. Requests
   outside the first three do not exist for it. A larger file it still reads and may reject, and
   `review_url` leads to Padhoc, where a logged-in person approves it.
6. **It reads exact numbers,** as the console does, because a person decides on them. The app
   shows them to that person and keeps them out of its agent's context, where numbers stay
   protected.
7. **A decision in an app is a person's decision.** `max_change` (0010) measures against it, and a
   child that only removes rows inherits it.
8. **Without such an app there is a link.** A delivery that waits carries `review_url`, the one URL
   a token reads. It opens the request behind the login and approves nothing by itself (0002). A
   sign-in link asked for from that page returns to it.
9. **Channels hear of the decision** (`approval_decided`), without saying who decided.

## Not chosen

- **An approve button through MCP elicitation, or a confirmation in the chat.** The client answers
  for the person, and some clients can be set to answer by themselves. Padhoc would take a
  program's word for a person's. The link works everywhere and ends at a login.
- **Every approver confirms once to Padhoc who they are.** Firmer, since Padhoc would know the
  person. It needs an account per approver in a product some of them do not know they use.

## Consequences

- Whoever holds the key can approve within its limits, in anyone's name. A compromised app server
  is therefore a new way to approve a delivery. It still cannot choose the data, the destination or
  the format, and cannot get the file with this key. Limits, revocation and the audit log contain it.
- The key belongs on a server. An agent on someone's own machine can read what is stored there, so
  local agents get the link and no key.
- An agent that drives a browser in which a person is signed in to Padhoc could press Approve
  there. That was so before this decision and is not solved by it; a passkey per decision would be.
- Two places can decide on one request. The decision locks the request; the second one is told it
  was decided already.
