# n8n Clothing Support Automation (Demo)

A guard-railed customer-support automation for a clothing store: an importable
**n8n workflow** plus a **unit-tested Python reference implementation** of the
same routing rules. The one deliberate difference: the workflow withholds
order-status answers until a real order-API lookup node is wired in.

> **Honest scope:** this is a self-built demo with synthetic data. It is not
> client work and contains no real store data or results. It exists to show
> how I design automations that know when *not* to answer.

The core idea: a support bot earns trust by escalating well, not by answering
everything. This demo auto-replies only when three things are all true — the
intent is recognised confidently, an approved knowledge-base answer exists,
and no escalation rule fires. Everything else becomes a human ticket with the
reason attached.

## Architecture

```mermaid
flowchart TD
    A[Channel webhook<br/>Instagram / webchat / helpdesk] --> B[Normalize payload<br/>+ idempotency key]
    B --> C{Classify intent<br/>+ guardrails}
    C -->|confident + approved answer| D[Send auto-reply<br/>channel API]
    C -->|complaint / human request<br/>low confidence / unknown<br/>unverified order| E[Create human handoff ticket<br/>complaints = high priority]
    D --> F[Audit log record<br/>intent · action · reason]
    E --> F
    F --> G[Respond to webhook]
    H[Error workflow] -.->|any node failure| I[Alert ops]
```

The same decision logic lives in two places, on purpose:

| Layer | File | Role |
|---|---|---|
| n8n workflow | `workflow/clothing-support.workflow.json` | The deployable automation: webhook → classify → gate → reply/handoff → audit log |
| Error workflow | `workflow/error-handler.workflow.json` | Alerts ops on any failure instead of failing silently |
| Python reference | `src/support_router.py` | The routing rules as testable code — the source of truth the workflow mirrors |
| Knowledge base | `data/knowledge_base.json` | Approved answers only; no entry, no auto-reply |
| Tests | `tests/` | 19 tests: routing rules plus Python/n8n workflow parity |

## Guardrails (the point of the demo)

1. **Money and anger always escalate.** Refunds, chargebacks, damaged items,
   complaints and "talk to a human" go straight to a person. Escalation
   intents outrank every auto-reply intent, so "Does it run small? I want
   a refund" reaches a human instead of receiving a sizing answer.
2. **No order data, no order answer.** Order-status questions need an order
   number *and* a verified order-API lookup. The bot never invents a
   delivery status.
3. **Confidence gate.** Below 0.70 confidence — including ambiguous messages
   that match two intents — the message goes to a human.
4. **Approved answers only.** Replies come from the knowledge base file a
   store owner can read and edit, not from free-form generation.
5. **Idempotent retries.** A deterministic key (channel + conversation +
   message id) makes webhook redeliveries safe: no duplicate replies.
6. **Auditable, privacy-aware logs.** Every decision records intent, action
   and reason; e-mails and phone numbers are redacted before logging.
7. **Fail loud.** A separate error workflow alerts ops; the send/handoff
   HTTP nodes ship **disabled** with placeholder URLs so importing the demo
   can never message a real customer by accident.

## Run the demo

No dependencies — Python 3.10+ standard library only.

```bash
python examples/run_demo.py
python -m unittest discover -s tests -v
```

Abridged real output from the synthetic sample set (reason lines omitted):

```text
[AUTO ] sizing            conf=1.00  Hi, does it run small? I'm between M and L.
[AUTO ] order_status      conf=1.00  Where is my order 84127? The tracking has not moved.
[HUMAN] order_status      conf=1.00  Where is my order? It should have arrived by now.
         -> order number missing
[HUMAN] complaint         conf=0.90  The hoodie arrived damaged and I want a refund right now.
         -> complaint always escalates
[AUTO ] returns_exchange  conf=0.90  Can I exchange this for a different colour, and how do I send it back?
[AUTO ] shipping          conf=1.00  How long does delivery take and what is the shipping cost?
[HUMAN] human_request     conf=1.00  I want to talk to a human please, not a bot.
[AUTO ] product_info      conf=0.80  What material is the overshirt made of?
[HUMAN] unknown           conf=0.00  Do you have a store in Berlin?
         -> intent not recognised
[AUTO ] sizing            conf=0.90  我的尺码应该选哪个？平时穿 L。

{ "total": 10, "auto_reply": 6, "human_handoff": 4, "auto_reply_rate": 0.6 }
```

Note the second and third rows: the *same* question is auto-answered only
when the order number is present and the lookup is verified — otherwise a
human gets it. That distinction is what the tests pin down.

## Import into n8n

1. In n8n: **Workflows → Import from File** → `workflow/clothing-support.workflow.json`,
   then repeat for `workflow/error-handler.workflow.json`.
2. Set the error-handler as the main workflow's **Error Workflow**
   (workflow settings).
3. Replace the two disabled HTTP nodes' placeholder URLs and credentials
   (channel API for replies, helpdesk API for tickets), verify your webhook
   provider's signature, then enable them.
4. Swap the audit-log Set node for Google Sheets / Postgres / your log store.
5. Send a test payload:

```bash
curl -X POST https://your-n8n.example/webhook/clothing-support \
  -H 'Content-Type: application/json' \
  -d '{"channel":"webchat","conversation_id":"c-1","message_id":"m-1",
       "text":"Does it run small?"}'
```

## How this would be adapted for a real store

- Replace keyword rules with the store's real top intents, mined from its
  own ticket history — and keep the escalation rules unchanged.
- Wire the order-status branch to Shopify/WooCommerce order APIs; only a
  successful lookup unlocks that answer.
- Add the store's sizing chart, returns policy and shipping table to the
  knowledge base; review every auto-reply template with the owner first.
- Start in shadow mode (log decisions, send nothing), compare against human
  handling for a week, then enable auto-reply intent by intent.

## Limitations

- Keyword classification is deliberately simple and auditable; a production
  version could swap in an LLM classifier *behind the same guardrails*.
- Sample answers are illustrative clothing-store copy, not a real policy.
- No live channel/helpdesk integration is included — those nodes are
  disabled placeholders by design.

## License

MIT — see `LICENSE`.
