-- Generated from PowerCenter mapping m_FL_JS_MARTS_CORE, target ORDER_ITEMS. Do not edit by hand.
-- Transformations: SQ_STG_ORDER_ITEMS (Source Qualifier), SQ_STG_ORDERS (Source Qualifier), JNR_ORDER_ITEMS_ORDERS (Joiner), SQ_STG_PRODUCTS1 (Source Qualifier), JNR_ADD_PRODUCTS (Joiner), SQ_STG_SUPPLIES1 (Source Qualifier), SRT_SUPPLIES (Sorter), AGG_SUPPLIES_BY_PRODUCT (Aggregator), JNR_ADD_SUPPLY_COST (Joiner), EXP_ORDER_ITEMS_CALC (Expression)

with

sq_stg_order_items as (
    select 
        order_item_id as order_item_id,
        order_id as order_id,
        product_id as product_id
    from {{ ref('stg_order_items') }}
),

sq_stg_orders as (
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

jnr_order_items_orders as (
    select
        d.order_item_id as order_item_id,
        d.order_id as order_id,
        d.product_id as product_id,
        m.ordered_at_day as ordered_at_day
    from sq_stg_order_items as d
    inner join sq_stg_orders as m
        on (m.order_id = d.order_id)
),

sq_stg_products1 as (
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

jnr_add_products as (
    select
        d.order_item_id as order_item_id,
        d.order_id as order_id,
        d.product_id as product_id,
        d.ordered_at_day as ordered_at_day,
        m.product_name as product_name,
        m.product_type as product_type,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item
    from jnr_order_items_orders as d
    inner join sq_stg_products1 as m
        on (m.product_id = d.product_id)
),

sq_stg_supplies1 as (
    select 
        supply_id as supply_id,
        supply_name as supply_name,
        supply_cost_cents as supply_cost_cents,
        supply_cost as supply_cost,
        is_perishable as is_perishable,
        product_id as product_id
    from {{ ref('stg_supplies') }}
),

srt_supplies as (
    select 
        supply_id as supply_id,
        supply_name as supply_name,
        supply_cost_cents as supply_cost_cents,
        supply_cost as supply_cost,
        is_perishable as is_perishable,
        product_id as product_id
    from sq_stg_supplies1
),

agg_supplies_by_product as (
    select
        product_id as product_id,
        sum(supply_cost) as supply_cost_per_product,
        max(is_perishable) as has_perishable_supply
    from srt_supplies
    group by product_id
),

jnr_add_supply_cost as (
    select
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        d.product_id as product_id,
        m.ordered_at_day as ordered_at_day,
        m.product_name as product_name,
        m.product_type as product_type,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item,
        d.supply_cost_per_product as supply_cost_per_product,
        d.has_perishable_supply as has_perishable_supply
    from agg_supplies_by_product as d
    left join jnr_add_products as m
        on (m.product_id = d.product_id)
),

exp_order_items_calc as (
    select
        order_item_id as order_item_id,
        order_id as order_id,
        product_id as product_id,
        ordered_at_day as ordered_at_day,
        product_name as product_name,
        product_type as product_type,
        product_price as product_price,
        is_food_item as is_food_item,
        is_drink_item as is_drink_item,
        (CASE WHEN (supply_cost_per_product IS NULL) THEN 0 ELSE supply_cost_per_product END) as supply_cost_per_product,
        (CASE WHEN (has_perishable_supply IS NULL) THEN 0 ELSE has_perishable_supply END) as has_perishable_supply
    from jnr_add_supply_cost
),

final as (
    select
        cast(exp_order_items_calc.order_item_id as VARCHAR) as order_item_id,
        cast(exp_order_items_calc.order_id as VARCHAR) as order_id,
        cast(exp_order_items_calc.product_id as VARCHAR) as product_id,
        cast(exp_order_items_calc.ordered_at_day as TIMESTAMP) as ordered_at_day,
        cast(exp_order_items_calc.product_name as VARCHAR) as product_name,
        cast(exp_order_items_calc.product_type as VARCHAR) as product_type,
        cast(exp_order_items_calc.product_price as DECIMAL(12,2)) as product_price,
        cast(exp_order_items_calc.is_food_item as DECIMAL(1,0)) as is_food_item,
        cast(exp_order_items_calc.is_drink_item as DECIMAL(1,0)) as is_drink_item,
        cast(exp_order_items_calc.supply_cost_per_product as DECIMAL(12,2)) as supply_cost_per_product,
        cast(exp_order_items_calc.has_perishable_supply as DECIMAL(1,0)) as has_perishable_supply
    from exp_order_items_calc
)

select * from final
