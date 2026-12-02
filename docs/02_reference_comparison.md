# 02 · Reference comparison and validation strategy

## Decision (agreed with the user)
- **Input data = the newer Jaffle Shop seeds** (`dbt-labs/jaffle-shop`, `seeds/jaffle-data/raw_*.csv`), cloned read-only into `reference/jaffle_shop_new/` (commit `5beb145`). The XML's RAW sources (`RAW_CUSTOMERS, RAW_ORDERS, RAW_ITEMS, RAW_PRODUCTS, RAW_STORES, RAW_SUPPLIES`) match these files **by table name and by column name** (case-insensitive). No renaming is needed.
- **`reference/jaffle_shop_duckdb` (classic)** is the *example of the target shape*: a DuckDB dbt project with CSV seeds, staging views, mart tables, and schema tests. The generated project should look like that: seeds → sources → `stg_*` → marts, plus tests, and `dbt seed && dbt build` passing.
- **`reference/jaffle_shop_new`** is the *data and logic counterpart*. Its `stg_*` and marts (`customers`, `orders`, `order_items`, `products`, `supplies`, `locations`) are what STAGING and CORE were modelled on. It is the comparison target for Step 7.
- Both references were run **only from copies in the scratchpad**. The folders under `reference/` were not modified (`git status` is clean).

## 1. Is the reference correct? (verified independently, not just through its own tests)

### Classic `jaffle_shop_duckdb`
`dbt build` passes **28/28** (3 seeds, 3 staging views, 2 marts, 20 tests). Independent recomputation from the seeds:

| Check | Result |
|---|---|
| Seed rows: customers / orders / payments | 100 / 99 / 113 |
| Duplicate ids, orphan orders or payments, orders without payments | 0 / 0 / 0 |
| `orders.amount` = Σ payments / 100; the per-method columns add up to `amount` | 0 mismatches / 0 mismatches |
| `customers` first/last order, number of orders, lifetime value vs. recomputation | 0 mismatches |
| Customers without orders | 38. Their metrics are **NULL, not 0** (left join, no coalesce). This is a design choice, not a bug |
| Docs vs code | ❌ `schema.yml` documents `total_order_amount`, but the model outputs `customer_lifetime_value`. A real upstream documentation bug, found by our linter (`BP011`) |

**Verdict:** the data and model logic are correct. There is one documentation bug.

### Newer `jaffle-shop` (data source and logic counterpart)
It needs `dbt seed` **before** `dbt build`: the models read the raw data through `source()`, so dbt doesn't order them after the seeds. In the copy, `require-dbt-version` was relaxed to `>=1.10` and a DuckDB profile was added. After that, the build passes **43 + 6 seeds, 0 errors** (27 data tests and 3 unit tests included).

| Check | Result |
|---|---|
| Seed rows: customers / orders / items / products / stores / supplies | 935 / 61,948 / 90,900 / 10 / 6 / 65 |
| Duplicate ids; orphans (orders→customer/store, items→order/product, supplies→product) | 0; 0 |
| NULLs in `raw_orders` (customer, store, ordered_at, money) | 0 |
| `subtotal + tax_paid = order_total` | holds for every row |
| `subtotal` = Σ item prices | holds, except **483 orders that have no items** (order_total = 0) |
| `stg_orders.order_total` = cents / 100; `orders` item counts; `customers` lifetime counts and spend; `order_items` supply cost | 0 mismatches each |
| Supplies key | `id` is **not unique** (29 ids across 65 rows); `(id, sku)` is unique. The reference adds a surrogate key `supply_uuid` |
| `orders.customer_order_number` = `row_number() over (partition by customer_id order by ordered_at)`. `ordered_at` is truncated to the day, so ties are possible | 0 same-day ties in this data, so it's deterministic here (but fragile) |

**Verdict:** the data and models are correct. Two design weaknesses are worth knowing: `customer_order_number` can tie, and `supply_id` is not a key.

## 2. Data facts that decide which XML traps (F1–F7) are visible

| Fact (newer data) | Effect on the converted output |
|---|---|
| **483 orders with no items** | F2: CORE `JNR_ORDERS_ITEMS_AGG` (master = orders, detail = item aggregate) **drops them**. Expected `ORDERS` = **61,465** rows vs the reference's 61,948. Same in ENRICHED ORDER_FINANCIALS |
| 0 customers without orders | F2 in CUSTOMERS (customers without orders dropped) is **not visible**. 935 = 935 |
| 4 of 6 stores have no orders | ENRICHED `JNR_ADD_LOCATIONS` (detail = locations) creates 4 rows with NULL item fields. `JNR_ADD_SUPPLIES` (detail = supply aggregates) then drops them, because their NULL product matches nothing. Net 0 extra rows |
| Every product has supplies and every product sold | The F2 "unsold supplied product" rows don't appear. `ORDER_ITEMS` = 90,900 = the reference |
| `perishable` is **boolean** (`true`/`false`) | `IS_PERISHABLE = IIF(PERISHABLE='Y' OR PERISHABLE='1',1,0)` on the XML's `varchar2` column (the text `'True'`/`'False'`) gives **0 for every row**. The reference has true values. Expected difference, caused by the XML's own logic |
| Tax rates 0.04–0.08 | `REGION` = `'AMER'` for every store. The APAC/EMEA Router groups are **empty**, so the real data doesn't exercise them; synthetic fixtures are needed |
| No NULL `order_total`; all orders with items have total ≥ 50 cents | F4: the DEFAULT group is never hit, and the **STANDARD band is empty**. Everything is `HIGH`, because the band compares *cents* with 50 (F1). Fixtures needed |
| ordered_at 2024-09 to 2025-08 | F5: the 2-digit year round trip is safe for this data |
| All product prices are whole dollars (e.g. 1100 cents) | F6: rounding into `number(15,0)` doesn't change `PRODUCT_PRICE_CENTS`. Subtotals are whole dollars too, so `STG_ORDERS.SUBTOTAL_CENTS` is unaffected. It **does** change `STG_ORDERS.TAX_PAID_CENTS`, which holds tax in dollars with cents (e.g. 0.42 → 0). |

## 3. Target-by-target mapping and validation approach

Legend: **=** compare directly · **≈f(ref)** compare to a documented transformation of the reference value (swaps, units) · **Δ expected** a known, explained difference · **fixture** check against hand-written expected rows on small synthetic input.

| XML target | Reference model | Match | Validation approach (P0 first) |
|---|---|---|---|
| STG_CUSTOMERS | stg_customers | **match** | = on all columns |
| STG_ORDER_ITEMS | stg_order_items | **match** | = on all columns |
| STG_ORDERS | stg_orders | **partial** | ids and `ORDERED_AT_DAY` = (`ordered_at`, both day-truncated). Money: F1 swap. `SUBTOTAL`=`subtotal_cents`, `TAX_PAID`=`tax_paid_cents`, `ORDER_TOTAL`=`order_total_cents`, `SUBTOTAL_CENTS`≈`round(subtotal)` (number 15,0), `TAX_PAID_CENTS`≈`round(tax_paid)`, `ORDER_TOTAL_CENTS`=`order_total` (number 12,2) |
| STG_PRODUCTS | stg_products | **partial** | = on id, name, type, description. `PRODUCT_PRICE`≈`product_price*100` (swap). `PRODUCT_PRICE_CENTS`≈`round(product_price)`. `IS_FOOD_ITEM`/`IS_DRINK_ITEM` ≈ boolean→1/0 |
| STG_SUPPLIES | stg_supplies | **partial** | = on supply_id, product_id, name; `SUPPLY_COST`=`supply_cost`; `SUPPLY_COST_CENTS`≈`supply_cost*100`; `IS_PERISHABLE` **Δ expected** (always 0). Row count 65 = 65 (the inner join drops nothing). No `supply_uuid` |
| STG_LOCATIONS | stg_locations | **partial** | = on id, name, tax_rate, opened_date; `REGION` has no counterpart → **fixture** (the Router + Union branches) |
| PRODUCTS | products | **partial** | the same mapping as STG_PRODUCTS (a pass-through of STG) |
| SUPPLIES | supplies | **partial** | the same mapping as STG_SUPPLIES |
| ORDER_ITEMS | order_items | **partial** | rows 90,900 = 90,900. `PRODUCT_PRICE`≈`product_price*100`; `SUPPLY_COST_PER_PRODUCT`=`supply_cost`; `ORDERED_AT_DAY`=`ordered_at`; flags ≈ 1/0. **Fixture** for F2 (an item whose product has no supply is dropped; an unsold supplied product is added) |
| ORDERS | orders | **partial** | rows **61,465 vs 61,948: Δ expected** (483 item-less orders dropped, F2). On the common orders: `SUBTOTAL`≈`round(subtotal)/100`, `TAX_PAID`≈`round(tax_paid)/100`, `ORDER_TOTAL`≈`order_total/100` (F1 + the extra `/100`); `ORDER_ITEMS_SUBTOTAL`≈`order_items_subtotal*100`; `ORDER_COST`≈`order_cost` (decimal(10,0) risk, F6); `HAS_FOOD_ITEMS`≈`is_food_order`; `CUSTOMER_ORDER_NUMBER` **Δ expected** (F3: a global running count vs per customer). F3 is checked against a **fixture** |
| CUSTOMERS | customers (newer) and customers (classic, shape only) | **partial** | rows 935 = 935. `LIFETIME_ORDERS`=`count_lifetime_orders`; `FIRST/LAST_ORDER_DATE`=`first/last_ordered_at`; `LIFETIME_SPEND`≈`lifetime_spend*100` (cents, F1); `CUSTOMER_TYPE`=`customer_type`. **Fixture** for customers without orders (dropped, F2) |
| ORDER_ITEM_ENRICHED | – | **no counterpart** | invariants vs reference `order_items`: row count, Σ revenue/COGS per order, plus a **fixture** for the MO chain (F2) and 'Unknown' defaults |
| PRODUCT_DAILY_PERFORMANCE | – | **no counterpart** | invariant: Σ revenue per product per day = Σ reference `order_items.product_price*100`; swap check (F1: `MARGIN_PCT` holds the perishable flag, 0) |
| ORDER_FINANCIALS | – | **no counterpart** | invariant: rows = ORDERS rows; band all `HIGH`; a **fixture** for the STANDARD/DEFAULT paths and F3 |
| CUSTOMER_360 | – | **no counterpart** | invariants vs reference `customers` (counts, first/last date); a 3-way swap check; RFM on a **fixture** with a fixed `run_date` |
| STORE_DAILY_KPIS | – | **no counterpart** | invariant: Σ orders per location per day vs reference `orders`; `UNIQUE_CUSTOMERS` = 0 (F3, faithful), explained |

Classic Jaffle Shop: it has no table at the same grain with the same data. It is used for **project shape** (seeds → staging → marts, schema tests, DuckDB profile) and as a **conceptual check**: classic `customers` keeps customers without orders (left join from customers), while XML CORE CUSTOMERS drops them (Master Outer with customers as master). That's a documented semantic difference.

## 4. Implications for the design (Step 3)
1. **Loading the raw data:** the generated project includes the newer CSVs as **seeds in schema `raw`**, named `raw_*` like the reference. `sources.yml` points at them. Run `dbt seed` before `dbt build`, as the reference does.
   - **Column types come from the XML `SOURCEFIELD` definitions** (e.g. `PERISHABLE varchar2` → VARCHAR, money `number` → numeric). These are emitted generically into the seed `column_types`. Then the converted logic sees the same types PowerCenter would have; this is what makes `IS_PERISHABLE` behave as it does in the XML.
2. **Comparing with the reference:** Step 7 builds the newer reference from a scratchpad (or ignored `work/`) copy, attaches both DuckDB files, and runs the comparisons above with `EXCEPT` in both directions on the "=" columns and on the documented transformations for "≈".
3. **Fixtures are mandatory for:** Router branches (REGION, value band), Union, NULL paths, the Master Outer edge rows, and the F3 running counter. The real data doesn't exercise them.

## 5. Priority changes
None to the capability priorities. Validation **adds** synthetic fixtures as a P0 item for the Router/Union/Master-Outer paths, because the real data never reaches those branches.

## Handoff to Step 3
- Generated project shape = classic reference (seeds → `stg_*` views → mart tables + tests), with data from the newer seeds.
- Seed column types come from the XML source definitions.
- Expected differences are listed in §3. Step 7 checks them; it doesn't "fix" them.
