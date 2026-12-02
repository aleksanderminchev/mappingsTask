# 01 · XML inventory: `FLOWLINE_DEMO_JAFFLESHOP.xml`

Source: a PowerCenter 10.x repository export (folder `FLOWLINE_DEMO_JAFFLESHOP`, Oracle types, cp1252 encoding). Found with throwaway scripts in the scratchpad; no project code was written.

**Counts (they match `ASSIGNMENT.md` §C):** 98 transformation instances = Source Qualifier 28 · Expression 25 · Joiner 16 (Master Outer 10, Normal 6) · Sorter 15 · Aggregator 9 · Router 2 · Filter 1 · Union 2. Also 1 workflow, 3 sessions, 6 RAW sources, 6 STG tables (each is a target of STAGING and a source for both mart mappings), and 16 targets in total.
No Lookups, no mapplets, no shortcuts, no reusable transformations, no Source Qualifier overrides, no Update Strategy, no Sequence Generator.

**Workflow `wf_FL_JAFFLESHOP_DEMO`:** Start → `s_FL_JS_STAGING_FULL` → `s_FL_JS_MARTS_CORE` → `s_FL_JS_MARTS_ENRICHED` → `cmd_FL_JS_CREATE_RPT_VIEWS` (an external sqlplus script, out of scope). All links are unconditional.

**Session facts:** every target is Insert-only with Truncate = NO (Bulk load). High precision is OFF. The ENRICHED session uses a parameter file that is not provided, so `$$RUN_DATE` falls back to the XML default `12/31/2025`.

---

## ⚠️ Cross-cutting findings (these drive the priorities)

| # | Finding | Where | Why it matters |
|---|---|---|---|
| F1 | **Swapped columns at the target.** Connectors deliberately send a port into a differently named target column. | STG_ORDERS: `SUBTOTAL`↔`SUBTOTAL_CENTS`, `TAX_PAID`↔`TAX_PAID_CENTS`, `ORDER_TOTAL`↔`ORDER_TOTAL_CENTS`. STG_PRODUCTS: `PRODUCT_PRICE`↔`PRODUCT_PRICE_CENTS`. CUSTOMER_360: `LIFETIME_SPEND`→`LIFETIME_SPEND_PRETAX`→`LIFETIME_TAX_PAID`→`LIFETIME_SPEND` (a 3-way rotation). PRODUCT_DAILY_PERFORMANCE: `MARGIN_PCT`↔`PERISHABLE_SALES_FLAG` | The converter must map **by connector, never by name**. Downstream, `STG_ORDERS.ORDER_TOTAL` holds **cents**, so the `>= 50` band and every "total" in the marts are in cents. Translating the intent instead of the XML would produce "nicer" but wrong output. |
| F2 | **Master Outer joins where the master is the fact pipeline.** Master Outer keeps all **detail** rows. In 7 of the 10, the detail is a dimension or aggregate (customers, locations, supply aggregates, item aggregates), so the result keeps every dimension row and **drops fact rows with no match**. | All 10 MO joiners (table below) | Converting naively as `fact LEFT JOIN dim` is wrong, and the result *looks* right. Order items whose product has no supply rows are dropped. Supplied but never-sold products show up as rows with NULL order fields. |
| F3 | **Variable ports that carry values across rows, evaluated in the "wrong" order.** `v_PREV_CUSTOMER_ID = CUSTOMER_ID` is listed (and so evaluated) *before* `v_ORDER_SEQUENCE = IIF(v_PREV_CUSTOMER_ID = CUSTOMER_ID, v_ORDER_SEQUENCE + 1, 1)`, so the comparison always sees the current row. | `CORE.EXP_CUSTOMER_ORDER_NUM`, `ENRICHED.EXP_CUSTOMER_ORDER_NUM`, `ENRICHED.EXP_MARK_FIRST_CUSTOMER` | What actually happens: `CUSTOMER_ORDER_NUMBER` is a **running count over all rows** in Sorter order, which only resets after a row with a NULL key; it is **not** a per-customer sequence. `IS_FIRST_CUSTOMER` is 0 for every row with non-NULL keys, so `UNIQUE_CUSTOMERS` ≈ 0. The output depends on row order, so the upstream Sorter is meaningful here. |
| F4 | **Router DEFAULT groups not connected.** | `STAGING.RTR_REGION`, `ENRICHED.RTR_ORDER_VALUE_BAND` | Rows matching no group are dropped. For REGION this can't happen (the IIF always yields one of the 3). For order bands, rows with **NULL `ORDER_TOTAL`** are silently dropped from ORDER_FINANCIALS, CUSTOMER_360 and STORE_DAILY_KPIS. |
| F5 | **Date truncation with a 2-digit year.** `TO_DATE(TO_CHAR(ORDERED_AT,'DD-MM-YY'),'DD-MM-YY')` | `STAGING.EXP_ORDERS` | This truncates to the day, but goes through a 2-digit year. It is correct only if the century is resolved the same way (ASSUMPTION: the current century). |
| F6 | **Precision at the target.** Fractional values are written to `number(15,0)` target columns. Some ports are declared `decimal(10,0)`/`(12,0)` while carrying sums of money. | The STG_ORDERS `*_CENTS` columns receive `/100` values; `STG_PRODUCTS.PRODUCT_PRICE_CENTS`; `CORE.AGG_SUPPLIES_BY_PRODUCT2.SUPPLY_COST_PER_PRODUCT decimal(10,0)`; `ENRICHED.AGG_BY_LOCATION_DAY.GROSS_PROFIT_TOTAL decimal(12,0)` | Oracle rounds on insert into `number(p,0)`. With high precision OFF, mid-pipeline decimal scale is probably not enforced (ASSUMPTION). Casting to the **target** column type is what's needed. |
| F7 | **Output-port default values** `ERROR('transformation error')` / `0` | Most Expression and Aggregator ports | These only take effect on a calculation *error* (row rejection), not on NULL input. They can't be reproduced in a single SQL select, so they are documented as not handled. |

### Joiner master/detail (from the `…/MASTER` port flags)

| Mapping.Joiner | Type | Master (M) | Detail (D), whose rows are all kept for MO | Condition | Net effect |
|---|---|---|---|---|---|
| STAGING.JNR_SUPPLIES_PRODUCTS | Normal | SQ_RAW_PRODUCTS1 | SQ_RAW_SUPPLIES | `SKU1 = SKU` | Supplies whose SKU is not in products, or is NULL, are dropped |
| ENRICHED.JNR_ITEMS_ORDERS | Normal | items | orders | `ORDER_ID = ORDER_ID1` | inner |
| ENRICHED.JNR_ADD_PRODUCTS | Normal | item pipeline | products | `PRODUCT_ID = PRODUCT_ID1` | inner |
| ENRICHED.JNR_ADD_CUSTOMERS | **MO** | item pipeline | customers | `CUSTOMER_ID = CUSTOMER_ID1` | all customers; customers with no orders get NULL item columns |
| ENRICHED.JNR_ADD_LOCATIONS | **MO** | pipeline | locations | `LOCATION_ID = LOCATION_ID1` | all locations; rows with a NULL/unknown location dropped |
| ENRICHED.JNR_ADD_SUPPLIES | **MO** | pipeline | AGG_SUPPLIES_BY_PRODUCT | `PRODUCT_ID = PRODUCT_ID1` | only products with supplies survive; unsold supplied products become NULL rows |
| ENRICHED.JNR_ORDERS_ITEMS_AGG | **MO** | orders (SQ_STG_ORDERS1) | AGG_ITEMS_BY_ORDER | `ORDER_ID = ORDER_ID1` | orders without items dropped; a NULL-ORDER_ID aggregate group survives |
| ENRICHED.JNR_ADD_LOCATION_INFO | **MO** | EXP_STORE_KPIS | locations | `LOCATION_ID = LOCATION_ID1` | locations without KPIs get a NULL `LOCATION_ID`, which FIL_LOCS then removes, so net = inner |
| ENRICHED.JNR_CUSTOMERS | **MO** | customers | AGGTRANS | `CUSTOMER_ID1 = CUSTOMER_ID` | every aggregated customer; the name is NULL if missing |
| CORE.JNR_ORDER_ITEMS_ORDERS | Normal | orders | items | `ORDER_ID1 = ORDER_ID` | inner |
| CORE.JNR_ADD_PRODUCTS | Normal | products | item pipeline | `PRODUCT_ID1 = PRODUCT_ID` | inner |
| CORE.JNR_ADD_SUPPLY_COST | **MO** | item pipeline | AGG_SUPPLIES_BY_PRODUCT | `PRODUCT_ID1 = PRODUCT_ID` | ORDER_ITEMS: items of unsupplied products dropped; unsold supplied products added with NULL order fields (PRODUCT_ID comes from the detail side) |
| CORE.JNR_ITEMS_PRODUCTS | Normal | items | products | `PRODUCT_ID1 = PRODUCT_ID` | inner |
| CORE.JNR_ITEMS_SUPPLIES | **MO** | item pipeline | AGG_SUPPLIES_BY_PRODUCT2 | `PRODUCT_ID = PRODUCT_ID1` | same as JNR_ADD_SUPPLY_COST; creates a NULL-ORDER_ID group |
| CORE.JNR_ORDERS_ITEMS_AGG | **MO** | orders | AGG_ITEMS_BY_ORDER | `ORDER_ID1 = ORDER_ID` | orders without items dropped from ORDERS; the NULL group is kept |
| CORE.JNR_CUSTOMERS_ORDERS | **MO** | customers | AGG_ORDERS_BY_CUSTOMER | `CUSTOMER_ID = CUSTOMER_ID1` | customers **without orders are not in CUSTOMERS** |

---

## Mapping 1: `m_FL_JS_STAGING_FULL` (RAW → 6 STG tables)

**What it does:** it cleans the six raw Jaffle Shop tables into staging tables.
- Renames ids (`ID` → `CUSTOMER_ID`, etc.).
- Converts the money columns from cents to dollars.
- Truncates order timestamps to the day.
- Derives food and drink flags for products and a perishable flag for supplies.
- Derives a sales region for each store from its tax rate.

Supplies are kept only when their SKU exists in products. Because of the connector swaps (F1), the columns *named* `…_CENTS` in STG_ORDERS and STG_PRODUCTS actually hold dollars, and the plain-named columns hold cents.

```mermaid
flowchart LR
  RC[RAW_CUSTOMERS]-->SQC[SQ]-->T1[(STG_CUSTOMERS)]
  RO[RAW_ORDERS]-->SQO[SQ]-->EO[EXP_ORDERS]-->SO[SRT_ORDERS]-->T2[(STG_ORDERS)]
  RI[RAW_ITEMS]-->SQI[SQ]-->EI[EXP_ORDER_ITEMS]-->T3[(STG_ORDER_ITEMS)]
  RP[RAW_PRODUCTS]-->SQP[SQ]-->EP[EXP_PRODUCTS]-->T4[(STG_PRODUCTS)]
  RS[RAW_SUPPLIES]-->SQS[SQ]-->J[JNR_SUPPLIES_PRODUCTS normal, detail]
  RP1[RAW_PRODUCTS1]-->SQP1[SQ]-->|master|J
  J-->ES[EXP_SUPPLIES]-->T5[(STG_SUPPLIES)]
  RST[RAW_STORES]-->SQT[SQ]-->EL[EXP_LOCATIONS]-->SB[SRT_LOC_BEFORE]-->R{RTR_REGION}
  R-->|APAC|S1[SRT]-->E1[EXP rename]-->U[UN_REGIONS]
  R-->|AMER|S2[SRT]-->E2[EXP rename]-->U
  R-->|EMEA|S3[SRT]-->E3[EXP rename]-->U
  R-.->|DEFAULT unconnected|X((drop))
  U-->SA[SRT_LOC_AFTER]-->T6[(STG_LOCATIONS)]
```

| Transformation | Type | Logic (verbatim where non-trivial) |
|---|---|---|
| SQ_RAW_CUSTOMERS, SQ_RAW_ORDERS, SQ_RAW_ITEMS, SQ_RAW_PRODUCTS, SQ_RAW_PRODUCTS1, SQ_RAW_SUPPLIES, SQ_RAW_STORES (7) | SQ | plain read |
| EXP_ORDERS | EXP | `ORDER_ID=ID`, `CUSTOMER_ID=CUSTOMER`, `LOCATION_ID=STORE_ID`, `ORDERED_AT_DAY=TO_DATE(TO_CHAR(ORDERED_AT,'DD-MM-YY'),'DD-MM-YY')`, `SUBTOTAL=SUBTOTAL_IN/100`, `TAX_PAID=TAX_PAID_IN/100`, `ORDER_TOTAL=ORDER_TOTAL_IN/100`, `*_CENTS = *_IN` |
| SRT_ORDERS | SRT | key ORDER_ID asc; no effect on the table |
| EXP_ORDER_ITEMS | EXP | `ORDER_ITEM_ID=ID`, `PRODUCT_ID=SKU` |
| EXP_PRODUCTS | EXP | `PRODUCT_PRICE=PRICE/100`, `PRODUCT_PRICE_CENTS=PRICE`, `IS_FOOD_ITEM=IIF(UPPER(LTRIM(RTRIM(TYPE)))='JAFFLE',1,0)`, `IS_DRINK_ITEM=IIF(…='BEVERAGE',1,0)` |
| JNR_SUPPLIES_PRODUCTS | JNR Normal | see joiner table |
| EXP_SUPPLIES | EXP | `SUPPLY_COST_CENTS=COST`, `SUPPLY_COST=COST/100`, `IS_PERISHABLE=IIF(PERISHABLE='Y' OR PERISHABLE='1',1,0)`, `PRODUCT_ID=SKU` |
| EXP_LOCATIONS | EXP | `OPENED_DATE=TRUNC(OPENED_AT)`, `REGION=IIF(TAX_RATE>=0.15,'EMEA',IIF(TAX_RATE>=0.09,'APAC','AMER'))` (a NULL tax rate gives 'AMER') |
| SRT_LOC_BEFORE, SRT_APAC, SRT_AMER, SRT_EMEA, SRT_LOC_AFTER | SRT | key LOCATION_ID; no effect |
| RTR_REGION | RTR | `G_APAC: REGION='APAC'`, `G_AMER: REGION='AMER'`, `G_EMEA: REGION='EMEA'`, DEFAULT unconnected |
| EXP_APAC/AMER/EMEA_RENAME_TRANS | EXP | renames the suffixed ports back (`LOCATION_ID1` → `LOCATION_ID`) |
| UN_REGIONS | Union | 3 input groups → `UNION ALL` |

Counts: SQ 7, EXP 8, SRT 6, JNR 1, RTR 1, UN 1 = 24.
Target load order: CUSTOMERS 1, ORDERS 2, LOCATIONS 3, PRODUCTS 4, SUPPLIES 5, ORDER_ITEMS 6 (irrelevant in dbt).

---

## Mapping 2: `m_FL_JS_MARTS_CORE` (STG → PRODUCTS, SUPPLIES, ORDER_ITEMS, ORDERS, CUSTOMERS)

**What it does:** it builds the core marts.
- PRODUCTS and SUPPLIES are straight copies of staging.
- ORDER_ITEMS adds the order day, product attributes, and per-product supply cost and perishable flag.
- ORDERS adds per-order item totals, cost, and food/drink flags, converts money back with `/100` (on columns that, because of F1, already hold dollars), and adds a "customer order number".
- CUSTOMERS gives each customer with orders their lifetime order count, first and last order date, spend, and `new`/`returning` type.

```mermaid
flowchart LR
  P[STG_PRODUCTS]-->T1[(PRODUCTS)]
  S[STG_SUPPLIES]-->T2[(SUPPLIES)]
  OI[STG_ORDER_ITEMS]-->|D|J1[JNR_ORDER_ITEMS_ORDERS N]
  O[STG_ORDERS]-->|M|J1
  J1-->|D|J2[JNR_ADD_PRODUCTS N]; P1[STG_PRODUCTS1]-->|M|J2
  S1[STG_SUPPLIES1]-->SR[SRT_SUPPLIES]-->A1[AGG_SUPPLIES_BY_PRODUCT]-->|D|J3[JNR_ADD_SUPPLY_COST MO]
  J2-->|M|J3-->E1[EXP_ORDER_ITEMS_CALC]-->T3[(ORDER_ITEMS)]
  OI1[STG_ORDER_ITEMS1]-->|M|J4[JNR_ITEMS_PRODUCTS N]; P2[STG_PRODUCTS2]-->|D|J4
  S2[STG_SUPPLIES2]-->A2[AGG_SUPPLIES_BY_PRODUCT2]-->|D|J5[JNR_ITEMS_SUPPLIES MO]; J4-->|M|J5
  J5-->A3[AGG_ITEMS_BY_ORDER]-->|D|J6[JNR_ORDERS_ITEMS_AGG MO]; O1[STG_ORDERS1]-->|M|J6
  J6-->E2[EXP_ORDERS_CALC]-->SB[SRT_BY_CUSTOMER]-->E3[EXP_CUSTOMER_ORDER_NUM *row-state*]-->T4[(ORDERS)]
  O2[STG_ORDERS2]-->A4[AGG_ORDERS_BY_CUSTOMER]-->|D|J7[JNR_CUSTOMERS_ORDERS MO]; C[STG_CUSTOMERS]-->|M|J7
  J7-->E4[EXP_CUSTOMER_METRICS]-->T5[(CUSTOMERS)]
```

| Transformation | Type | Logic |
|---|---|---|
| SQ_STG_PRODUCTS, SQ_STG_SUPPLIES, SQ_STG_ORDER_ITEMS, SQ_STG_ORDERS, SQ_STG_PRODUCTS1, SQ_STG_SUPPLIES1, SQ_STG_ORDER_ITEMS1, SQ_STG_SUPPLIES2, SQ_STG_PRODUCTS2, SQ_STG_ORDERS1, SQ_STG_ORDERS2, SQ_STG_CUSTOMERS (12) | SQ | plain read (the same STG table read several times) |
| JNR_ORDER_ITEMS_ORDERS, JNR_ADD_PRODUCTS, JNR_ITEMS_PRODUCTS | JNR Normal | see joiner table |
| JNR_ADD_SUPPLY_COST, JNR_ITEMS_SUPPLIES, JNR_ORDERS_ITEMS_AGG, JNR_CUSTOMERS_ORDERS | JNR MO | see joiner table |
| SRT_SUPPLIES | SRT | key SUPPLY_ID; no effect (it feeds an unsorted Aggregator) |
| AGG_SUPPLIES_BY_PRODUCT | AGG | group PRODUCT_ID: `SUM(SUPPLY_COST)` decimal(12,2), `MAX(IS_PERISHABLE)` |
| AGG_SUPPLIES_BY_PRODUCT2 | AGG | group PRODUCT_ID: `SUM(SUPPLY_COST)` declared **decimal(10,0)** (F6) |
| AGG_ITEMS_BY_ORDER | AGG | group ORDER_ID: `COUNT(*)`, `SUM(PRODUCT_PRICE)` (dec 12,0), `SUM(IIF(ISNULL(SUPPLY_COST_PER_PRODUCT),0,SUPPLY_COST_PER_PRODUCT))`, `MAX(IS_FOOD_ITEM)`, `MAX(IS_DRINK_ITEM)` |
| AGG_ORDERS_BY_CUSTOMER | AGG | group CUSTOMER_ID: `COUNT(ORDER_ID)`, `MIN/MAX(ORDERED_AT_DAY)`, `SUM(ORDER_TOTAL)`, `SUM(SUBTOTAL)`, `SUM(TAX_PAID)` |
| EXP_ORDER_ITEMS_CALC | EXP | `IIF(ISNULL(x_IN),0,x_IN)` for supply cost and the perishable flag |
| EXP_ORDERS_CALC | EXP | `SUBTOTAL_RECAL=SUBTOTAL_CENTS/100` (×3 money columns), `IIF(ISNULL(..),0,..)` ×4 |
| SRT_BY_CUSTOMER | SRT | keys CUSTOMER_ID, ORDERED_AT_DAY, ORDER_ID asc; **Case Sensitive = NO, Null Treated Low = YES**. **Matters**, because it feeds F3 |
| EXP_CUSTOMER_ORDER_NUM | EXP | variable ports carrying values across rows, F3 → `CUSTOMER_ORDER_NUMBER` |
| EXP_CUSTOMER_METRICS | EXP | `IIF(ISNULL(x),0,x)` ×4, `CUSTOMER_TYPE=IIF(IIF(ISNULL(LIFETIME_ORDERS),0,LIFETIME_ORDERS)>1,'returning','new')` |

Counts: SQ 12, JNR 7, AGG 4, EXP 4, SRT 2 = 29.

---

## Mapping 3: `m_FL_JS_MARTS_ENRICHED` (STG → 5 enriched marts)

**What it does:** it builds an order-item fact enriched with customer, location, product and supply cost (ORDER_ITEM_ENRICHED), and from that:
- **ORDER_FINANCIALS:** per-order totals, margin, effective tax rate, food/drink share of lines, an order value band (HIGH ≥ 50 / STANDARD < 50, applied to a column holding cents, F1), and the customer order number (F3).
- **PRODUCT_DAILY_PERFORMANCE:** units, revenue, COGS, profit and margin per product per day.
- **STORE_DAILY_KPIS:** orders, "unique customers" (F3, effectively 0), revenue, profit, margin and high-value share per location per day, for known locations only.
- **CUSTOMER_360:** lifetime metrics, recency against `$$RUN_DATE`, R/F/M scores 1–3, RFM score and segment (PROSPECT / CHAMPION / LOYAL / AT_RISK / STANDARD).

```mermaid
flowchart LR
  OI[STG_ORDER_ITEMS]-->|M|J1[JNR_ITEMS_ORDERS N]; O[STG_ORDERS]-->|D|J1
  J1-->|M|J2[JNR_ADD_PRODUCTS N]; P[STG_PRODUCTS]-->|D|J2
  J2-->|M|J3[JNR_ADD_CUSTOMERS MO]; C[STG_CUSTOMERS]-->|D|J3
  J3-->|M|J4[JNR_ADD_LOCATIONS MO]; L[STG_LOCATIONS]-->|D|J4
  S[STG_SUPPLIES]-->SS[SRT]-->AS[AGG_SUPPLIES_BY_PRODUCT]-->|D|J5[JNR_ADD_SUPPLIES MO]; J4-->|M|J5
  J5-->EI[EXP_ITEM_CALCULATIONS]-->SO[SRT_ORDER_ID]
  SO-->T1[(ORDER_ITEM_ENRICHED)]
  SO-->SP[SRT]-->AP[AGG_BY_PRODUCT_DAY]-->EP[EXP_PRODUCT_METRICS]-->T2[(PRODUCT_DAILY_PERFORMANCE)]
  SO-->AI[AGG_ITEMS_BY_ORDER]-->|D|J6[JNR_ORDERS_ITEMS_AGG MO]; O1[STG_ORDERS1]-->|M|J6
  J6-->EF[EXP_ORDER_FINANCIALS]-->SC[SRT_FOR_CUSTOMER_SEQ]-->EN[EXP_CUSTOMER_ORDER_NUM *row-state*]-->SR[SRT]-->R{RTR_ORDER_VALUE_BAND}
  R-->|HIGH|EH[EXP_HIGH_BAND]-->U[UN_ORDER_BANDS]
  R-->|STANDARD|ES[EXP_STD_BAND]-->U
  R-.->|DEFAULT unconnected: NULL totals|X((drop))
  U-->T3[(ORDER_FINANCIALS)]
  U-->AG[AGGTRANS]-->|D|J7[JNR_CUSTOMERS MO]; C1[STG_CUSTOMERS1]-->|M|J7
  J7-->ECM[EXP_CUSTOMER_METRICS]-->ER1[EXP_RECENCY1]-->ER2[EXP_RECENCY2]-->RF[EXP_RFM_SCORES]-->RS[EXP_RFM_SEGMENT]-->T4[(CUSTOMER_360)]
  U-->SB[SRT_BEFORE_AGG]-->SD[SRT_FOR_DISTINCT_CUSTOMER]-->EM[EXP_MARK_FIRST_CUSTOMER *row-state*]-->AL[AGG_BY_LOCATION_DAY]-->EK[EXP_STORE_KPIS]-->|M|J8[JNR_ADD_LOCATION_INFO MO]
  L1[STG_LOCATIONS1]-->|D|J8-->F[FIL_LOCS NOT ISNULL LOCATION_ID]-->T5[(STORE_DAILY_KPIS)]
```

| Transformation | Type | Logic |
|---|---|---|
| SQ_STG_ORDER_ITEMS, SQ_STG_ORDERS, SQ_STG_PRODUCTS, SQ_STG_CUSTOMERS, SQ_STG_LOCATIONS, SQ_STG_SUPPLIES, SQ_STG_ORDERS1, SQ_STG_LOCATIONS1, SQ_STG_CUSTOMERS1 (9) | SQ | plain read |
| JNR_ITEMS_ORDERS, JNR_ADD_PRODUCTS | JNR Normal | see joiner table |
| JNR_ADD_CUSTOMERS, JNR_ADD_LOCATIONS, JNR_ADD_SUPPLIES, JNR_ORDERS_ITEMS_AGG, JNR_ADD_LOCATION_INFO, JNR_CUSTOMERS | JNR MO | see joiner table |
| SRT_SUPPLIES, SRT_ORDER_ID, SRT_BEFORE_ROUTER, SRT_BEFORE_AGG, SRT_BEFORE_AGG_PDP | SRT | no effect in SQL (they feed unsorted Aggregators, Routers or targets) |
| SRT_FOR_CUSTOMER_SEQ | SRT | CUSTOMER_ID, ORDERED_AT_DAY, ORDER_ID asc, case sensitive, NULLs high. **Matters** (F3) |
| SRT_FOR_DISTINCT_CUSTOMER | SRT | LOCATION_ID, ORDERED_AT_DAY, CUSTOMER_ID, ORDER_ID asc. **Matters** (F3) |
| AGG_SUPPLIES_BY_PRODUCT | AGG | group PRODUCT_ID: `SUM(SUPPLY_COST)`, `MAX(IS_PERISHABLE)` |
| AGG_ITEMS_BY_ORDER | AGG | group ORDER_ID: `COUNT(ORDER_ITEM_ID)`, `SUM(ITEM_REVENUE_IN)`, `SUM(ITEM_COGS)`, `SUM(ITEM_GROSS_PROFIT)`, `SUM(IS_FOOD_ITEM)`, `SUM(IS_DRINK_ITEM)` |
| AGG_BY_PRODUCT_DAY | AGG | group PRODUCT_ID, PRODUCT_NAME, PRODUCT_TYPE, ORDERED_AT_DAY: `COUNT(ORDER_ITEM_ID)`, `SUM` ×3, `MAX(HAS_PERISHABLE_SUPPLY)` |
| AGG_BY_LOCATION_DAY | AGG | group LOCATION_ID, ORDERED_AT_DAY: `COUNT(ORDER_ID)`, `SUM(IS_FIRST_CUSTOMER)`, `SUM` ×5 (GROSS_PROFIT_TOTAL declared dec(12,0)), `SUM(IIF(ORDER_VALUE_BAND='HIGH',1,0))` |
| AGGTRANS | AGG | group CUSTOMER_ID: `COUNT(ORDER_ID)`, `MIN/MAX(ORDERED_AT_DAY)`, `SUM` ×5, `SUM(IIF(ORDER_VALUE_BAND='HIGH',1,0))` |
| EXP_ITEM_CALCULATIONS | EXP | `IIF(ISNULL(x_IN),'Unknown',x_IN)` for customer/location name and region. Local vars (no cross-row state): `v_TAX_RATE_CL`, `v_SUPPLY_COST_CL`, `v_HAS_PERISHABLE_CL` (`IIF(ISNULL..,0,..)`), `v_MARGIN_CALC=IIF(PRODUCT_PRICE=0,0,(PRODUCT_PRICE-v_SUPPLY_COST_CL)/PRODUCT_PRICE)`. Outputs: revenue=price, COGS, profit, margin, `ITEM_TAX_ESTIMATE=PRODUCT_PRICE*v_TAX_RATE_CL`, `ITEM_TOTAL_ESTIMATE=PRODUCT_PRICE+(PRODUCT_PRICE*v_TAX_RATE_CL)` |
| EXP_ORDER_FINANCIALS | EXP | 6 `IIF(ISNULL..,0,..)` vars; `ORDER_GROSS_MARGIN_PCT=IIF(rev=0,0,profit/rev)`, `EFFECTIVE_TAX_RATE=IIF(SUBTOTAL=0,0,TAX_PAID/SUBTOTAL)`, food/drink share = `IIF(lines=0,0,x/lines)` |
| EXP_CUSTOMER_ORDER_NUM | EXP | F3 (cross-row state) |
| RTR_ORDER_VALUE_BAND | RTR | `HIGH_VALUE: ORDER_TOTAL >= 50`, `STANDARD: ORDER_TOTAL < 50`, DEFAULT unconnected (F4) |
| EXP_HIGH_BAND / EXP_STD_BAND | EXP | add the constant `ORDER_VALUE_BAND` = 'HIGH' / 'STANDARD' |
| UN_ORDER_BANDS | Union | 2 groups → `UNION ALL` |
| EXP_MARK_FIRST_CUSTOMER | EXP | F3: `v_PREV_LOCATION/DAY/CUSTOMER` set before `v_IS_FIRST_CUSTOMER=IIF(prev=cur AND …,0,1)` |
| EXP_STORE_KPIS | EXP | `IIF(x=0,0,a/x)` ratios ×3 |
| FIL_LOCS | FIL | `NOT ISNULL(LOCATION_ID)` |
| EXP_PRODUCT_METRICS | EXP | `MARGIN_PCT=IIF(REVENUE=0,0,GROSS_PROFIT/REVENUE)` |
| EXP_CUSTOMER_METRICS | EXP | 7 `IIF(ISNULL..,0,..)` vars, `AVG_ORDER_VALUE=IIF(n=0,0,spend/n)`, `CUSTOMER_TYPE=IIF(n>1,'returning','new')` |
| EXP_RECENCY1 | EXP | `RECENCY_DAYS_TEMP` = the same formula as below. **Dead output**: it is passed on but never reaches a target |
| EXP_RECENCY2 | EXP | `RECENCY_DAYS=IIF(ISNULL(LAST_ORDERED_AT),9999,DATE_DIFF(TRUNC($$RUN_DATE),TRUNC(LAST_ORDERED_AT),'DD'))` |
| EXP_RFM_SCORES | EXP | `R=IIF(RECENCY_DAYS<=30,3,IIF(<=90,2,1))`, `F=IIF(COUNT>=5,3,IIF(>=2,2,1))`, `M=IIF(SPEND>=200,3,IIF(>=50,2,1))`, `RFM_SCORE=R*100+F*10+M` |
| EXP_RFM_SEGMENT | EXP | `IIF(COUNT=0,'PROSPECT',IIF(RFM=333,'CHAMPION',IIF(R=3 AND F>=2 AND M>=2,'LOYAL',IIF(R=1 AND F>=2,'AT_RISK','STANDARD'))))` |

Counts: SQ 9, JNR 8, SRT 7, AGG 5, EXP 13, RTR 1, UN 1, FIL 1 = 45.

**Total check (script-verified):** 24 + 29 + 45 = **98**. Per type: SQ 7+12+9=28, EXP 8+4+13=25, JNR 1+7+8=16, SRT 6+2+7=15, AGG 0+4+5=9, RTR 1+0+1=2, FIL 0+0+1=1, UN 1+0+1=2. ✅

## Odd things (beyond F1–F7)
- The same STG table is read through several Source Qualifier instances (`STG_ORDERS1`, `STG_ORDERS2`, …). In dbt they should all become the same `ref()`.
- `EXP_RECENCY1.RECENCY_DAYS_TEMP` is computed but never used.
- Within one mapping, no target is written by more than one mapping and none of its columns are left unconnected. There are no dead-end transformations.
- `IS_PERISHABLE=IIF(PERISHABLE='Y' OR PERISHABLE='1',1,0)`: if the raw data uses `True`/`False`, this is always 0. That's a data question to check in Step 2.
- `CUSTOMER_TYPE` 'new' covers both 0 and 1 orders. Customers with 0 orders never reach either CUSTOMERS target (F2), so `'PROSPECT'` in CUSTOMER_360 can only come from the NULL group.

## Handoff to Step 2
- Ranked targets and P0 capabilities are in `01_priorities.md`.
- Things to check in the reference and data:
  - Does the newer Jaffle Shop data contain customers without orders, products without supplies, or NULL `order_total`? These decide how visible F2 and F4 are.
  - Which perishable values appear?
  - Does classic Jaffle `customers` include customers without orders? (It does, via a left join.) That's an expected difference from CORE.CUSTOMERS (F2).
