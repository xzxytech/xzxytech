# n8n Clothing Support Automation (Demo)

![Architecture](assets/architecture.svg)

A guard-railed customer-support automation for a clothing store: an importable
**n8n workflow** plus a **unit-tested Python reference implementation** of the
same routing rules, including a **mock Shopify order lookup** that releases an
order status only after the order number *and* the e-mail on the order match.

> **Honest scope:** this is a self-built demo with synthetic data. It is not
> client work, is not connected to a real Shopify store or channel, and
> contains no real store data or results. It exists to show how I design
> automations that know when *not* to answer.

The core idea: a support bot earns trust by escalating well, not by answering
everything. This demo auto-replies only when three things are all true — the
intent is recognised confidently, an approved knowledge-base answer exists,
and no escalation rule fires. Everything else becomes a human ticket with a
graded priority, the reason attached, and an honest acknowledgement sent to
the customer instead of silence.

![Demo run on synthetic samples](assets/demo-run.svg)

## Architecture

```mermaid
flowchart TD
    A[Channel webhook<br/>Instagram / webchat / helpdesk] --> B[Normalize payload<br/>+ idempotency key]
    B --> C{Classify intent<br/>+ guardrails}
    C -->|order status + number + e-mail| L[Shopify order lookup<br/>MOCK - synthetic orders]
    L -->|number + e-mail match| D[Send auto-reply<br/>channel API]
    L -->|mismatch: generic refusal| E[Create human handoff ticket<br/>urgent / high / normal / low]
    C -->|confident + approved answer| D
    C -->|complaint / human request<br/>low confidence / unknown| E
    D --> F[Audit log record<br/>intent · action · reason · priority]
    E --> F
    F --> G[Respond to webhook]
    H[Error workflow] -.->|any node failure| I[Alert ops]
    H -.-> J[Send customer fallback<br/>never silence]
```

The same decision logic lives in two places, on purpose:

| Layer | File | Role |
|---|---|---|
| n8n workflow | `workflow/clothing-support.workflow.json` | 10 nodes: webhook → normalize → classify → mock Shopify lookup branch → reply/handoff → audit log |
| Error workflow | `workflow/error-handler.workflow.json` | 4 nodes: alerts ops *and* composes a customer fallback on any failure |
| Python reference | `src/support_router.py` | The routing rules as testable code — the source of truth the workflow mirrors |
| Knowledge base | `data/knowledge_base.json` | Approved answers only; no entry, no auto-reply |
| Mock orders | `data/mock_orders.json` | Synthetic Shopify orders for the verified-lookup branch |
| Tests | `tests/` | 36 tests: routing, mock lookup, priority/fallback, workflow shape, Python/n8n parity, display assets |

## Guardrails (the point of the demo)

1. **Money and anger always escalate.** Refunds, chargebacks, damaged items,
   complaints and "talk to a human" go straight to a person. Escalation
   intents outrank every auto-reply intent, so "Does it run small? I want
   a refund" reaches a human instead of receiving a sizing answer.
2. **Order status needs identity, not just a number.** The mock Shopify
   lookup releases a status only when the order number *and* the e-mail on
   the order both match. A wrong e-mail and a non-existent order get the
   *same* generic refusal, so the bot never confirms whether an order
   exists — that would leak other customers' data. The bot never invents
   a delivery status.
3. **Confidence gate.** Below 0.70 confidence — including ambiguous messages
   that match two intents — the message goes to a human.
4. **Approved answers only.** Replies come from the knowledge base file a
   store owner can read and edit, not from free-form generation.
5. **Handoffs are triaged.** Every human ticket is graded
   `urgent / high / normal / low` from amount, VIP tier, damage and refund
   signals: a chargeback, or a damaged high-value/VIP order, is urgent; a
   plain refund is high; routine questions with no approved answer are low.
6. **The customer is never left silent.** Every handoff carries a
   customer-facing fallback acknowledgement matched to its priority, and
   the error workflow sends an honest "something went wrong on our side"
   message if the automation itself fails.
7. **Idempotent retries.** A deterministic key (channel + conversation +
   message id) makes webhook redeliveries safe: no duplicate replies.
8. **Auditable, privacy-aware logs.** Every decision records intent, action,
   reason and priority; e-mails and phone numbers are redacted before
   logging, and order details never enter the log.
9. **Fail loud, ship disabled.** A separate error workflow alerts ops; the
   send/handoff/fallback HTTP nodes ship **disabled** with placeholder
   URLs so importing the demo can never message a real customer by accident.

## Run the demo

No dependencies — Python 3.10+ standard library only.

```bash
python examples/run_demo.py
python -m unittest discover -s tests -v
```

Real output from the synthetic sample set (13 messages; middle rows omitted):

```text
[AUTO ] sizing            conf=1.00  Hi, does it run small? I'm between M and L.
         -> approved answer, confidence sufficient
[AUTO ] order_status      conf=1.00  Where is my order 84127? My email is maya@example.com and the tracking has not moved.
         -> order verified against mock Shopify lookup
[HUMAN] order_status      conf=1.00  Where is my order? It should have arrived by now.
         -> order number missing  [ticket priority: normal]
[HUMAN] complaint         conf=0.90  The hoodie arrived damaged and I want a refund right now.
         -> complaint always escalates  [ticket priority: high]
...
[AUTO ] order_status      conf=1.00  Order status for 90210 please, email leo@example.com
         -> order verified against mock Shopify lookup
[HUMAN] order_status      conf=1.00  Where is my order 84127? My email is someone.else@example.com
         -> order verification failed; refusing to disclose status  [ticket priority: normal]
[HUMAN] complaint         conf=0.90  Order 55501 arrived damaged with a torn seam. I want a refund.
         -> complaint always escalates  [ticket priority: urgent]

{ "total": 13, "auto_reply": 7, "human_handoff": 6, "auto_reply_rate": 0.538 }
```

Note the order rows: the *same* order is answered when the e-mail matches
the order, and refused — without leaking the status — when it does not.
That distinction, plus the urgent/high/normal grading, is what the tests
pin down in both Python and the n8n nodes.

Display images are generated locally from the same synthetic data:
`python examples/make_demo_assets.py` (needs Pillow; the demo itself does
not).

## Import into n8n

1. In n8n: **Workflows → Import from File** → `workflow/clothing-support.workflow.json`,
   then repeat for `workflow/error-handler.workflow.json`.
2. Set the error-handler as the main workflow's **Error Workflow**
   (workflow settings).
3. Replace the disabled HTTP nodes' placeholder URLs and credentials
   (channel API for replies/fallback, helpdesk API for tickets), verify
   your webhook provider's signature, then enable them.
4. Replace the **Shopify Order Lookup (MOCK)** Code node with a real
   Shopify Admin API call (query the order, compare the e-mail) — keep the
   number+e-mail match rule and the generic refusal.
5. Swap the audit-log Set node for Google Sheets / Postgres / your log store.
6. Send a test payload:

```bash
curl -X POST https://your-n8n.example/webhook/clothing-support \
  -H 'Content-Type: application/json' \
  -d '{"channel":"webchat","conversation_id":"c-1","message_id":"m-1",
       "text":"Where is my order 84127? My email is maya@example.com"}'
```

## How this would be adapted for a real store

- Replace keyword rules with the store's real top intents, mined from its
  own ticket history — and keep the escalation rules unchanged.
- Wire the mock lookup node to the Shopify/WooCommerce order API; only a
  verified number+e-mail match unlocks that answer.
- Add the store's sizing chart, returns policy and shipping table to the
  knowledge base; review every auto-reply template with the owner first.
- Tune the priority thresholds (demo: high-value = $100+, VIP tier from
  the channel payload) to the store's own ticket mix.
- Start in shadow mode (log decisions, send nothing), compare against human
  handling for a week, then enable auto-reply intent by intent.

## Limitations

- Keyword classification is deliberately simple and auditable; a production
  version could swap in an LLM classifier *behind the same guardrails*.
- The Shopify lookup is a **mock** with three synthetic orders — the
  verification rule is real, the data and API call are not.
- Single-turn only: no conversation memory, and no human-takeover
  pause/resume loop yet. Those are the next steps, in that order.
- Sample answers are illustrative clothing-store copy, not a real policy.
- No live channel/helpdesk integration is included — those nodes are
  disabled placeholders by design.

## License

MIT — see `LICENSE`.
