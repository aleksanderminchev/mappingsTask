-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_ORDERS. Do not edit by hand.
-- Transformations: SQ_RAW_ORDERS (Source Qualifier), EXP_ORDERS (Expression), SRT_ORDERS (Sorter)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.SUBTOTAL_CENTS (number(15,0)) <- port SRT_ORDERS.SUBTOTAL (double(15,0)): the value goes into a column with a different name; this target also has a column SUBTOTAL, fed by port SRT_ORDERS.SUBTOTAL_CENTS (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.TAX_PAID_CENTS (number(15,0)) <- port SRT_ORDERS.TAX_PAID (double(15,0)): the value goes into a column with a different name; this target also has a column TAX_PAID, fed by port SRT_ORDERS.TAX_PAID_CENTS (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.ORDER_TOTAL_CENTS (number(12,2)) <- port SRT_ORDERS.ORDER_TOTAL (decimal(12,2)): the value goes into a column with a different name; this target also has a column ORDER_TOTAL, fed by port SRT_ORDERS.ORDER_TOTAL_CENTS (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.SUBTOTAL (number(15,0)) <- port SRT_ORDERS.SUBTOTAL_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column SUBTOTAL_CENTS, fed by port SRT_ORDERS.SUBTOTAL (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.TAX_PAID (number(15,0)) <- port SRT_ORDERS.TAX_PAID_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column TAX_PAID_CENTS, fed by port SRT_ORDERS.TAX_PAID (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_ORDERS.ORDER_TOTAL (number(12,2)) <- port SRT_ORDERS.ORDER_TOTAL_CENTS (decimal(12,0)): the value goes into a column with a different name; this target also has a column ORDER_TOTAL_CENTS, fed by port SRT_ORDERS.ORDER_TOTAL (possible swap)

with

sq_raw_orders as (
    select 
        id as id,
        customer as customer,
        ordered_at as ordered_at,
        store_id as store_id,
        subtotal as subtotal,
        tax_paid as tax_paid,
        order_total as order_total
    from {{ source('raw', 'raw_orders') }}
),

exp_orders as (
    select
        id as order_id,
        customer as customer_id,
        store_id as location_id,
        strptime(strftime(CAST(ordered_at AS TIMESTAMP), '%d-%m-%y'), '%d-%m-%y') as ordered_at_day,
        (subtotal / 100) as subtotal,
        (tax_paid / 100) as tax_paid,
        (order_total / 100) as order_total,
        subtotal as subtotal_cents,
        tax_paid as tax_paid_cents,
        order_total as order_total_cents
    from sq_raw_orders
),

srt_orders as (
    select 
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        subtotal as subtotal,
        tax_paid as tax_paid,
        order_total as order_total,
        subtotal_cents as subtotal_cents,
        tax_paid_cents as tax_paid_cents,
        order_total_cents as order_total_cents
    from exp_orders
),

final as (
    select
        cast(srt_orders.order_id as VARCHAR) as order_id,
        cast(srt_orders.customer_id as VARCHAR) as customer_id,
        cast(srt_orders.location_id as VARCHAR) as location_id,
        cast(srt_orders.ordered_at_day as TIMESTAMP) as ordered_at_day,
        cast(srt_orders.subtotal as DECIMAL(15,0)) as subtotal_cents,
        cast(srt_orders.tax_paid as DECIMAL(15,0)) as tax_paid_cents,
        cast(srt_orders.order_total as DECIMAL(12,2)) as order_total_cents,
        cast(srt_orders.subtotal_cents as DECIMAL(15,0)) as subtotal,
        cast(srt_orders.tax_paid_cents as DECIMAL(15,0)) as tax_paid,
        cast(srt_orders.order_total_cents as DECIMAL(12,2)) as order_total
    from srt_orders
)

select * from final
