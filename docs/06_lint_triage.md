# 06 · Linter triage

Run: `.venv/Scripts/python tools/dbt_lint.py output/dbt_project` → **0 errors, 16 warnings, 13 info** (checked by `tests/test_sqlgen.py::test_linter_reports_no_errors`).

| Rule | Models | Why it is acceptable / what covers it |
|---|---|---|
| BP010 WARN (no primary-key test) | all 16 | The XML targets carry no key or NOT NULL metadata (every `TARGETFIELD` is `NOT A KEY`, `NULLABLE`). Inventing keys would be hard-coding (R3). Key/NOT NULL metadata that does exist (on the RAW sources) is turned into `unique`/`not_null` tests in `_sources.yml`. |
| BP013 INFO (large model) | customer_360, store_daily_kpis, order_financials, product_daily_performance, order_item_enriched, orders, stg_locations | Consequence of one model per target with shared CTEs repeated (design option A, approved). Intermediate models are the README improvement. |
| CNV001 INFO (UNSUPPORTED marker) | orders, order_financials (header + column) | `CUSTOMER_ORDER_NUMBER` is a cross-row counter (C17, P1, flagged as planned). The column is `NULL`. |
| CNV001 INFO | customer_360, store_daily_kpis (column only, no header flag) | The same unsupported column exists in a CTE these models share, but port lineage shows its value never reaches these targets, so there is no model-level flag. Expected. |

Also enforced at build time (not a linter rule): every model has `contract: {enforced: true}` with the XML target's column names and types, so a type or column mismatch fails `dbt build`.

Fixed rather than triaged:
- **INF002 on `date_diff`** (2 warnings, customer_360) was a linter false positive: the rule matched DuckDB's native `date_diff('millisecond', start, end)`. The rule now fires only when the first argument is not a string literal (Informatica order). Test: `tests/test_dbt_lint.py::test_inf002_date_diff_only_for_informatica_argument_order`.
