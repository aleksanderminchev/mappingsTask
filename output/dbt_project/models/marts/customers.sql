-- Generated from PowerCenter mapping m_FL_JS_MARTS_CORE, target CUSTOMERS. Do not edit by hand.
-- Transformations: SQ_STG_ORDERS2 (Source Qualifier), SQ_STG_CUSTOMERS (Source Qualifier), AGG_ORDERS_BY_CUSTOMER (Aggregator), JNR_CUSTOMERS_ORDERS (Joiner), EXP_CUSTOMER_METRICS (Expression)
-- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_ORDERS (number(15,0)) <- port EXP_CUSTOMER_METRICS.LIFETIME_ORDERS_CL (decimal(10,0)): the value goes into a column with a different name
-- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_SPEND (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_SPEND_CL (decimal(12,2)): the value goes into a column with a different name
-- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_SPEND_PRETAX (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_SPEND_PRETAX_CL (decimal(12,2)): the value goes into a column with a different name
-- REVIEW [cross-wiring] m_FL_JS_MARTS_CORE: column CUSTOMERS.LIFETIME_TAX_PAID (number(12,2)) <- port EXP_CUSTOMER_METRICS.LIFETIME_TAX_PAID_CL (decimal(12,2)): the value goes into a column with a different name

with

sq_stg_orders2 as (
    select 
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        subtotal_cents as subtotal_cents,
        tax_paid_cents as tax_paid_cents,
        order_total_cents as order_total_cents,
        subtotal as subtotal,
        tax_paid as tax_paid,
        order_total as order_total
    from {{ ref('stg_orders') }}
),

sq_stg_customers as (
    select 
        customer_id as customer_id,
        customer_name as customer_name
    from {{ ref('stg_customers') }}
),

agg_orders_by_customer as (
    select
        customer_id as customer_id,
        count(order_id) as lifetime_orders,
        min(ordered_at_day) as first_order_date,
        max(ordered_at_day) as last_order_date,
        sum(order_total) as lifetime_spend,
        sum(subtotal) as lifetime_spend_pretax,
        sum(tax_paid) as lifetime_tax_paid
    from sq_stg_orders2
    group by customer_id
),

jnr_customers_orders as (
    select
        m.customer_id as customer_id,
        m.customer_name as customer_name,
        d.lifetime_orders as lifetime_orders,
        d.first_order_date as first_order_date,
        d.last_order_date as last_order_date,
        d.lifetime_spend as lifetime_spend,
        d.lifetime_spend_pretax as lifetime_spend_pretax,
        d.lifetime_tax_paid as lifetime_tax_paid
    from agg_orders_by_customer as d
    left join sq_stg_customers as m
        on (m.customer_id = d.customer_id)
),

exp_customer_metrics as (
    select
        customer_id as customer_id,
        customer_name as customer_name,
        first_order_date as first_order_date,
        last_order_date as last_order_date,
        (CASE WHEN (lifetime_orders IS NULL) THEN 0 ELSE lifetime_orders END) as lifetime_orders_cl,
        (CASE WHEN (lifetime_spend IS NULL) THEN 0 ELSE lifetime_spend END) as lifetime_spend_cl,
        (CASE WHEN (lifetime_spend_pretax IS NULL) THEN 0 ELSE lifetime_spend_pretax END) as lifetime_spend_pretax_cl,
        (CASE WHEN (lifetime_tax_paid IS NULL) THEN 0 ELSE lifetime_tax_paid END) as lifetime_tax_paid_cl,
        (CASE WHEN ((CASE WHEN (lifetime_orders IS NULL) THEN 0 ELSE lifetime_orders END) > 1) THEN 'returning' ELSE 'new' END) as customer_type
    from jnr_customers_orders
),

final as (
    select
        cast(exp_customer_metrics.customer_id as VARCHAR) as customer_id,
        cast(exp_customer_metrics.customer_name as VARCHAR) as customer_name,
        cast(exp_customer_metrics.lifetime_orders_cl as DECIMAL(15,0)) as lifetime_orders,
        cast(exp_customer_metrics.first_order_date as TIMESTAMP) as first_order_date,
        cast(exp_customer_metrics.last_order_date as TIMESTAMP) as last_order_date,
        cast(exp_customer_metrics.lifetime_spend_cl as DECIMAL(12,2)) as lifetime_spend,
        cast(exp_customer_metrics.lifetime_spend_pretax_cl as DECIMAL(12,2)) as lifetime_spend_pretax,
        cast(exp_customer_metrics.lifetime_tax_paid_cl as DECIMAL(12,2)) as lifetime_tax_paid,
        cast(exp_customer_metrics.customer_type as VARCHAR) as customer_type
    from exp_customer_metrics
)

select * from final
