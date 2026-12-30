# Input schema

Two formats: JSON (recommended) and CSV. See
`examples/suppliers.synthetic.json` / `.csv` for a complete worked example
(synthetic data).

## JSON structure

```json
{
  "meta": {
    "product": "Memory-foam pillow (butterfly contour, 60x40x12cm)",
    "quantity": "500 pcs",
    "buyer_country": "France",
    "required_certifications": ["OEKO-TEX"],
    "product_keywords": ["枕", "家居", "pillow"],
    "synthetic": false
  },
  "suppliers": [ { "...": "one object per supplier, fields below" } ]
}
```

A bare JSON list of supplier objects also works (meta defaults to empty).
Set `"synthetic": true` for demo data — every output then carries a
synthetic-data banner.

## Supplier fields

Only `company_name` is required. Missing fields are not errors; they become
scored findings and open questions — which is the point of a verification
report. Unknown field names *are* errors (typo protection).

| Field | Type | Meaning |
|---|---|---|
| `company_name` | string, required | Display name used in reports |
| `license_name` | string | Business-licence name （营业执照名称） |
| `shop_name` | string | 1688 / Alibaba shop name |
| `payee_name` | string | Bank beneficiary name the supplier asks you to pay |
| `founded_year` | int | Year founded / registered |
| `registered_capital_cny` | number | Registered capital in CNY (paid-in is separate; note it in `notes` if known) |
| `business_scope` | string | Registered business scope （经营范围）, verbatim |
| `registration_status` | string | e.g. 存续 / 在业 / 注销 / active |
| `entity_type` | string | `factory` / `trader` / `unknown` — your evidence-based judgement |
| `claimed_type` | string | What the supplier claims to be |
| `quote_cny` | number | Unit quote at the target quantity |
| `moq` | int | Minimum order quantity |
| `sample_price_cny` | number | Sample price |
| `lead_time_days` | int | Production lead time |
| `certifications` | list of string | Certifications the supplier lists (copies still to be sighted) |
| `contact_email` | string | Public contact email |
| `contact_public` | string | Other public contact info (no private personal data) |
| `payment_terms` | string | Verbatim terms, e.g. `30% deposit, balance before shipment` |
| `platform_years` | number | Years on 1688/Alibaba |
| `platform_rating` | number | Platform rating |
| `sources` | list of string | Where this record came from |
| `verified_fields` | list of string | Field names you checked against a source; only these count as **confirmed facts** in the report |
| `notes` | string | Researcher notes, printed in the report |

## CSV

One supplier per row; header names are the field names above. List fields
(`certifications`, `sources`, `verified_fields`) are `;`-separated inside the
cell. Product/certification meta can be passed on the CLI:
`--product "..." --required-certifications "CE,LFGB"`.
