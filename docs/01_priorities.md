# 01 · Capabilities, priorities and cut line

Principle (from `ASSIGNMENT.md`): **correct or visibly flagged, never approximated.** Fewer targets converted correctly beats all targets converted approximately. The converter must be **generic**: every behaviour below is driven by XML properties, not by table names.

## A. Capability list

Importance is about how many targets break without the capability. Risk is the chance that a naive translation *looks* right but is wrong.

| # | Capability | Used by (targets / occurrences) | Importance | Risk of silent error | Effort | Priority |
|---|---|---|---|---|---|---|
| C1 | Parse XML (cp1252, DTD) → model of sources, targets, transformations, ports, connectors, instances | all 16 | everything | low | M | **P0** |
| C2 | **Connector-driven port lineage** (rename at each hop, map by connector not by name, incl. swaps F1) | all 16; swaps in 4 targets | everything | **very high** (name matching "fixes" the swaps silently) | M | **P0** |
| C3 | DAG per mapping + topological order; the same STG table read by several SQ instances → one relation | all 16 | everything | low | S | **P0** |
| C4 | Cross-mapping lineage: STG targets of STAGING = sources of CORE/ENRICHED → `ref()`; RAW → `source()` | 10 mart targets | high | medium (hard-coded tables) | S | **P0** |
| C5 | Source Qualifier → `select <connected ports> from …` (no overrides present) | 28 | everything | low | S | **P0** |
| C6 | Expression language: tokenizer and parser for literals, port refs, `IIF`, `ISNULL`, comparisons, `AND/OR/NOT`, `+ - * /`, nesting, CRLF in expressions | 136 expressions | everything | medium | M | **P0** |
| C7 | Variable ports **within a row**: evaluate in port order and inline earlier variables into later ones (also turns `v_PREV_X = X` followed by `v_PREV_X = X` comparisons into `X = X`, see F3) | 10 Expressions (9 ENRICHED, 1 CORE: `EXP_CUSTOMER_ORDER_NUM`) | ORDERS + the 5 ENRICHED targets | high (the wrong order changes results) | M | **P0**: cheap and generic, and a prerequisite for C17 and all of P1 |
| C8 | Joiner **Normal** → `INNER JOIN` | 6 | 9 targets | low | S | **P0** |
| C9 | Joiner **Master Outer** → `detail LEFT JOIN master`, sides read from the `/MASTER` port flags, output ports taken from the side that owns them | 10 | 8 targets | **very high** (F2: the obvious fact-LEFT-JOIN-dim is wrong) | S | **P0** |
| C10 | Aggregator with group-by: `SUM/COUNT/COUNT(*)/MIN/MAX`, aggregates over expressions (`SUM(IIF(...))`) | 9 | 8 targets | medium (`COUNT(*)` vs `COUNT(col)`) | M | **P0** |
| C11 | Sorter → no SQL. Only its ordering is kept, as metadata for C17 | 15 | – | medium (if C17 needs the order) | S | **P0** |
| C12 | Filter → `WHERE` | 1 | 1 target | low | S | **P0** |
| C13 | Router → one CTE per **connected** group with `WHERE cond`; rows can go to several groups; unconnected DEFAULT = dropped | 2 | 3+ targets | medium (F4 NULL rows) | S | **P0** |
| C14 | Union → `UNION ALL`, input-group ports mapped to output ports via the `OUTPUTGROUP` names | 2 | 4 targets | medium (port order) | S | **P0** |
| C15 | Date functions `TRUNC(date)`, `TO_CHAR`/`TO_DATE` with mask conversion (`DD-MM-YY`) | 3 | STG_ORDERS, STG_LOCATIONS → **all marts** (ORDERED_AT_DAY) | high (format masks, century) | M | **P0** |
| C16 | String functions `UPPER/LTRIM/RTRIM` | 1 | STG_PRODUCTS → 4 marts | low | S | **P0** |
| C17 | Variable port carrying a value **across rows** (self-reference, F3): recognise the counter recurrence `v = IIF(cond, v + n, k)` and emit a window function over the upstream Sorter's order (keys, case sensitivity, null ordering). Any other cross-row pattern → UNSUPPORTED | 1 pattern × 2 (CORE and ENRICHED `EXP_CUSTOMER_ORDER_NUM`) | 1 column each in ORDERS and ORDER_FINANCIALS | **very high** (order-dependent; the obvious "intended" translation, `row_number() over (partition by customer)`, is **not** what the XML does) | L | **P1** |
| C18 | `DATE_DIFF(d1,d2,'DD')` (argument order reversed) + `$$RUN_DATE` → dbt `var` with the XML default | 2 | CUSTOMER_360 | high (sign) | S | **P1** |
| C19 | Cast each target column to its target datatype (Oracle `number(p,s)`/`varchar2`/`date` → DuckDB) | 16 targets | all values | high (F6: `number(15,0)` rounding) | S | **P1** |
| C20 | dbt `schema.yml`: descriptions + tests derived from the XML. Note: the **targets have no key or nullability metadata** (only RAW sources do), so the PK tests derive from group-by and join keys, or are skipped | 16 | docs/tests | low | S | **P1** |
| C21 | Port **precision/scale mid-pipeline** (`decimal(10,0)` on money sums, F6) | 2 ports | 2 targets | medium | M | **P2**. With high precision OFF it is assumed not to be enforced. Documented as a risk, not implemented |
| C22 | Output-port **default values** / `ERROR()` row rejection (F7) | most ports | – | low (only on calculation errors) | L | **P2**. Not reproducible in a single select; documented |
| C23 | Aggregator **without** group-by / last-row ports | 0 in this XML | – | – | M | **P2**. Not present: the converter raises UNSUPPORTED if it sees one |
| C24 | Lookup, Update Strategy, Sequence, Normalizer, SQL overrides, mapplets, Sorter Distinct, Router DEFAULT connected | 0 in this XML | – | – | – | **P2**. Not present: UNSUPPORTED marker + warning |
| C25 | Session/workflow semantics: insert-only append (Truncate = NO), load order, pre/post SQL, the command task (RPT views) | 3 sessions | – | medium (append vs rebuild) | – | **P2**. ASSUMPTION: full rebuild (dbt `table`). The command task is out of scope |

## B. Ranked targets (conversion order: dependencies first, then importance)

| Rank | Target | Mapping | Needs | Priority | Why |
|---|---|---|---|---|---|
| 1 | STG_CUSTOMERS | STAGING | C1–C5 | **P0** | the simplest end-to-end path; feeds 3 marts |
| 2 | STG_ORDER_ITEMS | STAGING | + C6 | **P0** | the fact grain for 4 marts |
| 3 | STG_ORDERS | STAGING | + C2 swaps, C15 | **P0** | feeds every mart; holds swap F1 and the date trap F5 |
| 4 | STG_PRODUCTS | STAGING | + C2 swap, C16 | **P0** | feeds 4 marts; swap F1 |
| 5 | STG_SUPPLIES | STAGING | + C8 | **P0** | feeds 4 marts; the inner join drops supplies without products |
| 6 | STG_LOCATIONS | STAGING | + C13, C14, C15 | **P0** | the only Router + Union in staging; feeds 2 marts |
| 7 | PRODUCTS | CORE | C5 | **P0** | a pass-through; cheap |
| 8 | SUPPLIES | CORE | C5 | **P0** | a pass-through; cheap |
| 9 | CUSTOMERS | CORE | C9, C10 | **P0** | the closest match to the reference `customers`; Master Outer with customers as **master** (customers without orders dropped) |
| 10 | ORDER_ITEMS | CORE | C9, C10 | **P0** | Master Outer with the item pipeline as master (F2) |
| 11 | ORDERS | CORE | C9, C10, C11 + **C17** for `CUSTOMER_ORDER_NUMBER` | **P0** (that column **P1**) | closest to the reference `orders`. If C17 is not done, that one column is NULL with an UNSUPPORTED marker |
| 12 | PRODUCT_DAILY_PERFORMANCE | ENRICHED | only P0 capabilities (C9 ×3, swap F1) | **P1** | free once P0 is done; the swap is a good correctness test |
| 13 | ORDER_ITEM_ENRICHED | ENRICHED | only P0 capabilities (5 joins incl. 3 MO) | **P1** | the base of the ENRICHED pipeline; the strongest F2 test |
| 14 | STORE_DAILY_KPIS | ENRICHED | P0 + C7 (`IS_FIRST_CUSTOMER` becomes row-wise after inlining) | **P1** | F3 makes `UNIQUE_CUSTOMERS` ≈ 0. That's faithful, and it needs an explanation in the README |
| 15 | ORDER_FINANCIALS | ENRICHED | P0 + C13/C14 + **C17** | **P1** | Router F4 drops NULL totals; band computed on cents |
| 16 | CUSTOMER_360 | ENRICHED | P0 + C18 + 3-way swap F1 | **P1** | depends on the whole ENRICHED pipeline |

## C. Cut line

```
P0  ── capabilities C1–C16, targets 1–11 (6 staging + 5 core), excluding the ORDERS.CUSTOMER_ORDER_NUMBER column
────────────────────────────────────────────────────────────────────  expected to fit in the 4 h budget with validation
P1  ── C17–C20, targets 12–16 (ENRICHED) + ORDERS.CUSTOMER_ORDER_NUMBER
────────────────────────────────────────────────────────────────────  stretch; mostly "free" once P0 is solid, except C17
P2  ── C21–C25: not implemented → UNSUPPORTED marker + warning + docs/deferred.md
```

**Why there:**
- P0 covers every transformation *type* in the XML except cross-row state, and the two highest-risk semantics (connector swaps, Master Outer). Both are cheap to do correctly and very costly to get wrong.
- The ENRICHED targets mostly reuse P0 capabilities. They are P1 not because they are hard to convert, but because **validating** them is costly: there is no reference counterpart, and they stack 3–5 Master Outer joins. Unvalidated output would violate "correct or flagged".
- C17 is the single hardest item: it depends on row order and needs pattern recognition. It touches only 2 columns, so flagging it costs little coverage.

## D. Expected effect of P2 items on accuracy
- C21: possible rounding differences in `ORDERS.ORDER_COST` and `STORE_DAILY_KPIS.GROSS_PROFIT_TOTAL` **if** PowerCenter enforced port scale. Documented as a risk.
- C22: none on clean data.
- C25: the real job appends on every run. dbt rebuilds. Same result on the first load.

## Handoff to Step 2
- **Check in the reference and data:**
  - whether there are customers without orders, products without supplies, supplied but unsold products, and NULL `order_total` (these decide how visible F2/F4 are);
  - the raw `perishable` values (F: `'Y'`/`'1'` vs `True`/`False`);
  - the classic `customers` and `orders` logic vs CORE CUSTOMERS/ORDERS.
- **Data needed:** the XML's RAW tables (`customers`, `orders`, `items`, `products`, `stores`, `supplies`) follow the **newer** Jaffle Shop. The classic reference seeds (customers, orders, payments) cannot feed STAGING. Step 2 must choose: newer Jaffle Shop seeds (public) vs synthetic fixtures.
