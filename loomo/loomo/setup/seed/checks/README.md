# Seed static checks

Three offline checkers. No site, no DB, no `bench` — they read the seed's own source and the
DocType JSONs in `apps/erp` / `apps/frappe`. Run them from `loomo/seed/`:

```bash
cd apps/loomo/loomo/seed
python3 checks/verify_fieldnames.py *.py     # expect: TOTAL PROBLEMS: 0
python3 checks/verify_selects.py   *.py      # expect: 0 illegal values
python3 checks/verify_csv_data.py            # expect: TOTAL CSV DATA PROBLEMS: 0
```

## Why these exist

`safe_create()` swallows every failure into one line of the run summary. That is the right
behaviour for a seeder — one bad record must not abort 700 good ones — but it means a whole
class of mistake shows up only as "the demo data looks a bit thin":

- **An unknown field name raises nothing and inserts nothing.** The child table on Master
  Production Schedule is `items`; the seed said `mps_items`, so every row was dropped in
  silence. Service Level Agreement was worse: `support_and_resolution` is a table of
  **Service Day** (working hours), not of priorities, so all the response/resolution rows
  went nowhere. A single sweep found **53 such fields across 18 modules**.
- **A legal field with an illegal Select value** fails the same quiet way —
  `stop_reason: "Scheduled Maintenance"` is not one of Downtime Entry's options.
- **A CSV referencing data that does not exist** produces a skip whose message blames the
  consumer, not the CSV.

`verify_fieldnames.py` resolves child tables through the parent field's `options`, so it
checks a nested row against whatever child doctype that field actually points at — which is
the only way to catch the two bugs above.

## What they cannot tell you

Most of the expensive failures in this seeder were **controller logic**, and no schema can
express them:

| Not checkable statically | Example |
|---|---|
| Values a controller rejects | `Supplier Scorecard Criteria.validate_formula()` safe_evals the formula with only `max`/`min` in scope |
| Ordering requirements | `Period Closing Voucher` needs the previous year closed first |
| Fields a controller recomputes | `Asset.set_purchase_doc_row_item()` overwrites `purchase_amount` from `net_purchase_amount` |
| Framework defaults | an empty Select takes its **first option**, which silently made every "Transfer" Bank Transaction Rule a "Single Account" one |
| Cross-app behaviour | `asset_maintenance.assign_tasks()` maps a User *name* to its *email* and then links a ToDo by name |

So: green checks mean "nothing is misspelled", not "the seed works". The run summary
(`Failed / Skipped` plus its detail lines) is still the real test.

## A note on `read_only`

`verify_selects.py` reports `read_only=1` fields as **REVIEW**, not as errors. In Frappe
`read_only` is a client-form property — a server-side dict assignment still persists. It only
becomes a bug when the controller recomputes the field. Treating read_only as "write is
ignored" would be a false claim.

## Deliberately not checked here

`unique` constraints and `autoname`. Both matter (`Dunning Type.dunning_type` is unique
site-wide despite `company` being mandatory, and `Bank Guarantee` autonames from a series
while its `bank_guarantee_number` is unique, so a name-based `exists()` guard does not
protect it) — but catching them needs the live table, not the schema. They are covered by
the run summary instead.
