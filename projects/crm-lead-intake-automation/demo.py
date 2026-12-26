"""Run the synthetic demo: python3 demo.py  (no network, nothing is sent)."""
import json
from pathlib import Path

from lead_intake import build_crm_payload, normalize_lead, process_leads, score_lead

ROOT = Path(__file__).parent


def main() -> None:
    data = json.loads((ROOT / "data" / "sample_leads.json").read_text(encoding="utf-8"))
    existing_lead = normalize_lead(data["existing_lead"])
    score, tier, reasons = score_lead(existing_lead)
    existing = [build_crm_payload(existing_lead, score, tier, reasons)]
    existing[0]["touch_count"] = 1
    existing[0]["source_history"] = [existing_lead["source"]]
    print(f"Pre-existing mock CRM records: {len(existing)} "
          f"({existing[0]['contact']['email']}, score={score}, tier={tier})")

    result = process_leads(data["leads"], existing)
    print("\n== Decisions ==")
    for d in result["decisions"]:
        extra = f"errors={','.join(d['errors'])}" if d.get("errors") else f"score={d['score']} tier={d['tier']}"
        print(f"- {d['email_masked']:<28} {d['action']:<45} {extra}")
    print("\n== Mock CRM records (GoHighLevel-shaped, not sent anywhere) ==")
    for r in result["crm_records"]:
        c, o = r["contact"], r["opportunity"]
        print(f"- {c['id']} {c['email']} tier={c['customFields']['lead_tier']} "
              f"score={c['customFields']['lead_score']} stage={o['pipelineStageId']} "
              f"value=${o['monetaryValue']:.0f} touches={r['touch_count']} sources={r['source_history']}")
    print("\n== Instant alerts (dry-run, would_send=false) ==")
    for a in result["alerts"]:
        print(f"- {a['text']}")
    print("\n== Failure log (rejected, logged, never written to CRM) ==")
    for f in result["failure_log"]:
        print(f"- {f['email_masked']} source={f['source']} errors={','.join(f['errors'])}")
    print("\n== Summary ==")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
