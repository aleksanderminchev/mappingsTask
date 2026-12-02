# Conversion report

Project `flowline_demo_jaffleshop`: 16 model(s), 2 UNSUPPORTED item(s), 21 REVIEW warning(s).

| Model | Layer | Mapping | Transformations | UNSUPPORTED | REVIEW |
|---|---|---|---|---|---|
| stg_customers | staging | m_FL_JS_STAGING_FULL | 1 | 0 | 2 |
| stg_locations | staging | m_FL_JS_STAGING_FULL | 12 | 0 | 0 |
| stg_orders | staging | m_FL_JS_STAGING_FULL | 3 | 0 | 6 |
| stg_order_items | staging | m_FL_JS_STAGING_FULL | 2 | 0 | 0 |
| stg_products | staging | m_FL_JS_STAGING_FULL | 2 | 0 | 2 |
| stg_supplies | staging | m_FL_JS_STAGING_FULL | 4 | 0 | 0 |
| customer_360 | marts | m_FL_JS_MARTS_ENRICHED | 34 | 0 | 3 |
| order_financials | marts | m_FL_JS_MARTS_ENRICHED | 26 | 1 | 0 |
| order_item_enriched | marts | m_FL_JS_MARTS_ENRICHED | 15 | 0 | 0 |
| product_daily_performance | marts | m_FL_JS_MARTS_ENRICHED | 18 | 0 | 3 |
| store_daily_kpis | marts | m_FL_JS_MARTS_ENRICHED | 34 | 0 | 1 |
| customers | marts | m_FL_JS_MARTS_CORE | 5 | 0 | 4 |
| orders | marts | m_FL_JS_MARTS_CORE | 12 | 1 | 0 |
| order_items | marts | m_FL_JS_MARTS_CORE | 10 | 0 | 0 |
| products | marts | m_FL_JS_MARTS_CORE | 1 | 0 | 0 |
| supplies | marts | m_FL_JS_MARTS_CORE | 1 | 0 | 0 |

## UNSUPPORTED

- `order_financials`: UNSUPPORTED EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER: variable port v_ORDER_SEQUENCE reads v_ORDER_SEQUENCE before it is set in this row (value from the previous row)
- `orders`: UNSUPPORTED EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER: variable port v_ORDER_SEQUENCE reads v_ORDER_SEQUENCE before it is set in this row (value from the previous row)

## REVIEW

- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_CUSTOMERS.CUSTOMER_ID (varchar2(100)) <- port SQ_RAW_CUSTOMERS.ID (string(100)): the value goes into a column with a different name
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_CUSTOMERS.CUSTOMER_NAME (varchar2(200)) <- port SQ_RAW_CUSTOMERS.NAME (string(200)): the value goes into a column with a different name
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.SUBTOTAL_CENTS (number(15,0)) <- port SRT_ORDERS.SUBTOTAL (double(15,0)): the value goes into a column with a different name; this target also has a column SUBTOTAL, fed by port SRT_ORDERS.SUBTOTAL_CENTS (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.TAX_PAID_CENTS (number(15,0)) <- port SRT_ORDERS.TAX_PAID (double(15,0)): the value goes into a column with a different name; this target also has a column TAX_PAID, fed by port SRT_ORDERS.TAX_PAID_CENTS (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.ORDER_TOTAL_CENTS (number(12,2)) <- port SRT_ORDERS.ORDER_TOTAL (decimal(12,2)): the value goes into a column with a different name; this target also has a column ORDER_TOTAL, fed by port SRT_ORDERS.ORDER_TOTAL_CENTS (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.SUBTOTAL (number(15,0)) <- port SRT_ORDERS.SUBTOTAL_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column SUBTOTAL_CENTS, fed by port SRT_ORDERS.SUBTOTAL (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.TAX_PAID (number(15,0)) <- port SRT_ORDERS.TAX_PAID_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column TAX_PAID_CENTS, fed by port SRT_ORDERS.TAX_PAID (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.ORDER_TOTAL (number(12,2)) <- port SRT_ORDERS.ORDER_TOTAL_CENTS (decimal(12,0)): the value goes into a column with a different name; this target also has a column ORDER_TOTAL_CENTS, fed by port SRT_ORDERS.ORDER_TOTAL (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_PRODUCTS.PRODUCT_PRICE_CENTS (number(15,0)) <- port EXP_PRODUCTS.PRODUCT_PRICE (double(15,0)): the value goes into a column with a different name; this target also has a column PRODUCT_PRICE, fed by port EXP_PRODUCTS.PRODUCT_PRICE_CENTS (possible swap)
- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_PRODUCTS.PRODUCT_PRICE (number(12,2)) <- port EXP_PRODUCTS.PRODUCT_PRICE_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column PRODUCT_PRICE_CENTS, fed by port EXP_PRODUCTS.PRODUCT_PRICE (possible swap)
- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column CUSTOMER_360.LIFETIME_SPEND_PRETAX (number(12,2)) <- port EXP_RFM_SEGMENT.LIFETIME_SPEND (decimal(12,2)): the value goes into a column with a different name; this target also has a column LIFETIME_SPEND, fed by port EXP_RFM_SEGMENT.LIFETIME_TAX_PAID (possible swap)
- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column CUSTOMER_360.LIFETIME_TAX_PAID (number(12,2)) <- port EXP_RFM_SEGMENT.LIFETIME_SPEND_PRETAX (decimal(12,2)): the value goes into a column with a different name; this target also has a column LIFETIME_SPEND_PRETAX, fed by port EXP_RFM_SEGMENT.LIFETIME_SPEND (possible swap)
- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column CUSTOMER_360.LIFETIME_SPEND (number(12,2)) <- port EXP_RFM_SEGMENT.LIFETIME_TAX_PAID (decimal(12,2)): the value goes into a column with a different name; this target also has a column LIFETIME_TAX_PAID, fed by port EXP_RFM_SEGMENT.LIFETIME_SPEND_PRETAX (possible swap)
- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.MARGIN_PCT (number(10,4)) <- port EXP_PRODUCT_METRICS.PERISHABLE_SALES_FLAG (integer(10,0)): the value goes into a column with a different name; this target also has a column PERISHABLE_SALES_FLAG, fed by port EXP_PRODUCT_METRICS.MARGIN_PCT (possible swap)
- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.PERISHABLE_SALES_FLAG (number(1,0)) <- port EXP_PRODUCT_METRICS.MARGIN_PCT (decimal(10,4)): the value goes into a column with a different name; this target also has a column MARGIN_PCT, fed by port EXP_PRODUCT_METRICS.PERISHABLE_SALES_FLAG (possible swap)
- REVIEW [scale-loss] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.PERISHABLE_SALES_FLAG (number(1,0)) <- port EXP_PRODUCT_METRICS.MARGIN_PCT (decimal(10,4)): the column keeps 0 decimal place(s), the value has 4
- REVIEW [scale-loss] m_FL_JS_MARTS_ENRICHED: column STORE_DAILY_KPIS.HIGH_VALUE_ORDERS (number(15,0)) <- port FIL_LOCS.HIGH_VALUE_ORDERS (decimal(10,4)): the column keeps 0 decimal place(s), the value has 4
- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_ORDERS (number(15,0)) <- port EXP_CUSTOMER_METRICS.LIFETIME_ORDERS_CL (decimal(10,0)): the value goes into a column with a different name
- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_SPEND (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_SPEND_CL (decimal(12,2)): the value goes into a column with a different name
- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_SPEND_PRETAX (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_SPEND_PRETAX_CL (decimal(12,2)): the value goes into a column with a different name
- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_TAX_PAID (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_TAX_PAID_CL (decimal(12,2)): the value goes into a column with a different name
