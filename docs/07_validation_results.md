# 07 · Validation results

**37/37 checks as expected.** Re-run with:

```
python -m converter FLOWLINE_DEMO_JAFFLESHOP.xml --out output/dbt_project
python tools/build_with_data.py output/dbt_project reference/jaffle_shop_new/seeds/jaffle-data <work dir>
python scripts/validate.py <work dir>/warehouse.duckdb <built reference .duckdb>
```
or `JAFFLE_REF_DB=<built reference .duckdb> pytest tests/test_e2e.py`. The reference is built from a **copy** of `reference/jaffle_shop_new` (Step 2); `reference/` is never modified.

Kinds: **=** same values as the reference · **≈** the reference value after the transformation the XML prescribes (swap, extra `/100`, rounding to the target scale) · **Δ** expected difference · **inv** invariant (ENRICHED targets have no reference model).

| Target | Check | Kind | Value | Expected | OK |
|---|---|---|---|---|---|
| STG_CUSTOMERS | all columns | = | 0 | 0 | ✅ |
| STG_ORDER_ITEMS | all columns | = | 0 | 0 | ✅ |
| STG_ORDERS | ids, ordered_at_day | = | 0 | 0 | ✅ |
| STG_ORDERS | SUBTOTAL/TAX_PAID/ORDER_TOTAL hold cents (swap F1) | ≈ | 0 | 0 | ✅ |
| STG_ORDERS | *_CENTS hold dollars, rounded to the column scale (F1, F6) | ≈ | 0 | 0 | ✅ |
| STG_ORDERS | rows where TAX_PAID_CENTS lost its decimals (F6) | Δ | 61296 | (info) | ✅ |
| STG_PRODUCTS | id, name, type, description | = | 0 | 0 | ✅ |
| STG_PRODUCTS | PRODUCT_PRICE = cents, PRODUCT_PRICE_CENTS = dollars (swap F1); flags 1/0 | ≈ | 0 | 0 | ✅ |
| STG_SUPPLIES | id, product, name, cost (multiset; supply_id is not unique) | = | 0 | 0 | ✅ |
| STG_SUPPLIES | SUPPLY_COST_CENTS = cost * 100 | ≈ | 0 | 0 | ✅ |
| STG_SUPPLIES | IS_PERISHABLE = 1 rows (reference has perishable supplies) | Δ | 0 | 0 | ✅ |
| STG_LOCATIONS | id, name, tax rate, opened date | = | 0 | 0 | ✅ |
| STG_LOCATIONS | REGION values other than AMER (all rates < 0.09) | Δ | 0 | 0 | ✅ |
| PRODUCTS | same as STG_PRODUCTS | ≈ | 0 | 0 | ✅ |
| SUPPLIES | same as STG_SUPPLIES | ≈ | 0 | 0 | ✅ |
| ORDER_ITEMS | rows | = | 0 | 0 | ✅ |
| ORDER_ITEMS | ids, day, name, price*100, supply cost, flags | ≈ | 0 | 0 | ✅ |
| ORDERS | rows missing vs reference (item-less orders, F2) | Δ | 483 | 483 | ✅ |
| ORDERS | missing orders that DO have items (must be none) | = | 0 | 0 | ✅ |
| ORDERS | ids, day, item flags on common orders | = | 0 | 0 | ✅ |
| ORDERS | SUBTOTAL/TAX_PAID/ORDER_TOTAL = STG *_CENTS (dollars) / 100 again, rounded to 2 dp (F1, F6) | ≈ | 0 | 0 | ✅ |
| ORDERS | ORDER_ITEMS_SUBTOTAL = cents, ORDER_COST = dollars | ≈ | 0 | 0 | ✅ |
| ORDERS | CUSTOMER_ORDER_NUMBER non-NULL rows (cross-row counter flagged, C17) | Δ | 0 | 0 | ✅ |
| CUSTOMERS | ids, name, order count, first/last date, type | = | 0 | 0 | ✅ |
| CUSTOMERS | LIFETIME_SPEND etc. in cents (sums of the STG cents columns) | ≈ | 0 | 0 | ✅ |
| ORDER_ITEM_ENRICHED | rows = reference order_items | inv | 0 | 0 | ✅ |
| ORDER_ITEM_ENRICHED | item revenue per order = reference price * 100 | inv | 0 | 0 | ✅ |
| PRODUCT_DAILY_PERFORMANCE | revenue per product per day = reference | inv | 0 | 0 | ✅ |
| PRODUCT_DAILY_PERFORMANCE | MARGIN_PCT column holds the perishable flag (swap F1): non-0/1 values | Δ | 0 | 0 | ✅ |
| ORDER_FINANCIALS | same order ids as ORDERS | inv | 0 | 0 | ✅ |
| ORDER_FINANCIALS | orders not in band HIGH (cents compared with 50, F1) | Δ | 0 | 0 | ✅ |
| CUSTOMER_360 | rows = reference customers | inv | 0 | 0 | ✅ |
| CUSTOMER_360 | order count and first/last day = ORDER_FINANCIALS per customer | inv | 0 | 0 | ✅ |
| CUSTOMER_360 | LIFETIME_SPEND column = Σ tax (3-way rotation F1) | inv | 0 | 0 | ✅ |
| CUSTOMER_360 | RECENCY_DAYS = days from last order to run_date 2025-12-31 | inv | 0 | 0 | ✅ |
| STORE_DAILY_KPIS | orders per location per day = ORDER_FINANCIALS | inv | 0 | 0 | ✅ |
| STORE_DAILY_KPIS | UNIQUE_CUSTOMERS non-zero (always 0: previous-row compare, F3) | Δ | 0 | 0 | ✅ |

## Summary per target

| Target | Status | Explanation |
|---|---|---|
| STG_CUSTOMERS, STG_ORDER_ITEMS | ✅ identical | |
| STG_ORDERS | ✅ faithful to XML | ids and day identical. Money columns swapped (F1): `SUBTOTAL` etc. hold cents, `*_CENTS` hold dollars rounded to `number(15,0)`; `TAX_PAID_CENTS` loses its decimals in **61,296 of 61,948** rows (F6) |
| STG_PRODUCTS, PRODUCTS | ✅ faithful | price columns swapped (F1); booleans become 1/0 |
| STG_SUPPLIES, SUPPLIES | ✅ faithful | `IS_PERISHABLE` is 0 everywhere: the XML compares the text with 'Y'/'1', the data says 'True'/'False' (XML/data mismatch, not a converter bug) |
| STG_LOCATIONS | ✅ faithful | `REGION` is AMER for every store (all tax rates < 0.09); the APAC/EMEA Router + Union paths are covered by the fixture in `tests/test_sqlgen.py` |
| ORDER_ITEMS | ✅ faithful | 90,900 rows = reference; prices in cents (F1) |
| ORDERS | ✅ faithful, Δ explained | 61,465 vs 61,948 rows: the Master Outer join keeps the item aggregate side, so the **483 orders without items are dropped** (F2), and only those. Money = STG dollars / 100 again (double conversion). `CUSTOMER_ORDER_NUMBER` is NULL (flagged, C17) |
| CUSTOMERS | ✅ faithful | counts and dates identical; spend columns in cents (they sum the swapped STG columns) |
| ORDER_ITEM_ENRICHED, PRODUCT_DAILY_PERFORMANCE | ✅ invariants hold | row count and revenue per order / per product-day agree with the reference; `MARGIN_PCT` holds the perishable flag (swap) |
| ORDER_FINANCIALS | ✅ invariants hold | same orders as ORDERS; every order is HIGH (the band compares cents with 50) |
| CUSTOMER_360 | ✅ invariants hold | counts/dates agree with ORDER_FINANCIALS; the 3-way rotation is confirmed (`LIFETIME_SPEND` column = Σ tax); `RECENCY_DAYS` agrees with `run_date` 2025-12-31 |
| STORE_DAILY_KPIS | ✅ invariants hold | order counts per location-day agree; `UNIQUE_CUSTOMERS` = 0 (previous-row comparison, F3) |

**No converter bugs found by this step.** One expectation was wrong and corrected after seeing the output: ORDERS.`ORDER_TOTAL` = 7.42 / 100 is rounded to 0.07 by the `number(12,2)` target, which the first version of the check forgot.

## Limits of this validation (handoff to Step 8)
- The "≈" expectations encode my reading of the XML. They prove the converter does what I believe the XML says, not that PowerCenter would produce exactly this (e.g. double → decimal rounding mode, A11).
- Paths the data never reaches (Router APAC/EMEA/DEFAULT, STANDARD band, NULL keys, unsold products, customers without orders) are only covered by the hand-written fixtures.
- `CUSTOMER_ORDER_NUMBER` is not validated (flagged).
- ENRICHED targets are checked by invariants only; columns such as margins, shares and RFM scores are not compared with anything independent.
