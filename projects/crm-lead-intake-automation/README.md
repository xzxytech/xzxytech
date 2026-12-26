# CRM Lead Intake Automation (n8n + Python reference)

> **Honest label: self-built demo, synthetic data.** This project was built to
> demonstrate the workflow end to end. The CRM is a **mock** shaped like
> GoHighLevel contact/opportunity payloads — it is **not** connected to a real
> GoHighLevel account, no real leads were processed, and no message was ever
> sent. All names, companies, and numbers in the sample data are invented.

Form and ad leads usually land in an inbox or spreadsheet, get copied into
the CRM by hand hours later, and duplicates pile up. This automation takes
each lead the moment it arrives, cleans and validates it, merges duplicates
instead of creating new records, scores and tiers it with an explainable
rubric, writes a CRM-ready contact + opportunity, fires an instant alert for
hot/warm leads, and logs every rejection with a reason.

## Flow

```mermaid
flowchart LR
    A[Form / ad lead<br/>webhook POST] --> B[Validate & normalize<br/>email, consent, honeypot]
    B -->|invalid / spam / no consent| X[Failure log<br/>masked email + reason]
    B -->|valid| C[Dedupe keys<br/>email +tag/case, phone last-10]
    C --> D[Deterministic score 0-100<br/>hot ≥70 · warm 40-69 · cold &lt;40]
    D --> E{Already in CRM?}
    E -->|yes| F[Update & merge<br/>never blank fields, keep best score]
    E -->|no| G[Create contact + opportunity<br/>mock GoHighLevel shape]
    F --> H{Hot or warm?}
    G --> H
    H -->|yes| I[Instant alert<br/>dry-run in demo]
    H -->|no| J[CRM nurture stage only]
```

## What's in here

| Path | Purpose |
| --- | --- |
| `lead_intake.py` | Reference implementation (Python standard library only, zero paid dependencies) |
| `demo.py` | Runs the synthetic sample end to end, prints decisions/CRM/alerts/failures |
| `data/sample_leads.json` | Synthetic leads covering hot, warm, cold, duplicate-by-email, duplicate-by-phone, invalid, spam, no-consent |
| `workflows/crm-lead-intake.n8n.json` | Importable n8n workflow mirroring the same rules |
| `tests/test_lead_intake.py` | 17 unit tests, including Python ↔ n8n rule parity |
| `docs/client-qa.md` | Honest answers to common client questions |
| `docs/learning-notes.md` | Public projects whose structure informed this design |

## Scoring rubric (deterministic, tunable)

Phone reachable +15 · business email +15 (free email +5) · company named +10 ·
budget ≥$5,000 +20 / ≥$1,000 +12 / stated +5 · urgent timeline +15 / this
month +10 · detailed message +10 / message present +5 · referral +10 / paid
ads +8 / website form +5 / other +2 · consent +5. Capped at 100.
**Hot ≥ 70, warm 40–69, cold < 40.** Every point carries a reason string
stored on the contact, so the team can see why a lead is hot. No AI black box.

Dedupe: normalized email (lowercase, `+tag` stripped, Gmail dots removed)
**or** last-10-digit phone. A duplicate updates the existing record — fields
are never blanked, the higher score wins, source history and touch count are
kept. Invalid email, disposable domain, honeypot (bot) field, or missing
consent → rejected to the failure log, never written to the CRM.

## Run the demo

```bash
python3 demo.py
python3 -m unittest discover -s tests -v
```

No installs, no API keys, no network. Real output from `python3 demo.py`:

```text
Pre-existing mock CRM records: 1 (maria@brightdental.example, score=77, tier=hot)

== Decisions ==
- j***@carterroofing.example   created_new                                   score=98 tier=hot
- p***@gmail.com               created_new                                   score=57 tier=warm
- t***@yahoo.com               created_new                                   score=18 tier=cold
- m***@brightdental.example    updated_existing_duplicate_matched_on_email   score=90 tier=hot
- o***@carterroofing.example   updated_existing_duplicate_matched_on_phone   score=90 tier=hot
- ***                          rejected                                      errors=invalid_email
- b***@spammy.example          rejected                                      errors=honeypot_filled_spam
- n***@ninaretail.example      rejected                                      errors=missing_consent

== Mock CRM records (GoHighLevel-shaped, not sent anywhere) ==
- mock_contact_62c29c90d4 maria@brightdental.example tier=hot score=90 stage=mock_stage_hot_new value=$4000 touches=2 sources=['website_form', 'facebook_ads']
- mock_contact_d94b323b18 james@carterroofing.example tier=hot score=98 stage=mock_stage_hot_new value=$6000 touches=2 sources=['google_ads', 'website_form']
- mock_contact_93a9c79802 priya.nair@gmail.com tier=warm score=57 stage=mock_stage_warm_new value=$1200 touches=1 sources=['website_form']
- mock_contact_d43c051362 tom.becker@yahoo.com tier=cold score=18 stage=mock_stage_cold_nurture value=$0 touches=1 sources=['facebook_ads']

== Instant alerts (dry-run, would_send=false) ==
- [HOT] James Carter (Carter Roofing Co) score=98 source=google_ads action=created_new
- [WARM] Priya Nair (no company) score=57 source=website_form action=created_new
- [HOT] Maria Lopez (Bright Dental Studio) score=90 source=facebook_ads action=updated_existing_duplicate_matched_on_email
- [HOT] J. Carter (Carter Roofing Co) score=98 source=website_form action=updated_existing_duplicate_matched_on_phone

== Failure log (rejected, logged, never written to CRM) ==
- *** source=google_ads errors=invalid_email
- b***@spammy.example source=website_form errors=honeypot_filled_spam
- n***@ninaretail.example source=referral errors=missing_consent

== Summary ==
{
  "received": 8,
  "created_new": 3,
  "updated_duplicates": 2,
  "rejected_logged": 3,
  "crm_records_total": 4,
  "alerts_dry_run": 4,
  "alerts_actually_sent": 0
}
```

Tests: `Ran 17 tests ... OK` (validation, dedupe keys, scoring bands,
merge-never-blanks, dry-run alerts, mock payload shape, n8n parity).

## n8n workflow

Import `workflows/crm-lead-intake.n8n.json` (Workflows → Import from File).
Chain: Webhook → Validate & Normalize → IF Valid → Dedupe Keys & Score →
Build CRM Payload → **CRM Write (disabled, placeholder URL)** → IF Hot/Warm →
**Instant Alert (disabled, placeholder URL)** → Respond; invalid leads branch
to the Failure Log node. The workflow ships **inactive**, and both sending
nodes are **disabled** with `example.invalid` placeholder URLs, so importing
it cannot send anything by accident.

The Python and n8n versions share one `RULES` constant set (thresholds,
weights, budget bands). A unit test parses the workflow JSON and asserts the
embedded rules equal the Python ones, so the two cannot silently drift.

## Going live on a real GoHighLevel account (not done in this demo)

1. Add a CRM lookup step (search contacts by email, then phone) before the
   write node; update if found, create if not — same dedupe keys as here.
2. Replace mock pipeline/stage IDs and custom-field names with the client's.
3. Point the disabled HTTP nodes at the real endpoints with the client's own
   credentials stored in n8n (never hardcoded), choose the alert channel.
4. Run a test batch in a test sub-account, verify dedupe/scoring/stages,
   then enable.

## Limitations

- Mock CRM only; no real GoHighLevel API call has been made or tested.
- Dedupe is exact-key (email/phone), not fuzzy name/company matching.
- Scoring is rule-based by design; weights should be tuned to what actually
  closes for the business. No enrichment provider is included.
- Consent handling is a hard gate, not legal advice; the business remains
  responsible for its lawful basis to contact leads.
