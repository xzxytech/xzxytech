# Design decisions

Why the demo is built the way it is — the trade-offs a reviewer should check.

## Rules in code, not only in workflow nodes

n8n Code nodes are hard to unit-test. The routing rules therefore also exist
as `src/support_router.py` with 36 tests, including a parity test that
runs the workflow's classify + mock-lookup nodes against the Python
reference on the same messages. When a rule changes, the test suite says
exactly which behaviours moved. In a client project this is what prevents
"we tweaked the bot and it started answering refund requests".

## Escalation is a feature

Most support-automation demos optimise the auto-reply rate. This one
optimises the opposite: every auto-reply must be defensible. Complaints,
refund demands and human requests escalate at any confidence and outrank
every auto-reply intent -- "Does it run small? I want a refund" must reach
a person, not receive a sizing answer -- because a wrong automated answer
there costs more than a slow human one. The 7-of-13 auto-reply rate on the
synthetic set is a consequence, not a target.

## Order status is gated by identity

An order question needs (1) an order number, (2) the e-mail on the order,
and (3) a successful lookup. The demo ships a mock Shopify lookup
(`data/mock_orders.json`, three synthetic orders) so the branch is visible
and testable end to end; production replaces that one node with the
Shopify Admin API and keeps the rule. A wrong e-mail and a non-existent
order return the identical generic refusal -- confirming "that order
exists but the e-mail is wrong" would leak other customers' data, and
inventing a plausible delivery status is the fastest way to destroy trust
in automation.

## Handoffs are triaged, customers are answered

Escalating everything to one undifferentiated queue just moves the
bottleneck. Tickets are graded urgent/high/normal/low from chargeback,
damage, refund, order-value ($100+ in the demo) and VIP signals, so a
damaged VIP order jumps ahead of a sizing question with no approved
answer. And escalation is not silence: every handoff carries a
customer-facing acknowledgement matched to its priority, and the error
workflow sends an honest failure message if the automation itself breaks.
A customer who hears "a teammate will reply shortly" waits; a customer
who hears nothing opens a second ticket.

## Ambiguity lowers confidence

A message matching two intents strongly ("exchange this — what size should I
get?") scores lower than a clean single-intent message. Ambiguity is exactly
when a human should look, so the classifier prices it in instead of picking
a winner silently.

## Disabled-by-default side effects

The reply, ticket and fallback HTTP nodes ship disabled with
`example.invalid` URLs. Importing a demo workflow should never be able to
message a real customer or create real tickets. Enabling them is a
deliberate, reviewed step.

## PII redaction before logging

Audit logs keep intent, action, reason and priority — enough to improve
the rules — while e-mail addresses and phone numbers are masked and order
details never enter the log. Support inboxes contain personal data;
automation logs should not become a second copy of it.
