-- Generated from PowerCenter mapping m_FL_JS_MARTS_ENRICHED, target STORE_DAILY_KPIS. Do not edit by hand.
-- Transformations: SQ_STG_ORDER_ITEMS (Source Qualifier), SQ_STG_ORDERS (Source Qualifier), JNR_ITEMS_ORDERS (Joiner), SQ_STG_PRODUCTS (Source Qualifier), JNR_ADD_PRODUCTS (Joiner), SQ_STG_CUSTOMERS (Source Qualifier), JNR_ADD_CUSTOMERS (Joiner), SQ_STG_LOCATIONS (Source Qualifier), JNR_ADD_LOCATIONS (Joiner), SQ_STG_SUPPLIES (Source Qualifier), SRT_SUPPLIES (Sorter), AGG_SUPPLIES_BY_PRODUCT (Aggregator), JNR_ADD_SUPPLIES (Joiner), EXP_ITEM_CALCULATIONS (Expression), SRT_ORDER_ID (Sorter), AGG_ITEMS_BY_ORDER (Aggregator), SQ_STG_ORDERS1 (Source Qualifier), JNR_ORDERS_ITEMS_AGG (Joiner), EXP_ORDER_FINANCIALS (Expression), SRT_FOR_CUSTOMER_SEQ (Sorter), EXP_CUSTOMER_ORDER_NUM (Expression), SRT_BEFORE_ROUTER (Sorter), RTR_ORDER_VALUE_BAND (Router), EXP_HIGH_BAND (Expression), EXP_STD_BAND (Expression), UN_ORDER_BANDS (Union), SRT_BEFORE_AGG (Sorter), SQ_STG_LOCATIONS1 (Source Qualifier), SRT_FOR_DISTINCT_CUSTOMER (Sorter), EXP_MARK_FIRST_CUSTOMER (Expression), AGG_BY_LOCATION_DAY (Aggregator), EXP_STORE_KPIS (Expression), JNR_ADD_LOCATION_INFO (Joiner), FIL_LOCS (Filter)
-- REVIEW [scale-loss] m_FL_JS_MARTS_ENRICHED: column STORE_DAILY_KPIS.HIGH_VALUE_ORDERS (number(15,0)) <- port FIL_LOCS.HIGH_VALUE_ORDERS (decimal(10,4)): the column keeps 0 decimal place(s), the value has 4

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

agg_items_by_order as (
    select
        order_id as order_id,
        count(order_item_id) as item_lines,
        sum(item_revenue) as item_revenue,
        sum(item_cogs) as order_cogs,
        sum(item_gross_profit) as order_gross_profit,
        sum(is_food_item) as food_item_lines,
        sum(is_drink_item) as drink_item_lines
    from srt_order_id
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
        m.order_id as order_id,
        m.customer_id as customer_id,
        m.location_id as location_id,
        m.ordered_at_day as ordered_at_day,
        m.subtotal as subtotal,
        m.tax_paid as tax_paid,
        m.order_total as order_total,
        d.item_lines as item_lines,
        d.item_revenue as item_revenue,
        d.order_cogs as order_cogs,
        d.order_gross_profit as order_gross_profit,
        d.food_item_lines as food_item_lines,
        d.drink_item_lines as drink_item_lines
    from agg_items_by_order as d
    left join sq_stg_orders1 as m
        on (m.order_id = d.order_id)
),

exp_order_financials as (
    select
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        order_total as order_total,
        subtotal as order_subtotal,
        tax_paid as order_tax_paid,
        ((CASE WHEN (item_lines IS NULL) THEN 0 ELSE item_lines END)) as item_lines,
        ((CASE WHEN (item_revenue IS NULL) THEN 0 ELSE item_revenue END)) as item_revenue,
        ((CASE WHEN (order_cogs IS NULL) THEN 0 ELSE order_cogs END)) as order_cogs,
        ((CASE WHEN (order_gross_profit IS NULL) THEN 0 ELSE order_gross_profit END)) as order_gross_profit,
        (CASE WHEN (((CASE WHEN (item_revenue IS NULL) THEN 0 ELSE item_revenue END)) = 0) THEN 0 ELSE (((CASE WHEN (order_gross_profit IS NULL) THEN 0 ELSE order_gross_profit END)) / ((CASE WHEN (item_revenue IS NULL) THEN 0 ELSE item_revenue END))) END) as order_gross_margin_pct,
        (CASE WHEN (subtotal = 0) THEN 0 ELSE (tax_paid / subtotal) END) as effective_tax_rate,
        ((CASE WHEN (food_item_lines IS NULL) THEN 0 ELSE food_item_lines END)) as food_item_lines,
        ((CASE WHEN (drink_item_lines IS NULL) THEN 0 ELSE drink_item_lines END)) as drink_item_lines,
        (CASE WHEN (((CASE WHEN (item_lines IS NULL) THEN 0 ELSE item_lines END)) = 0) THEN 0 ELSE (((CASE WHEN (food_item_lines IS NULL) THEN 0 ELSE food_item_lines END)) / ((CASE WHEN (item_lines IS NULL) THEN 0 ELSE item_lines END))) END) as food_share_of_lines,
        (CASE WHEN (((CASE WHEN (item_lines IS NULL) THEN 0 ELSE item_lines END)) = 0) THEN 0 ELSE (((CASE WHEN (drink_item_lines IS NULL) THEN 0 ELSE drink_item_lines END)) / ((CASE WHEN (item_lines IS NULL) THEN 0 ELSE item_lines END))) END) as drink_share_of_lines
    from jnr_orders_items_agg
),

srt_for_customer_seq as (
    select 
        customer_id as customer_id,
        ordered_at_day as ordered_at_day,
        order_id as order_id,
        location_id as location_id,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_total as order_total,
        item_lines as item_lines,
        item_revenue as item_revenue,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_gross_margin_pct as order_gross_margin_pct,
        effective_tax_rate as effective_tax_rate,
        food_item_lines as food_item_lines,
        drink_item_lines as drink_item_lines,
        food_share_of_lines as food_share_of_lines,
        drink_share_of_lines as drink_share_of_lines
    from exp_order_financials
),

exp_customer_order_num as (
    select
        customer_id as customer_id,
        ordered_at_day as ordered_at_day,
        order_id as order_id,
        location_id as location_id,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_total as order_total,
        item_lines as item_lines,
        item_revenue as item_revenue,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_gross_margin_pct as order_gross_margin_pct,
        effective_tax_rate as effective_tax_rate,
        food_item_lines as food_item_lines,
        drink_item_lines as drink_item_lines,
        food_share_of_lines as food_share_of_lines,
        drink_share_of_lines as drink_share_of_lines,
        -- UNSUPPORTED: EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER: variable port v_ORDER_SEQUENCE reads v_ORDER_SEQUENCE before it is set in this row (value from the previous row)
        cast(null as DECIMAL(10,0)) as customer_order_number
    from srt_for_customer_seq
),

srt_before_router as (
    select 
        customer_id as customer_id,
        ordered_at_day as ordered_at_day,
        order_id as order_id,
        location_id as location_id,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_total as order_total,
        item_lines as item_lines,
        item_revenue as item_revenue,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_gross_margin_pct as order_gross_margin_pct,
        effective_tax_rate as effective_tax_rate,
        food_item_lines as food_item_lines,
        drink_item_lines as drink_item_lines,
        food_share_of_lines as food_share_of_lines,
        drink_share_of_lines as drink_share_of_lines,
        customer_order_number as customer_order_number
    from exp_customer_order_num
),

rtr_order_value_band__high_value as (
    select
        customer_id as customer_id1,
        ordered_at_day as ordered_at_day1,
        order_id as order_id1,
        location_id as location_id1,
        order_subtotal as order_subtotal1,
        order_tax_paid as order_tax_paid1,
        order_total as order_total1,
        item_lines as item_lines1,
        item_revenue as item_revenue1,
        order_cogs as order_cogs1,
        order_gross_profit as order_gross_profit1,
        order_gross_margin_pct as order_gross_margin_pct1,
        effective_tax_rate as effective_tax_rate1,
        food_item_lines as food_item_lines1,
        drink_item_lines as drink_item_lines1,
        food_share_of_lines as food_share_of_lines1,
        drink_share_of_lines as drink_share_of_lines1,
        customer_order_number as customer_order_number1
    from srt_before_router
    where (order_total >= 50)
),

rtr_order_value_band__standard as (
    select
        customer_id as customer_id3,
        ordered_at_day as ordered_at_day3,
        order_id as order_id3,
        location_id as location_id3,
        order_subtotal as order_subtotal3,
        order_tax_paid as order_tax_paid3,
        order_total as order_total3,
        item_lines as item_lines3,
        item_revenue as item_revenue3,
        order_cogs as order_cogs3,
        order_gross_profit as order_gross_profit3,
        order_gross_margin_pct as order_gross_margin_pct3,
        effective_tax_rate as effective_tax_rate3,
        food_item_lines as food_item_lines3,
        drink_item_lines as drink_item_lines3,
        food_share_of_lines as food_share_of_lines3,
        drink_share_of_lines as drink_share_of_lines3,
        customer_order_number as customer_order_number3
    from srt_before_router
    where (order_total < 50)
),

exp_high_band as (
    select
        customer_id1 as customer_id,
        ordered_at_day1 as ordered_at_day,
        order_id1 as order_id,
        location_id1 as location_id,
        order_subtotal1 as order_subtotal,
        order_tax_paid1 as order_tax_paid,
        order_total1 as order_total,
        item_lines1 as item_lines,
        item_revenue1 as item_revenue,
        order_cogs1 as order_cogs,
        order_gross_profit1 as order_gross_profit,
        order_gross_margin_pct1 as order_gross_margin_pct,
        effective_tax_rate1 as effective_tax_rate,
        food_item_lines1 as food_item_lines,
        drink_item_lines1 as drink_item_lines,
        food_share_of_lines1 as food_share_of_lines,
        drink_share_of_lines1 as drink_share_of_lines,
        customer_order_number1 as customer_order_number,
        'HIGH' as order_value_band
    from rtr_order_value_band__high_value
),

exp_std_band as (
    select
        customer_id3 as customer_id,
        ordered_at_day3 as ordered_at_day,
        order_id3 as order_id,
        location_id3 as location_id,
        order_subtotal3 as order_subtotal,
        order_tax_paid3 as order_tax_paid,
        order_total3 as order_total,
        item_lines3 as item_lines,
        item_revenue3 as item_revenue,
        order_cogs3 as order_cogs,
        order_gross_profit3 as order_gross_profit,
        order_gross_margin_pct3 as order_gross_margin_pct,
        effective_tax_rate3 as effective_tax_rate,
        food_item_lines3 as food_item_lines,
        drink_item_lines3 as drink_item_lines,
        food_share_of_lines3 as food_share_of_lines,
        drink_share_of_lines3 as drink_share_of_lines,
        customer_order_number3 as customer_order_number,
        'STANDARD' as order_value_band
    from rtr_order_value_band__standard
),

un_order_bands as (
    select
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_total as order_total,
        item_lines as item_lines,
        item_revenue as item_revenue,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_gross_margin_pct as order_gross_margin_pct,
        effective_tax_rate as effective_tax_rate,
        food_item_lines as food_item_lines,
        drink_item_lines as drink_item_lines,
        food_share_of_lines as food_share_of_lines,
        drink_share_of_lines as drink_share_of_lines,
        customer_order_number as customer_order_number,
        order_value_band as order_value_band
    from exp_high_band
    union all
    select
        order_id as order_id,
        customer_id as customer_id,
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_total as order_total,
        item_lines as item_lines,
        item_revenue as item_revenue,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_gross_margin_pct as order_gross_margin_pct,
        effective_tax_rate as effective_tax_rate,
        food_item_lines as food_item_lines,
        drink_item_lines as drink_item_lines,
        food_share_of_lines as food_share_of_lines,
        drink_share_of_lines as drink_share_of_lines,
        customer_order_number as customer_order_number,
        order_value_band as order_value_band
    from exp_std_band
),

srt_before_agg as (
    select 
        location_id as location_id,
        order_id as order_id,
        customer_id as customer_id,
        ordered_at_day as ordered_at_day,
        order_total as order_total,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_value_band as order_value_band
    from un_order_bands
),

sq_stg_locations1 as (
    select 
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from {{ ref('stg_locations') }}
),

srt_for_distinct_customer as (
    select 
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        customer_id as customer_id,
        order_id as order_id,
        order_total as order_total,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_value_band as order_value_band
    from srt_before_agg
),

exp_mark_first_customer as (
    select
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        customer_id as customer_id,
        order_id as order_id,
        order_total as order_total,
        order_subtotal as order_subtotal,
        order_tax_paid as order_tax_paid,
        order_cogs as order_cogs,
        order_gross_profit as order_gross_profit,
        order_value_band as order_value_band,
        ((CASE WHEN ((((location_id) = location_id) AND ((ordered_at_day) = ordered_at_day)) AND ((customer_id) = customer_id)) THEN 0 ELSE 1 END)) as is_first_customer
    from srt_for_distinct_customer
),

agg_by_location_day as (
    select
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        count(order_id) as orders_count,
        sum(is_first_customer) as unique_customers,
        sum(order_total) as revenue_total,
        sum(order_subtotal) as subtotal_total,
        sum(order_tax_paid) as tax_total,
        sum(order_cogs) as cogs_total,
        sum(order_gross_profit) as gross_profit_total,
        sum((CASE WHEN (order_value_band = 'HIGH') THEN 1 ELSE 0 END)) as high_value_orders
    from exp_mark_first_customer
    group by location_id, ordered_at_day
),

exp_store_kpis as (
    select
        location_id as location_id,
        ordered_at_day as ordered_at_day,
        orders_count as orders_count,
        unique_customers as unique_customers,
        revenue_total as revenue_total,
        subtotal_total as subtotal_total,
        tax_total as tax_total,
        cogs_total as cogs_total,
        gross_profit_total as gross_profit_total,
        high_value_orders as high_value_orders,
        (CASE WHEN (subtotal_total = 0) THEN 0 ELSE (gross_profit_total / subtotal_total) END) as gross_margin_pct,
        (CASE WHEN (orders_count = 0) THEN 0 ELSE (revenue_total / orders_count) END) as avg_order_value,
        (CASE WHEN (orders_count = 0) THEN 0 ELSE (high_value_orders / orders_count) END) as high_value_orders_pct
    from agg_by_location_day
),

jnr_add_location_info as (
    select
        m.location_id as location_id,
        d.location_name as location_name,
        d.region as region,
        m.ordered_at_day as ordered_at_day,
        m.orders_count as orders_count,
        m.unique_customers as unique_customers,
        m.revenue_total as revenue_total,
        m.subtotal_total as subtotal_total,
        m.tax_total as tax_total,
        m.cogs_total as cogs_total,
        m.gross_profit_total as gross_profit_total,
        m.gross_margin_pct as gross_margin_pct,
        m.avg_order_value as avg_order_value,
        m.high_value_orders as high_value_orders,
        m.high_value_orders_pct as high_value_orders_pct
    from sq_stg_locations1 as d
    left join exp_store_kpis as m
        on (m.location_id = d.location_id)
),

fil_locs as (
    select 
        location_id as location_id,
        location_name as location_name,
        region as region,
        ordered_at_day as ordered_at_day,
        orders_count as orders_count,
        unique_customers as unique_customers,
        revenue_total as revenue_total,
        subtotal_total as subtotal_total,
        tax_total as tax_total,
        cogs_total as cogs_total,
        gross_profit_total as gross_profit_total,
        gross_margin_pct as gross_margin_pct,
        avg_order_value as avg_order_value,
        high_value_orders as high_value_orders,
        high_value_orders_pct as high_value_orders_pct
    from jnr_add_location_info
    where (NOT (location_id IS NULL))
),

final as (
    select
        cast(fil_locs.location_id as VARCHAR) as location_id,
        cast(fil_locs.location_name as VARCHAR) as location_name,
        cast(fil_locs.region as VARCHAR) as region,
        cast(fil_locs.ordered_at_day as TIMESTAMP) as ordered_at_day,
        cast(fil_locs.orders_count as DECIMAL(15,0)) as orders_count,
        cast(fil_locs.unique_customers as DECIMAL(15,0)) as unique_customers,
        cast(fil_locs.revenue_total as DECIMAL(12,2)) as revenue_total,
        cast(fil_locs.subtotal_total as DECIMAL(12,2)) as subtotal_total,
        cast(fil_locs.tax_total as DECIMAL(12,2)) as tax_total,
        cast(fil_locs.cogs_total as DECIMAL(12,2)) as cogs_total,
        cast(fil_locs.gross_profit_total as DECIMAL(12,2)) as gross_profit_total,
        cast(fil_locs.gross_margin_pct as DECIMAL(10,4)) as gross_margin_pct,
        cast(fil_locs.avg_order_value as DECIMAL(12,2)) as avg_order_value,
        cast(fil_locs.high_value_orders as DECIMAL(15,0)) as high_value_orders,
        cast(fil_locs.high_value_orders_pct as DECIMAL(10,4)) as high_value_orders_pct
    from fil_locs
)

select * from final
