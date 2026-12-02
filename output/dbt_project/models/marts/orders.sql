-- Generated from PowerCenter mapping m_FL_JS_MARTS_CORE, target ORDERS. Do not edit by hand.
-- Transformations: SQ_STG_ORDER_ITEMS1 (Source Qualifier), SQ_STG_SUPPLIES2 (Source Qualifier), AGG_SUPPLIES_BY_PRODUCT2 (Aggregator), SQ_STG_PRODUCTS2 (Source Qualifier), JNR_ITEMS_PRODUCTS (Joiner), JNR_ITEMS_SUPPLIES (Joiner), AGG_ITEMS_BY_ORDER (Aggregator), SQ_STG_ORDERS1 (Source Qualifier), JNR_ORDERS_ITEMS_AGG (Joiner), EXP_ORDERS_CALC (Expression), SRT_BY_CUSTOMER (Sorter), EXP_CUSTOMER_ORDER_NUM (Expression)
-- UNSUPPORTED EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER: variable port v_ORDER_SEQUENCE reads v_ORDER_SEQUENCE before it is set in this row (value from the previous row)

with

sq_stg_order_items1 as (
    select 
        order_item_id as order_item_id,
        order_id as order_id,
        product_id as product_id
    from {{ ref('stg_order_items') }}
),

sq_stg_supplies2 as (
    select 
        supply_id as supply_id,
        supply_name as supply_name,
        supply_cost_cents as supply_cost_cents,
        supply_cost as supply_cost,
        is_perishable as is_perishable,
        product_id as product_id
    from {{ ref('stg_supplies') }}
),

agg_supplies_by_product2 as (
    select
        product_id as product_id,
        sum(supply_cost) as supply_cost_per_product
    from sq_stg_supplies2
    group by product_id
),

sq_stg_products2 as (
    select 
        product_id as product_id,
        product_name as product_name,
        product_type as product_type,
        product_price_cents as product_price_cents,
        product_price as product_price,
        product_description as product_description,
        is_food_item as is_food_item,
        is_drink_item as is_drink_item
    from {{ ref('stg_products') }}
),

jnr_items_products as (
    select
        m.order_id as order_id,
        m.order_item_id as order_item_id,
        d.product_id as product_id,
        d.product_price as product_price,
        d.is_food_item as is_food_item,
        d.is_drink_item as is_drink_item
    from sq_stg_products2 as d
    inner join sq_stg_order_items1 as m
        on (m.product_id = d.product_id)
),

jnr_items_supplies as (
    select
        m.order_id as order_id,
        m.order_item_id as order_item_id,
        m.product_id as product_id,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item,
        d.supply_cost_per_product as supply_cost_per_product
    from agg_supplies_by_product2 as d
    left join jnr_items_products as m
        on (m.product_id = d.product_id)
),

agg_items_by_order as (
    select
        order_id as order_id,
        count(*) as items_count,
        sum(product_price) as order_items_subtotal,
        sum((CASE WHEN (supply_cost_per_product IS NULL) THEN 0 ELSE supply_cost_per_product END)) as order_cost,
        max(is_food_item) as has_food_items,
        max(is_drink_item) as has_drink_items
    from jnr_items_supplies
    group by order_id
),

sq_stg_orders1 as (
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

jnr_orders_items_agg as (
    select
        d.order_id as order_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        m.subtotal_cents as subtotal_cents,
        m.tax_paid_cents as tax_paid_cents,
        m.order_total_cents as order_total_cents,
        m.subtotal as subtotal,
        m.tax_paid as tax_paid,
        m.order_total as order_total,
        d.items_count as items_count,
        d.order_items_subtotal as order_items_subtotal,
        d.order_cost as order_cost,
        d.has_food_items as has_food_items,
        d.has_drink_items as has_drink_items
    from agg_items_by_order as d
    left join sq_stg_orders1 as m
        on (m.order_id = d.order_id)
),

exp_orders_calc as (
    select
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        (subtotal_cents / 100) as subtotal_recal,
        (tax_paid_cents / 100) as tax_paid_recal,
        (order_total_cents / 100) as order_total_recal,
        (CASE WHEN (order_items_subtotal IS NULL) THEN 0 ELSE order_items_subtotal END) as order_items_subtotal_cl,
        (CASE WHEN (order_cost IS NULL) THEN 0 ELSE order_cost END) as order_cost_cl,
        (CASE WHEN (has_food_items IS NULL) THEN 0 ELSE has_food_items END) as has_food_items_cl,
        (CASE WHEN (has_drink_items IS NULL) THEN 0 ELSE has_drink_items END) as has_drink_items_cl
    from jnr_orders_items_agg
),

srt_by_customer as (
    select 
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        order_id as order_id,
        subtotal_recal as subtotal_recal,
        tax_paid_recal as tax_paid_recal,
        order_total_recal as order_total_recal,
        order_items_subtotal_cl as order_items_subtotal_cl,
        order_cost_cl as order_cost_cl,
        has_food_items_cl as has_food_items_cl,
        has_drink_items_cl as has_drink_items_cl
    from exp_orders_calc
),

exp_customer_order_num as (
    select
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        subtotal_recal as subtotal,
        tax_paid_recal as tax_paid,
        order_total_recal as order_total,
        order_items_subtotal_cl as order_items_subtotal,
        order_cost_cl as order_cost,
        has_food_items_cl as has_food_items,
        has_drink_items_cl as has_drink_items,
        -- UNSUPPORTED: EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER: variable port v_ORDER_SEQUENCE reads v_ORDER_SEQUENCE before it is set in this row (value from the previous row)
        cast(null as DECIMAL(10,0)) as customer_order_number
    from srt_by_customer
),

final as (
    select
        cast(exp_customer_order_num.order_id as VARCHAR) as order_id,
        cast(exp_customer_order_num.customer_id as VARCHAR) as customer_id,
        cast(exp_customer_order_num.location_id as VARCHAR) as location_id,
        cast(exp_customer_order_num.ordered_at_day as TIMESTAMP) as ordered_at_day,
        cast(exp_customer_order_num.subtotal as DECIMAL(12,2)) as subtotal,
        cast(exp_customer_order_num.tax_paid as DECIMAL(12,2)) as tax_paid,
        cast(exp_customer_order_num.order_total as DECIMAL(12,2)) as order_total,
        cast(exp_customer_order_num.order_items_subtotal as DECIMAL(12,2)) as order_items_subtotal,
        cast(exp_customer_order_num.order_cost as DECIMAL(12,2)) as order_cost,
        cast(exp_customer_order_num.has_food_items as DECIMAL(1,0)) as has_food_items,
        cast(exp_customer_order_num.has_drink_items as DECIMAL(1,0)) as has_drink_items,
        cast(exp_customer_order_num.customer_order_number as DECIMAL(15,0)) as customer_order_number
    from exp_customer_order_num
)

select * from final
