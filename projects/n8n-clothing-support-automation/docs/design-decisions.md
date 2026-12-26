# Design decisions

Why the demo is built the way it is — the trade-offs a reviewer should check.

## Rules in code, not only in workflow nodes

n8n Code nodes are hard to unit-test. The routing rules therefore also exist
as `src/support_router.py` with 19 tests, including a parity test that
runs the workflow's classify node against the Python reference on the
same messages. When a rule changes, the test suite says exactly which
behaviours moved. In a client project this is what prevents "we tweaked the
bot and it started answering refund requests".

## Escalation is a feature

Most support-automation demos optimise the auto-reply rate. This one
optimises the opposite: every auto-reply must be defensible. Complaints,
refund demands and human requests escalate at any confidence and outrank
every auto-reply intent -- "Does it run small? I want a refund" must reach
a person, not receive a sizing answer -- because a wrong automated answer
there costs more than a slow human one. The 60% auto-reply
rate on the synthetic set is a consequence, not a target.

## Order status is gated twice

An order question needs (1) an order number in the message and (2) a
verified lookup against the store's order API. The demo models the second
gate with `order_lookup_verified`; the n8n workflow omits the order-status
answer entirely until that API node exists. Inventing a plausible delivery
status is the fastest way to destroy trust in automation.

## Ambiguity lowers confidence

A message matching two intents strongly ("exchange this — what size should I
get?") scores lower than a clean single-intent message. Ambiguity is exactly
when a human should look, so the classifier prices it in instead of picking
a winner silently.

## Disabled-by-default side effects

The reply and ticket HTTP nodes ship disabled with `example.invalid` URLs.
Importing a demo workflow should never be able to message a real customer or
create real tickets. Enabling them is a deliberate, reviewed step.

## PII redaction before logging

Audit logs keep intent, action and reason — enough to improve the rules —
while e-mail addresses and phone numbers are masked. Support inboxes contain
personal data; automation logs should not become a second copy of it.
