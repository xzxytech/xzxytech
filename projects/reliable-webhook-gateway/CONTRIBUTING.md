# Contributing

Thanks for looking. This project stays deliberately small: standard
library only, single process, every reliability claim covered by a test.

## Run the checks
```bash
python3 -m unittest discover -s tests -v   # 40 tests, no installs needed
python3 examples/demo.py                   # end-to-end synthetic demo
```

## Ground rules
- No new third-party dependencies without a very good reason — zero-dep
  is a feature.
- Behaviour changes need a test that fails without the change.
- Never log payloads or secrets; never weaken signature verification,
  dedup, or the admin-key default.
- Keep the honest-scope docs accurate: if a change alters a guarantee,
  update `docs/design-decisions.md` in the same PR.

Good first issues: Postgres store backend, per-route rate limits,
`Retry-After` HTTP-date parsing, webhook secret rotation, a small
read-only status page.
