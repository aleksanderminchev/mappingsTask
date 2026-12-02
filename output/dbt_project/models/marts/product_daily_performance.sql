-- Generated from PowerCenter mapping m_FL_JS_MARTS_ENRICHED, target PRODUCT_DAILY_PERFORMANCE. Do not edit by hand.
-- Transformations: SQ_STG_ORDER_ITEMS (Source Qualifier), SQ_STG_ORDERS (Source Qualifier), JNR_ITEMS_ORDERS (Joiner), SQ_STG_PRODUCTS (Source Qualifier), JNR_ADD_PRODUCTS (Joiner), SQ_STG_CUSTOMERS (Source Qualifier), JNR_ADD_CUSTOMERS (Joiner), SQ_STG_LOCATIONS (Source Qualifier), JNR_ADD_LOCATIONS (Joiner), SQ_STG_SUPPLIES (Source Qualifier), SRT_SUPPLIES (Sorter), AGG_SUPPLIES_BY_PRODUCT (Aggregator), JNR_ADD_SUPPLIES (Joiner), EXP_ITEM_CALCULATIONS (Expression), SRT_ORDER_ID (Sorter), SRT_BEFORE_AGG_PDP (Sorter), AGG_BY_PRODUCT_DAY (Aggregator), EXP_PRODUCT_METRICS (Expression)
-- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.MARGIN_PCT (number(10,4)) <- port EXP_PRODUCT_METRICS.PERISHABLE_SALES_FLAG (integer(10,0)): the value goes into a column with a different name; this target also has a column PERISHABLE_SALES_FLAG, fed by port EXP_PRODUCT_METRICS.MARGIN_PCT (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.PERISHABLE_SALES_FLAG (number(1,0)) <- port EXP_PRODUCT_METRICS.MARGIN_PCT (decimal(10,4)): the value goes into a column with a different name; this target also has a column MARGIN_PCT, fed by port EXP_PRODUCT_METRICS.PERISHABLE_SALES_FLAG (possible swap)
-- REVIEW [scale-loss] m_FL_JS_MARTS_ENRICHED: column PRODUCT_DAILY_PERFORMANCE.PERISHABLE_SALES_FLAG (number(1,0)) <- port EXP_PRODUCT_METRICS.MARGIN_PCT (decimal(10,4)): the column keeps 0 decimal place(s), the value has 4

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

jnr_items_orders as (
    select
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        m.product_id as product_id,
        d.customer_id as customer_id,
        d.location_id as location_id,
        d.ordered_at_day as ordered_at_day
    from sq_stg_orders as d
    inner join sq_stg_order_items as m
        on (m.order_id = d.order_id)
),

sq_stg_products as (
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
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        m.product_id as product_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        d.product_name as product_name,
        d.product_type as product_type,
        d.product_price as product_price,
        d.is_food_item as is_food_item,
        d.is_drink_item as is_drink_item
    from sq_stg_products as d
    inner join jnr_items_orders as m
        on (m.product_id = d.product_id)
),

sq_stg_customers as (
    select 
        customer_id as customer_id,
        customer_name as customer_name
    from {{ ref('stg_customers') }}
),

jnr_add_customers as (
    select
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        m.product_id as product_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        m.product_name as product_name,
        m.product_type as product_type,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item,
        d.customer_name as customer_name
    from sq_stg_customers as d
    left join jnr_add_products as m
        on (m.customer_id = d.customer_id)
),

sq_stg_locations as (
    select 
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from {{ ref('stg_locations') }}
),

jnr_add_locations as (
    select
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        m.product_id as product_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        m.product_name as product_name,
        m.product_type as product_type,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item,
        m.customer_name as customer_name,
        d.location_name as location_name,
        d.tax_rate as tax_rate,
        d.region as region
    from sq_stg_locations as d
    left join jnr_add_customers as m
        on (m.location_id = d.location_id)
),

sq_stg_supplies as (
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
        product_id as product_id,
        supply_cost as supply_cost,
        is_perishable as is_perishable
    from sq_stg_supplies
),

agg_supplies_by_product as (
    select
        product_id as product_id,
        sum(supply_cost) as supply_cost_per_product,
        max(is_perishable) as has_perishable_supply
    from srt_supplies
    group by product_id
),

jnr_add_supplies as (
    select
        m.order_item_id as order_item_id,
        m.order_id as order_id,
        m.product_id as product_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        m.product_name as product_name,
        m.product_type as product_type,
        m.product_price as product_price,
        m.is_food_item as is_food_item,
        m.is_drink_item as is_drink_item,
        m.customer_name as customer_name,
        m.location_name as location_name,
        m.tax_rate as tax_rate,
        m.region as region,
        d.supply_cost_per_product as supply_cost_per_product,
        d.has_perishable_supply as has_perishable_supply
    from agg_supplies_by_product as d
    left join jnr_add_locations as m
        on (m.product_id = d.product_id)
),

exp_item_calculations as (
    select
        order_item_id as order_item_id,
        order_id as order_id,
        product_id as product_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        product_name as product_name,
        product_type as product_type,
        product_price as product_price,
        is_food_item as is_food_item,
        is_drink_item as is_drink_item,
        (CASE WHEN (customer_name IS NULL) THEN 'Unknown' ELSE customer_name END) as customer_name,
        (CASE WHEN (location_name IS NULL) THEN 'Unknown' ELSE location_name END) as location_name,
        (CASE WHEN (region IS NULL) THEN 'Unknown' ELSE region END) as region,
        product_price as item_revenue,
        ((CASE WHEN (supply_cost_per_product IS NULL) THEN 0 ELSE supply_cost_per_product END)) as item_cogs,
        (product_price - ((CASE WHEN (supply_cost_per_product IS NULL) THEN 0 ELSE supply_cost_per_product END))) as item_gross_profit,
        ((CASE WHEN (product_price = 0) THEN 0 ELSE ((product_price - ((CASE WHEN (supply_cost_per_product IS NULL) THEN 0 ELSE supply_cost_per_product END))) / product_price) END)) as item_gross_margin_pct,
        (product_price * ((CASE WHEN (tax_rate IS NULL) THEN 0 ELSE tax_rate END))) as item_tax_estimate,
        (product_price + (product_price * ((CASE WHEN (tax_rate IS NULL) THEN 0 ELSE tax_rate END)))) as item_total_estimate,
        ((CASE WHEN (has_perishable_supply IS NULL) THEN 0 ELSE has_perishable_supply END)) as has_perishable_supply
    from jnr_add_supplies
),

srt_order_id as (
    select 
        order_id as order_id,
        order_item_id as order_item_id,
        product_id as product_id,
        customer_id as customer_id,
        customer_name as customer_name,
        location_id as location_id,
        location_name as location_name,
        region as region,
        ordered_at_day as ordered_at_day,
        product_name as product_name,
        product_type as product_type,
        product_price as product_price,
        is_food_item as is_food_item,
        is_drink_item as is_drink_item,
        item_revenue as item_revenue,
        item_cogs as item_cogs,
        item_gross_profit as item_gross_profit,
        item_gross_margin_pct as item_gross_margin_pct,
        item_tax_estimate as item_tax_estimate,
        item_total_estimate as item_total_estimate,
        has_perishable_supply as has_perishable_supply
    from exp_item_calculations
),

srt_before_agg_pdp as (
    select 
        product_id as product_id,
        product_name as product_name,
        product_type as product_type,
        ordered_at_day as ordered_at_day,
        order_item_id as order_item_id,
        item_revenue as item_revenue,
        item_cogs as item_cogs,
        item_gross_profit as item_gross_profit,
        has_perishable_supply as has_perishable_supply
    from srt_order_id
),

agg_by_product_day as (
    select
        product_id as product_id,
        product_name as product_name,
        product_type as product_type,
        ordered_at_day as ordered_at_day,
        count(order_item_id) as units_sold,
        sum(item_revenue) as revenue,
        sum(item_cogs) as cogs,
        sum(item_gross_profit) as gross_profit,
        max(has_perishable_supply) as perishable_sales_flag
    from srt_before_agg_pdp
    group by product_id, product_name, product_type, ordered_at_day
),

exp_product_metrics as (
    select
        product_id as product_id,
        product_name as product_name,
        product_type as product_type,
        ordered_at_day as ordered_at_day,
        units_sold as units_sold,
        revenue as revenue,
        cogs as cogs,
        gross_profit as gross_profit,
        perishable_sales_flag as perishable_sales_flag,
        (CASE WHEN (revenue = 0) THEN 0 ELSE (gross_profit / revenue) END) as margin_pct
    from agg_by_product_day
),

final as (
    select
        cast(exp_product_metrics.product_id as VARCHAR) as product_id,
        cast(exp_product_metrics.product_name as VARCHAR) as product_name,
        cast(exp_product_metrics.product_type as VARCHAR) as product_type,
        cast(exp_product_metrics.ordered_at_day as TIMESTAMP) as ordered_at_day,
        cast(exp_product_metrics.units_sold as DECIMAL(15,0)) as units_sold,
        cast(exp_product_metrics.revenue as DECIMAL(12,2)) as revenue,
        cast(exp_product_metrics.cogs as DECIMAL(12,2)) as cogs,
        cast(exp_product_metrics.gross_profit as DECIMAL(12,2)) as gross_profit,
        cast(exp_product_metrics.perishable_sales_flag as DECIMAL(10,4)) as margin_pct,
        cast(exp_product_metrics.margin_pct as DECIMAL(1,0)) as perishable_sales_flag
    from exp_product_metrics
)

select * from final
